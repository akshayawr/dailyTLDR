"""
Fetches headlines from RSS feeds, tidies them up, and picks the best ones.

The main function here is get_headlines(). It returns a list of headlines,
where each headline is a dictionary like:

    {"title": "...", "blurb": "...", "link": "https://...", "source": "CNA",
     "covered_by": ["CNA", "Straits Times"]}
"""

import html
import re

import feedparser

MAX_BLURB_LENGTH = 160

# Only the newest few stories from each feed are considered, so the brief stays fresh.
CANDIDATES_PER_FEED = 10

# Common words that don't tell us what a story is about.
# We ignore these when checking whether two headlines are about the same story.
STOPWORDS = {
    "the", "and", "for", "with", "from", "into", "over", "after", "about", "amid",
    "are", "was", "were", "has", "have", "had", "will", "would", "could", "should",
    "its", "his", "her", "their", "this", "that", "these", "those", "but", "not",
    "new", "says", "say", "said", "more", "than", "who", "what", "how", "why",
    "can", "may", "out", "off", "all", "you", "our", "been", "being", "him",
    "make", "makes", "set", "get", "gets", "just", "also", "now", "first",
}


def clean_text(text):
    """Remove HTML tags (like <p>) and codes (like &nbsp;) from a piece of text."""
    text = re.sub(r"<[^>]+>", " ", text)    # delete anything that looks like <tag>
    text = html.unescape(text)              # turn &amp; into &, &nbsp; into a space, etc.
    text = re.sub(r"\s+", " ", text)        # squash repeated spaces/newlines into one space
    return text.strip()


def make_blurb(summary, title):
    """Turn an article's summary into a short, one-line blurb."""
    # Some feeds (like The Guardian) put several paragraphs in the summary.
    # Only the first one is the actual summary.
    if "</p>" in summary:
        summary = summary.split("</p>")[0]
    blurb = clean_text(summary)

    # Some feeds (like Google News) just repeat the title as the summary.
    # A blurb that only repeats the title is useless, so we skip it.
    if not blurb or blurb.startswith(title):
        return ""

    # Keep only the first sentence, if there is one.
    first_sentence = re.split(r"(?<=[.!?])\s", blurb)[0]

    # If it's still too long, cut it at a word boundary and add "..."
    if len(first_sentence) > MAX_BLURB_LENGTH:
        first_sentence = first_sentence[:MAX_BLURB_LENGTH].rsplit(" ", 1)[0] + "..."

    return first_sentence


def mentions(text, phrase):
    """
    Whether `text` mentions `phrase` as a whole word or phrase (plural allowed).

    Lowercase phrases match any capitalisation: "tariff" matches "Tariffs".
    Phrases with capitals must match exactly, so "MAS" doesn't match "Christmas"
    or "mas", and "Budget" (Singapore's Budget) doesn't match "budget airline".
    """
    flags = re.IGNORECASE if phrase.islower() else 0
    return re.search(r"\b" + re.escape(phrase) + r"s?\b", text, flags) is not None


def important_words(title):
    """
    The words in a title that say what the story is about.
    "Singapore's GDP grows 3% in Q3" -> {"singapore", "gdp", "grows"}
    """
    words = re.findall(r"[a-z0-9]+", title.lower().replace("'s", "").replace("’s", ""))
    return {word for word in words if len(word) >= 3 and word not in STOPWORDS}


def same_story(title_a, title_b):
    """
    Guess whether two headlines are about the same news story.

    Different outlets word their headlines differently, so we can't compare
    them exactly. Instead we check how many important words they share.
    """
    words_a = important_words(title_a)
    words_b = important_words(title_b)
    if not words_a or not words_b:
        return False

    shared = words_a & words_b
    # They must share at least 3 important words, making up at least
    # 40% of the shorter headline.
    return len(shared) >= 3 and len(shared) / min(len(words_a), len(words_b)) >= 0.4


