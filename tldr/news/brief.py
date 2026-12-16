"""
Builds the brief: fetching the headlines and turning them into a Telegram message.

Both the daily job (jobs/daily.py) and the bot's /today command (tldr/bot/commands.py) use this,
so the brief looks the same wherever it comes from.
"""

from html import escape

from tldr.news.feeds import HEADLINES_PER_SECTION, LIGHT_FEEDS, LOW_PRIORITY_WORDS, SINGAPORE_FEEDS, WORLD_FEEDS
from tldr.news.glossary import jargon_section
from tldr.news.fetch import CANDIDATES_PER_FEED, fetch_all, mentions, rank_headlines, same_story
from tldr.news.tags import tags_for
from tldr.news.threads import find_thread, follows_story, thread_intro

SECTIONS = {
    # key in the data: (heading, flag for the buttons)
    "singapore": ("🇸🇬 Singapore", "🇸🇬"),
    "world": ("🌍 World", "🌍"),
}
FEEDS = {"singapore": SINGAPORE_FEEDS, "world": WORLD_FEEDS}
PAYWALLED = {feed["name"] for feed in SINGAPORE_FEEDS + WORLD_FEEDS if feed.get("paywalled")}

MAX_FOLLOWED_EXTRAS = 3  # extra stories about topics you follow, beyond the top 3s

# The buttons under the daily brief (and /today) that start a pick or a save.
ACTION_ROW = [
    {"text": "📖 Pick one to read", "callback_data": "pick"},
    {"text": "🔖 Save for later", "callback_data": "save"},
]


def singapore_priority(headline):
    """
    How worth-reading a Singapore story is, for ranking: +1 if it's tagged
    (it affects your wallet, daily life...), -1 if it's an individual crime
    or court case. Stories covered by several outlets still always come first.
    """
    text = f"{headline['title']} {headline['blurb']}"
    score = 1 if tags_for(headline) else 0
    if any(mentions(text, word) for word in LOW_PRIORITY_WORDS):
        score -= 1
    return score


PRIORITY = {"singapore": singapore_priority, "world": None}

# /light skips any story that mentions one of these, even from the lighter feeds.
HEAVY_WORDS = [
    "death", "dead", "dies", "died", "killed", "kill", "murder", "war", "attack",
    "crash", "shooting", "stabbing", "terror", "bomb", "cancer", "abuse", "lawsuit",
    "jailed", "arrested", "layoff", "disaster", "missing",
]


def format_headline(number, headline, show_outlets=False):
    """
    Format one headline as a few lines of Telegram-friendly HTML.

    The brief keeps each story short: the outlets, tags and 🧵 follow-ups are
    in "Tell me more". `show_outlets` adds the outlets and tags here, for lists
    whose buttons open the article directly (like /light).
    """
    # escape() turns characters like < and & into safe codes, so a headline
    # containing them can't break Telegram's HTML formatting.
    title = escape(headline["title"], quote=False)

    # 🔥 marks a story that more than one outlet is covering.
    if len(headline["covered_by"]) > 1:
        title = "🔥 " + title

    lines = [f"{number}. <b>{title}</b>"]
    if headline["blurb"]:
        lines.append(f"<i>{escape(headline['blurb'], quote=False)}</i>")

    # 🔒 marks outlets that usually need a subscription to read.
    # (.get() because briefs saved before these features existed don't have them.)
    details = []
    if show_outlets:
        details += [f"{name} 🔒" if name in PAYWALLED else name for name in headline["covered_by"]]
        details += headline.get("tags", [])
    # Topics and stories you follow are always marked, because you asked for them.
    details += [f"📌 {escape(topic, quote=False)}" for topic in headline.get("followed", [])]
    if headline.get("following_story"):
        details.append("🧵 Story you follow")
    if details:
        lines.append(f"— {' · '.join(details)}")
    return "\n".join(lines)


def format_section(heading, headlines, show_outlets=False):
    """Build one section of the brief, e.g. the Singapore headlines."""
    if not headlines:
        return f"<b>{heading}</b>\nCouldn't load headlines today."

    lines = [format_headline(i, h, show_outlets) for i, h in enumerate(headlines, start=1)]
    return f"<b>{heading}</b>\n\n" + "\n\n".join(lines)


def format_followed_section(headlines):
    """Stories about topics you follow that didn't make the top 3s."""
    if not headlines:
        return ""
    lines = ["<b>📌 Topics you follow</b>"]
    for h in headlines:
        title = escape(h["title"], quote=False)
        link = escape(h["link"], quote=True)
        topics = " · ".join(f"📌 {escape(topic, quote=False)}" for topic in h["followed"])
        lines.append(f'• <a href="{link}">{title}</a> — {h["source"]} · {topics}')
    return "\n".join(lines)


