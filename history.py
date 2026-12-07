"""
Remembers which headlines were sent, so the bot doesn't repeat them.

The history is saved in a small JSON file in the repo (data/sent_history.json).
After each morning's run, GitHub Actions commits the updated file back to
the repo, so tomorrow's run can read it. It looks like this:

    {
      "2026-12-08": ["Headline one", "Headline two", ...],
      "2026-12-09": [...]
    }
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
    """All the headlines sent in the remembered days, as one set."""
    return {title for titles in history.values() for title in titles}


def add_today(history, today, titles):
    """
    Record today's headlines and forget anything older than DAYS_TO_REMEMBER.
    `today` is a date object. Returns the updated history.
    """
    history[today.isoformat()] = titles
    oldest_to_keep = today - timedelta(days=DAYS_TO_REMEMBER)
    return {day: sent for day, sent in history.items() if date.fromisoformat(day) > oldest_to_keep}


def save_history(path, history):
    """Write the history back to the file (creating the folder if needed)."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as file:
        json.dump(history, file, indent=2, ensure_ascii=False, sort_keys=True)
        file.write("\n")