def fetch_feed(feed):
    """Download one RSS feed and return its headlines (newest first)."""
    parsed = feedparser.parse(feed["url"], agent="Mozilla/5.0 (TLDR Daily bot)")

    # feedparser doesn't crash on a broken feed, it just returns nothing.
    # We treat "no articles at all" as an error so we hear about it.
    if not parsed.entries:
        raise RuntimeError(f"no articles found ({parsed.get('bozo_exception', 'empty feed')})")

    headlines = []
    for entry in parsed.entries:
        title = clean_text(entry.get("title", ""))

        # Some feeds (like Google News) add " - Outlet name" to every title. Remove it.
        title = title.removesuffix(" - " + feed["name"])

        if not title or not entry.get("link"):
            continue

        headlines.append({
            "title": title,
            "blurb": make_blurb(entry.get("summary", ""), title),
            "link": entry["link"],
            "source": feed["name"],
            "paywalled": feed.get("paywalled", False),
            "unreadable": feed.get("unreadable", False),
        })
    return headlines


def take_turns(lists):
    """
    Merge several lists by taking one item from each in turn.
    take_turns([[a1, a2], [b1, b2]]) -> [a1, b1, a2, b2]
    """
    merged = []
    for position in range(max((len(items) for items in lists), default=0)):
        for items in lists:
            if position < len(items):
                merged.append(items[position])
    return merged


def needs_better_version(headline):
    """Whether this outlet is hard to read: behind a paywall, or blocks "Tell me more"."""
    return headline.get("paywalled") or headline.get("unreadable")


def better_version(headline, candidates):
    """If an easier-to-read outlet covers the same story, its version of it."""
    for other in candidates:
        if (not needs_better_version(other) and other["source"] in headline["covered_by"]
                and same_story(headline["title"], other["title"])):
            return other
    return None


def rank_headlines(headlines_per_feed, how_many, skip_titles=(), priority=None):
    """
    Choose the best `how_many` headlines.

    1. Mix the feeds together, taking turns, so the sources are balanced.
    2. Find out how many outlets are covering each story. A story that
       several outlets report on is probably the most important, so it goes first.
    3. Among stories with the same coverage, use `priority` (optional): a
       function that gives each headline a score, higher = more worth reading.
    4. Skip headlines we already sent recently, and don't show the same story twice.
    5. If a story's outlet is hard to read (paywalled, or blocks "Tell me more")
       but an easier outlet covers it too, use that one instead.
    """
    candidates = take_turns([items[:CANDIDATES_PER_FEED] for items in headlines_per_feed])

    for headline in candidates:
        sources = {headline["source"]}
        for other in candidates:
            if other["source"] != headline["source"] and same_story(headline["title"], other["title"]):
                sources.add(other["source"])
        # Put this headline's own source first, then the others alphabetically.
        headline["covered_by"] = [headline["source"]] + sorted(sources - {headline["source"]})

    # Most-covered stories first, then the highest priority. Python's sort is
    # "stable", so stories that tie stay in their mixed, newest-first order.
    def sort_key(headline):
        return len(headline["covered_by"]), priority(headline) if priority else 0

    candidates.sort(key=sort_key, reverse=True)

    picked = []
    for headline in candidates:
        if len(picked) == how_many:
            break
        if needs_better_version(headline):
            headline = better_version(headline, candidates) or headline
        if headline["title"] in skip_titles:
            continue
        if any(same_story(headline["title"], chosen["title"]) for chosen in picked):
            continue
        picked.append(headline)
    return picked


def fetch_all(feeds):
    """
    Download several feeds. Returns two things: a list of headlines for each
    feed, and the names of any feeds that failed.

    If one feed is down, we keep going with the others instead of crashing.
    """
    headlines_per_feed = []
    failed_sources = []
    for feed in feeds:
        try:
            headlines_per_feed.append(fetch_feed(feed))
        except Exception as error:
            print(f"Warning: could not read {feed['name']}: {error}")
            failed_sources.append(feed["name"])
    return headlines_per_feed, failed_sources


def get_headlines(feeds, how_many, skip_titles=()):
    """
    Fetch all the feeds and pick the best headlines.
    Returns two things: the headlines, and the names of any feeds that failed.
    """
    headlines_per_feed, failed_sources = fetch_all(feeds)
    return rank_headlines(headlines_per_feed, how_many, skip_titles), failed_sources
