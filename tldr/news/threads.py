"""
Developing stories: linking today's headline to earlier days of the same story.

Headlines make little sense when you've missed the background. If today's
story continues one from earlier in the week, the brief shows the earlier
headline too, so you can follow how it unfolds:

    🧵 Follow-up to Tue's: Eisenkot in talks to broaden coalition...

Follow-ups are worded differently from the original ("Eisenkot in talks to
broaden coalition" -> "Eisenkot's plan could make him Israel's next PM"), so
this uses a looser check than news.same_story(): the two headlines must share
at least two important words, and at least one of them must be a name
(a capitalised word like "Eisenkot" or "EDB").
"""

import re
from datetime import date

from tldr.news.fetch import important_words

# Names that appear in so many stories that sharing them means nothing.
COMMON_NAMES = {
    "singapore", "pore", "singaporean", "singaporeans", "us", "uk", "eu", "un",
    "china", "chinese", "india", "japan", "malaysia", "indonesia", "asia", "asian",
    "europe", "european", "america", "american", "world", "government", "minister",
    "president", "police", "court", "man", "woman", "new", "exclusive",
}


def capitalised_words(title):
    """Words written with a capital letter, e.g. "Eisenkot's plan" -> {"eisenkot"}."""
    words = re.findall(r"[A-Za-z0-9]+(?:['’][A-Za-z]+)?", title)
    return {re.sub(r"['’]s$", "", word).lower() for word in words if word[0].isupper()}


def related(title_a, title_b):
    """Guess whether two headlines are part of the same developing story."""
    words_a = important_words(title_a)
    words_b = important_words(title_b)
    shared = words_a & words_b
    if len(shared) < 2 or len(shared) / min(len(words_a), len(words_b)) < 0.25:
        return False
    shared_names = capitalised_words(title_a) & capitalised_words(title_b) - COMMON_NAMES
    return bool(shared & shared_names)


def find_thread(headline, history, today):
    """
    Look for earlier days of this story in the history (the past week's headlines).
    Returns {"title": ..., "date": "2026-12-08", "days": 2} for the most recent
    earlier headline and how many days it's been in the brief, or None.
    """
    earlier = []
    for day, sent in history.items():
        if date.fromisoformat(day) >= today:
            continue
        for item in sent:
            # Old history files stored plain titles; new ones store dictionaries.
            title = item if isinstance(item, str) else item["title"]
            if title != headline["title"] and related(headline["title"], title):
                earlier.append((day, title))

    if not earlier:
        return None
    latest_day, latest_title = max(earlier)
    return {"title": latest_title, "date": latest_day, "days": len({day for day, _ in earlier})}


def thread_intro(thread, apostrophe="'"):
    """
    How a developing story is introduced, before the earlier headline:

        Follow-up to Tue's                            (seen on one earlier day)
        Day 3 of this story · follow-up to Tue's      (seen on two or more)

    "days" counts the earlier days the story was in the brief, so today is
    day days + 1. Briefs saved before the count existed have no "days".
    """
    day = date.fromisoformat(thread["date"])
    earlier_days = thread.get("days", 1)
    if earlier_days < 2:
        return f"Follow-up to {day:%a}{apostrophe}s"
    return f"Day {earlier_days + 1} of this story · follow-up to {day:%a}{apostrophe}s"