def format_stories_section(headlines):
    """News on stories you follow (🧵) that didn't make the top 3s."""
    if not headlines:
        return ""
    lines = ["<b>🧵 Stories you follow</b>"]
    for h in headlines:
        title = escape(h["title"], quote=False)
        link = escape(h["link"], quote=True)
        lines.append(f'• <a href="{link}">{title}</a> — {h["source"]}')
    return "\n".join(lines)


def link_buttons(flag, headlines):
    """One row of "read more" buttons for a section: [🇸🇬 1] [🇸🇬 2] [🇸🇬 3]"""
    return [{"text": f"{flag} {i}", "url": h["link"]} for i, h in enumerate(headlines, start=1)]


def more_buttons(day, key, flag, headlines):
    """
    Like link_buttons, but each one opens "Tell me more" in the chat instead.
    The button remembers the brief's date, so tapping it days later still
    opens the right story.
    """
    return [{"text": f"{flag} {i}", "callback_data": f"more:{day}:{key}:{i - 1}"}
            for i in range(1, len(headlines) + 1)]


def tell_me_more_message(headline, paragraphs, save_callback, follow_button=None):
    """
    The "Tell me more" message: the article's opening paragraphs (or the feed
    summary if the site wouldn't let us read it), any jargon explained, and
    buttons to open the full article or save it for later.
    """
    outlets = [f"{name} 🔒" if name in PAYWALLED else name for name in headline["covered_by"]]
    details = outlets + headline.get("tags", [])
    lines = [f"📰 <b>{escape(headline['title'], quote=False)}</b>", f"— {' · '.join(details)}", ""]

    if paragraphs:
        lines += [escape(paragraph, quote=False) + "\n" for paragraph in paragraphs]
    else:
        if headline["blurb"]:
            lines.append(f"<i>{escape(headline['blurb'], quote=False)}</i>\n")
        lines.append("<i>This site doesn't let me read the article, so tap below to open it.</i>\n")

    thread = headline.get("thread")
    if thread:
        lines.append(f"🧵 {thread_intro(thread)}: <i>{escape(thread['title'], quote=False)}</i>\n")

    # Explain jargon from the full paragraphs, not just the headline.
    jargon = jargon_section([{"title": headline["title"], "blurb": " ".join(paragraphs + [headline["blurb"]])}])
    if jargon:
        lines.append(jargon)

    open_label = "Open full article 🔒" if headline["source"] in PAYWALLED else "Open full article"
    buttons = [[{"text": open_label, "url": headline["link"]},
                {"text": "🔖 Save for later", "callback_data": save_callback}]]
    if follow_button:
        buttons.append([follow_button])
    return "\n".join(lines).strip(), buttons


def topics_mentioned(headline, follows):
    """Which of the topics you follow this headline mentions."""
    text = f"{headline['title']} {headline['blurb']}"
    return [topic for topic in follows if mentions(text, topic)]


def find_followed_extras(candidates, picked, follows, skip_titles):
    """Stories that mention a topic you follow but weren't picked for the top 3s."""
    extras = []
    for headline in candidates:
        if len(extras) == MAX_FOLLOWED_EXTRAS:
            break
        topics = topics_mentioned(headline, follows)
        if not topics or headline["title"] in skip_titles:
            continue
        # Skip stories already in the brief, or the same story from another outlet.
        if any(same_story(headline["title"], other["title"]) or headline["title"] == other["title"]
               for other in picked + extras):
            continue
        extras.append({**headline, "followed": topics})
    return extras


def find_story_extras(candidates, picked, stories, skip_titles):
    """News on stories you follow that wasn't picked for the top 3s."""
    extras = []
    for headline in candidates:
        if len(extras) == MAX_FOLLOWED_EXTRAS:
            break
        if headline["title"] in skip_titles or not any(follows_story(headline["title"], s) for s in stories):
            continue
        # The same development reported by several outlets only needs showing once.
        if any(same_story(headline["title"], other["title"]) or headline["title"] == other["title"]
               for other in picked + extras):
            continue
        extras.append(headline)
    return extras


