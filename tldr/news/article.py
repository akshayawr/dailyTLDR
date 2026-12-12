"""
Reads the opening paragraphs of a news article, for "Tell me more".

News feeds only give a one-sentence summary. To actually understand a story
you need the first few paragraphs, so this downloads the article's web page
and pulls out the text inside its <p> (paragraph) tags.

It works for CNA, BBC and Straits Times (whose opening paragraphs are shown
before the paywall). Some sites, like The Guardian, block automated readers;
for those, fetch_paragraphs() returns an empty list and the bot falls back to
the feed's summary.
"""

import re
from html.parser import HTMLParser

import requests

MAX_PARAGRAPHS = 3
MAX_CHARACTERS = 1200     # keeps the message short enough to read on a phone
MIN_PARAGRAPH_LENGTH = 60  # shorter <p> tags are usually bylines, dates or buttons

# Parts of a web page that aren't the article itself.
SKIPPED_TAGS = {"header", "footer", "nav", "aside", "figure", "figcaption", "script", "style", "form"}

# Paragraphs containing these are site clutter, not news.
CLUTTER = ["sign up", "subscribe", "newsletter", "copyright", "all rights reserved",
           "download the", "follow us", "advertisement", "click here", "whatsapp channel"]


class ParagraphFinder(HTMLParser):
    """Walks through a web page and collects the text of each <p> tag."""

    def __init__(self):
        super().__init__()
        self.paragraphs = []
        self.current = None  # the text of the <p> we're inside, or None
        self.skip_depth = 0  # how many SKIPPED_TAGS we're inside

    def handle_starttag(self, tag, attrs):
        if tag in SKIPPED_TAGS:
            self.skip_depth += 1
        elif tag == "p" and self.skip_depth == 0:
            self.current = []

    def handle_endtag(self, tag):
        if tag in SKIPPED_TAGS:
            self.skip_depth = max(0, self.skip_depth - 1)
        elif tag == "p" and self.current is not None:
            text = re.sub(r"\s+", " ", "".join(self.current)).strip()
            if text:
                self.paragraphs.append(text)
            self.current = None

    def handle_data(self, data):
        if self.current is not None:
            self.current.append(data)


def pick_paragraphs(html, skip_text="", max_paragraphs=MAX_PARAGRAPHS, max_characters=MAX_CHARACTERS):
    """
    The first few real paragraphs of an article's HTML.
    `skip_text` (the feed summary) is left out, so we don't repeat it.
    """
    finder = ParagraphFinder()
    finder.feed(html)

    picked = []
    total = 0
    for paragraph in finder.paragraphs:
        if len(paragraph) < MIN_PARAGRAPH_LENGTH:
            continue
        if any(word in paragraph.lower() for word in CLUTTER):
            continue
        if paragraph == skip_text or paragraph in picked:
            continue
        if total + len(paragraph) > max_characters and picked:
            break
        picked.append(paragraph)
        total += len(paragraph)
        if len(picked) == max_paragraphs:
            break
    return picked


def fetch_paragraphs(url, skip_text="", max_paragraphs=MAX_PARAGRAPHS, max_characters=MAX_CHARACTERS):
    """Download an article and return its opening paragraphs, or [] if that fails."""
    try:
        response = requests.get(url, headers={"User-Agent": "Mozilla/5.0 (TLDR Daily bot)"}, timeout=10)
        if not response.ok:
            return []
        return pick_paragraphs(response.text, skip_text, max_paragraphs, max_characters)
    except requests.RequestException:
        return []
