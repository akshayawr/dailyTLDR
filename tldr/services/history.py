"""
Remembers which headlines were sent, so the bot doesn't repeat them.

The history is saved in a small JSON file in the repo (data/sent_history.json).
After each day's run, GitHub Actions commits the updated file back to
the repo, so tomorrow's run can read it. It looks like this:

    {
      "2026-12-08": [
        {"title": "Headline one", "blurb": "...", "link": "https://...",
         "covered_by": ["CNA", "Straits Times"]},
        ...
      ],
      "2026-12-09": [...]
    }

(Older history files stored just the title text for each headline, like
"Headline one". The code below accepts both, so old files keep working.)
"""

import json
import os
from datetime import date, timedelta

DAYS_TO_REMEMBER = 7


def load_history(path):
    """Read the history file. If it doesn't exist yet, start with an empty history."""
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as file:
        return json.load(file)


def recently_sent_titles(history):
    """All the headline titles sent in the remembered days, as one set."""
    titles = set()
    for sent in history.values():
        for item in sent:
            # Old history files stored plain titles; new ones store dictionaries.
            titles.add(item if isinstance(item, str) else item["title"])
    return titles


def add_today(history, today, headlines):
    """
    Record today's headlines and forget anything older than DAYS_TO_REMEMBER.
    `today` is a date object. Returns the updated history.
    """
    # Add to the day's list rather than replacing it, in case the bot runs
    # more than once in a day (e.g. a manual test run after the scheduled one).
    history.setdefault(today.isoformat(), []).extend(
        {"title": h["title"], "blurb": h["blurb"], "link": h["link"],
         "covered_by": h["covered_by"], "tags": h.get("tags", [])}
        for h in headlines
    )
    oldest_to_keep = today - timedelta(days=DAYS_TO_REMEMBER)
    return {day: sent for day, sent in history.items() if date.fromisoformat(day) > oldest_to_keep}


def save_history(path, history):
    """Write the history back to the file (creating the folder if needed)."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as file:
        json.dump(history, file, indent=2, ensure_ascii=False, sort_keys=True)
        file.write("\n")