def fetch_shared_brief(skip_titles=(), history=None, today=None):
    """
    Fetch and rank today's headlines: the part of the brief that's the same
    for everyone. The daily job does this once, then personalise()s it for
    each subscriber.

    Returns two things:
      - the brief, like {"singapore": [...], "world": [...], "failed": ["Guardian"]}
        ("failed" lists news sources that couldn't be reached)
      - every candidate story, so personalise() can find followed topics in them

    `history` (the past week's headlines) is used to spot developing stories.
    """
    brief_headlines = {"failed": []}
    candidates = []
    for key, feeds in FEEDS.items():
        headlines_per_feed, failed = fetch_all(feeds)
        brief_headlines[key] = rank_headlines(headlines_per_feed, HEADLINES_PER_SECTION, skip_titles, PRIORITY[key])
        brief_headlines["failed"] += failed
        candidates += [h for items in headlines_per_feed for h in items[:CANDIDATES_PER_FEED]]

    for headline in all_headlines(brief_headlines):
        headline["tags"] = tags_for(headline)
        if history:
            headline["thread"] = find_thread(headline, history, today)
    return brief_headlines, candidates


def personalise(brief_headlines, candidates, follows, skip_titles=(), stories=()):
    """
    One person's copy of the brief, with their followed topics (📌) and
    stories (🧵) marked, and any extra news on them added under "following"
    and "stories". The shared brief isn't changed, so everyone's copy starts
    from the same stories.
    """
    personal = {**brief_headlines}
    for key in SECTIONS:
        personal[key] = [{**h, "followed": topics_mentioned(h, follows),
                          "following_story": any(follows_story(h["title"], s) for s in stories)}
                         for h in brief_headlines[key]]
    personal["following"] = find_followed_extras(candidates, all_headlines(personal), follows, skip_titles)
    personal["stories"] = find_story_extras(
        candidates, all_headlines(personal) + personal["following"], stories, skip_titles)
    return personal


def fetch_brief_headlines(skip_titles=(), history=None, today=None, follows=()):
    """Fetch the shared brief and personalise it, in one step (for a single person)."""
    brief_headlines, candidates = fetch_shared_brief(skip_titles, history, today)
    return personalise(brief_headlines, candidates, follows, skip_titles)


def fetch_light_headlines(how_many):
    """Lighter reads for /light: from the lighter feeds, minus anything heavy."""
    headlines_per_feed, _ = fetch_all(LIGHT_FEEDS)
    light = [
        [h for h in items if not any(mentions(f"{h['title']} {h['blurb']}", word) for word in HEAVY_WORDS)]
        for items in headlines_per_feed
    ]
    return rank_headlines(light, how_many)


def all_headlines(brief_headlines):
    """Every headline in the main sections, as one list: Singapore first, then world."""
    return [h for key in SECTIONS for h in brief_headlines[key]]


def greeting(today, name=None):
    """The first line(s) of the brief: "☀️ Hi Akshaya!" if we know your name."""
    if not name:
        return f"☀️ <b>TLDR Daily</b> · {today:%A, %d %B %Y}"
    return f"☀️ <b>Hi {escape(name, quote=False)}!</b>\nHere's your TLDR Daily for {today:%A, %d %B %Y}."


def format_brief(today, brief_headlines, extra_sections=(), tell_me_more=False, name=None):
    """
    Put the whole message together.

    `extra_sections` are optional extra bits of text (like the Sunday recap or
    your streak) that go after the headlines. To add a new feature, write a
    function that returns its text and pass it in here.

    With `tell_me_more`, the story buttons open "Tell me more" in the chat
    (this needs the brief saved in the database). Otherwise they open the article.

    Returns two things: the message text and its buttons.
    """
    following = brief_headlines.get("following", [])

    sections = [greeting(today, name)]
    for key, (heading, _) in SECTIONS.items():
        sections.append(format_section(heading, brief_headlines[key]))
    sections.append(format_followed_section(following))
    sections.append(format_stories_section(brief_headlines.get("stories", [])))
    sections.append(jargon_section(all_headlines(brief_headlines) + following))
    sections.extend(extra_sections)
    sections = [section for section in sections if section]  # drop empty ones

    footer = []
    if any(len(h["covered_by"]) > 1 for h in all_headlines(brief_headlines)):
        footer.append("🔥 = covered by multiple outlets")
    outlets = dict.fromkeys(name for h in all_headlines(brief_headlines) for name in h["covered_by"])
    if outlets:
        footer.append(f"From {', '.join(outlets)}")
    if brief_headlines["failed"]:
        footer.append(f"⚠️ Couldn't reach: {', '.join(brief_headlines['failed'])}")
    if tell_me_more:
        footer.append("Tap a number below for more on that story")
    if footer:
        sections.append("<i>" + "\n".join(footer) + "</i>")

    if tell_me_more:
        buttons = [more_buttons(today.isoformat(), key, flag, brief_headlines[key])
                   for key, (_, flag) in SECTIONS.items()]
    else:
        buttons = [link_buttons(flag, brief_headlines[key]) for key, (_, flag) in SECTIONS.items()]
    buttons = [row for row in buttons if row]  # drop empty rows

    return "\n\n".join(sections), buttons
