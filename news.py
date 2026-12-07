"""
Fetches headlines from RSS feeds and tidies them up.

The main function here is get_headlines(). It takes a list of feeds and
returns a list of headlines, where each headline is a dictionary like:

    {"title": "...", "blurb": "...", "link": "https://...", "source": "CNA"}
"""

import html
import re

import feedparser

MAX_BLURB_LENGTH = 160


def clean_text(text):
    """Remove HTML tags (like <p>) and codes (like &nbsp;) from a piece of text."""
    text = re.sub(r"<[^>]+>", " ", text)    # delete anything that looks like <tag>
    text = html.unescape(text)              # turn &amp; into &, &nbsp; into a space, etc.
    text = re.sub(r"\s+", " ", text)        # squash repeated spaces/newlines into one space
    return text.strip()


def make_blurb(summary, title):
    """Turn an article's summary into a short, one-line blurb."""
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


def fetch_feed(feed):
    """Download one RSS feed and return its headlines (newest first)."""
    parsed = feedparser.parse(feed["url"], agent="Mozilla/5.0 (TLDR Daily bot)")

    headlines = []
    for entry in parsed.entries:
        title = clean_text(entry.get("title", ""))

        # Google News adds " - Reuters" to the end of every title. Remove it.
        title = title.removesuffix(" - " + feed["name"])

        if not title or not entry.get("link"):
            continue

        headlines.append({
            "title": title,
            "blurb": make_blurb(entry.get("summary", ""), title),
            "link": entry["link"],
            "source": feed["name"],
        })
    return headlines


def get_headlines(feeds, how_many):
    """
    Get `how_many` headlines, taking turns between the feeds so the
    sources are mixed (e.g. CNA, Straits Times, CNA).

    If one feed is down, we keep going with the others instead of crashing.
    """
    all_feeds = []
    for feed in feeds:
        try:
            all_feeds.append(fetch_feed(feed))
        except Exception as error:
            print(f"Warning: could not read {feed['name']}: {error}")

    picked = []
    seen_titles = set()
    position = 0
    while len(picked) < how_many and any(position < len(items) for items in all_feeds):
        for items in all_feeds:
            if position < len(items) and len(picked) < how_many:
                headline = items[position]
                if headline["title"] not in seen_titles:
                    picked.append(headline)
                    seen_titles.add(headline["title"])
        position += 1

    return picked
