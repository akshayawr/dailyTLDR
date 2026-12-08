"""
Builds the brief: fetching the headlines and turning them into a Telegram message.

Both the daily job (daily.py) and the bot's /today command (bot.py) use this,
so the brief looks the same wherever it comes from.
"""

from datetime import date
from html import escape

from feeds import HEADLINES_PER_SECTION, LIGHT_FEEDS, SINGAPORE_FEEDS, WORLD_FEEDS
from glossary import jargon_section
from news import CANDIDATES_PER_FEED, fetch_all, mentions, rank_headlines, same_story
from tags import tags_for
from threads import find_thread

SECTIONS = {
    # key in the data: (heading, flag for the buttons)
    "singapore": ("🇸🇬 Singapore", "🇸🇬"),
    "world": ("🌍 World", "🌍"),
}
FEEDS = {"singapore": SINGAPORE_FEEDS, "world": WORLD_FEEDS}

MAX_FOLLOWED_EXTRAS = 3  # extra stories about topics you follow, beyond the top 3s

# The buttons under the daily brief (and /today) that start a pick or a save.
ACTION_ROW = [
    {"text": "📖 Pick one to read", "callback_data": "pick"},
    {"text": "🔖 Save for later", "callback_data": "save"},
]

# /light skips any story that mentions one of these, even from the lighter feeds.
HEAVY_WORDS = [
    "death", "dead", "dies", "died", "killed", "kill", "murder", "war", "attack",
    "crash", "shooting", "stabbing", "terror", "bomb", "cancer", "abuse", "lawsuit",
    "jailed", "arrested", "layoff", "disaster", "missing",
]


def format_headline(number, headline):
    """Format one headline as a few lines of Telegram-friendly HTML."""
    # escape() turns characters like < and & into safe codes, so a headline
    # containing them can't break Telegram's HTML formatting.
    title = escape(headline["title"], quote=False)

    # 🔥 marks a story that more than one outlet is covering.
    if len(headline["covered_by"]) > 1:
        title = "🔥 " + title

    lines = [f"{number}. <b>{title}</b>"]
    if headline["blurb"]:
        lines.append(f"<i>{escape(headline['blurb'], quote=False)}</i>")

    # The outlets, then any tags and topics you follow:  — CNA · 💰 Your wallet · 📌 Fed
    # (.get() because briefs saved before these features existed don't have them.)
    details = headline["covered_by"] + headline.get("tags", [])
    details += [f"📌 {escape(topic, quote=False)}" for topic in headline.get("followed", [])]
    lines.append(f"— {' · '.join(details)}")

    # 🧵 If this continues a story from earlier in the week, show the earlier headline.
    thread = headline.get("thread")
    if thread:
        day = date.fromisoformat(thread["date"])
        lines.append(f"🧵 Follow-up to {day:%a}'s: <i>{escape(thread['title'], quote=False)}</i>")
    return "\n".join(lines)


def format_section(heading, headlines):
    """Build one section of the brief, e.g. the Singapore headlines."""
    if not headlines:
        return f"<b>{heading}</b>\nCouldn't load headlines today."

    lines = [format_headline(i, h) for i, h in enumerate(headlines, start=1)]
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


def link_buttons(flag, headlines):
    """One row of "read more" buttons for a section: [🇸🇬 1] [🇸🇬 2] [🇸🇬 3]"""
    return [{"text": f"{flag} {i}", "url": h["link"]} for i, h in enumerate(headlines, start=1)]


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


def fetch_brief_headlines(skip_titles=(), history=None, today=None, follows=()):
    """
    Fetch today's headlines for every section.

    Returns a dictionary like:
        {"singapore": [...], "world": [...], "following": [...], "failed": ["Reuters"]}
    where "following" has extra stories about topics you follow, and "failed"
    lists any news sources that couldn't be reached.

    `history` (the past week's headlines) is used to spot developing stories,
    and `follows` is your list of followed topics. Both are optional.
    """
    brief_headlines = {"failed": []}
    candidates = []
    for key, feeds in FEEDS.items():
        headlines_per_feed, failed = fetch_all(feeds)
        brief_headlines[key] = rank_headlines(headlines_per_feed, HEADLINES_PER_SECTION, skip_titles)
        brief_headlines["failed"] += failed
        candidates += [h for items in headlines_per_feed for h in items[:CANDIDATES_PER_FEED]]

    picked = all_headlines(brief_headlines)
    for headline in picked:
        headline["tags"] = tags_for(headline)
        headline["followed"] = topics_mentioned(headline, follows)
        if history:
            headline["thread"] = find_thread(headline, history, today)

    brief_headlines["following"] = find_followed_extras(candidates, picked, follows, skip_titles)
    return brief_headlines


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


def format_brief(today, brief_headlines, extra_sections=()):
    """
    Put the whole message together.

    `extra_sections` are optional extra bits of text (like the Sunday recap or
    your streak) that go after the headlines. To add a new feature, write a
    function that returns its text and pass it in here.

    Returns two things: the message text and its buttons.
    """
    following = brief_headlines.get("following", [])

    sections = [f"☀️ <b>TLDR Daily</b> · {today:%A, %d %B %Y}"]
    for key, (heading, _) in SECTIONS.items():
        sections.append(format_section(heading, brief_headlines[key]))
    sections.append(format_followed_section(following))
    sections.append(jargon_section(all_headlines(brief_headlines) + following))
    sections.extend(extra_sections)
    sections = [section for section in sections if section]  # drop empty ones

    footer = []
    if any(len(h["covered_by"]) > 1 for h in all_headlines(brief_headlines)):
        footer.append("🔥 = covered by multiple outlets")
    if brief_headlines["failed"]:
        footer.append(f"⚠️ Couldn't reach: {', '.join(brief_headlines['failed'])}")
    if footer:
        sections.append("<i>" + "\n".join(footer) + "</i>")

    buttons = [link_buttons(flag, brief_headlines[key]) for key, (_, flag) in SECTIONS.items()]
    buttons = [row for row in buttons if row]  # drop empty rows

    return "\n\n".join(sections), buttons
