"""
Developing stories: linking today's headline to earlier days of the same story.

Headlines make little sense when you've missed the background. If today's
story continues one from earlier in the week, "Tell me more" shows the earlier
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


# --- Stories you follow (🧵 Follow this story) -----------------------------------
#
# Tapping "🧵 Follow this story" saves the story like this:
#
#     {"title": "Fare review panel meets",       the headline you followed
#      "latest": "MRT fares to rise next year",  the newest headline about it
#      "since": "2026-12-08", "last_seen": "2026-12-10"}
#
# Each day, headlines related() to either title count as news on the story,
# even if they didn't make the top 3. Matching against the newest headline too
# lets the story drift: day 5's headline may share nothing with day 1's.

MAX_STORIES = 5
QUIET_DAYS_BEFORE_DROPPING = 14


def follows_story(title, story):
    """Is this headline news on a story you follow?"""
    return title in (story["title"], story["latest"]) or any(
        related(title, earlier) for earlier in (story["title"], story["latest"]))


def is_following(stories, title):
    """Is this exact headline already one of your followed stories?"""
    return any(title in (story["title"], story["latest"]) for story in stories)


def start_following(stories, headline, today):
    """Add a story. Returns the new list (unchanged if it's already followed or full)."""
    if is_following(stories, headline["title"]) or len(stories) >= MAX_STORIES:
        return stories
    day = today.isoformat()
    return stories + [{"title": headline["title"], "latest": headline["title"], "since": day, "last_seen": day}]


def stop_following(stories, title):
    return [story for story in stories if title not in (story["title"], story["latest"])]


def update_stories(stories, todays_titles, today):
    """
    After today's brief: move each story's "latest" to today's headline about
    it, and drop stories with no news for QUIET_DAYS_BEFORE_DROPPING days.
    """
    updated = []
    for story in stories:
        news = [title for title in todays_titles if follows_story(title, story)]
        if news:
            story = {**story, "latest": news[0], "last_seen": today.isoformat()}
        if (today - date.fromisoformat(story["last_seen"])).days < QUIET_DAYS_BEFORE_DROPPING:
            updated.append(story)
    return updated
