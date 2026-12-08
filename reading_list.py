"""
Your reading list: stories you've saved to read later.

You save a story with the 🔖 button (on the brief or on /light), see the list
with /saved, and tick stories off with the ✅ buttons once you've read them.
The Sunday recap also reminds you what's still waiting.

Everything here is plain logic: no internet, no database.
"""

from datetime import date
from html import escape

MAX_SAVED = 50          # how many stories the list can hold
RECAP_REMINDERS = 5     # how many to show in the Sunday recap


def add_story(saved, headline, today):
    """
    Add a story to the list. Returns (updated list, message for you).
    The list is newest first. Each item gets an "id" number so it can be ticked off.
    """
    if any(item["link"] == headline["link"] for item in saved):
        return saved, "🔖 That's already in your reading list."
    if len(saved) >= MAX_SAVED:
        return saved, f"🔖 Your reading list is full ({MAX_SAVED}). Tick some off in /saved first."

    next_id = max((item["id"] for item in saved), default=0) + 1
    item = {
        "id": next_id,
        "title": headline["title"],
        "link": headline["link"],
        "source": headline["source"],
        "tags": headline.get("tags", []),
        "date": today.isoformat(),
    }
    return [item] + saved, "🔖 Saved for later. See your list with /saved."


def remove_story(saved, item_id):
    """Take a story off the list (you've read it). Returns the updated list."""
    return [item for item in saved if item["id"] != item_id]


def format_item(number, item):
    title = escape(item["title"], quote=False)
    link = escape(item["link"], quote=True)
    day = date.fromisoformat(item["date"])
    return f'{number}. <a href="{link}">{title}</a>\n   <i>{item["source"]} · saved {day:%a %d %b}</i>'


def reading_list_message(saved):
    """The /saved message and its ✅ buttons."""
    if not saved:
        return ("🔖 Your reading list is empty.\n\n"
                "Tap <b>🔖 Save for later</b> on the brief (or under /light) to add stories."), None

    lines = ["<b>🔖 Your reading list</b>", ""]
    lines += [format_item(i, item) for i, item in enumerate(saved, start=1)]
    lines += ["", "Tap ✅ when you've read one to tick it off."]

    buttons = [{"text": f"✅ {i}", "callback_data": f"done:{item['id']}"}
               for i, item in enumerate(saved, start=1)]
    rows = [buttons[i:i + 5] for i in range(0, len(buttons), 5)]  # 5 buttons per row
    return "\n".join(lines), rows


def reminder_section(saved):
    """For the Sunday recap: what's still waiting in your reading list."""
    if not saved:
        return ""
    lines = [f"<b>🔖 Still on your reading list ({len(saved)})</b>"]
    for item in saved[:RECAP_REMINDERS]:
        title = escape(item["title"], quote=False)
        lines.append(f'• <a href="{escape(item["link"], quote=True)}">{title}</a>')
    if len(saved) > RECAP_REMINDERS:
        lines.append(f"…and {len(saved) - RECAP_REMINDERS} more in /saved")
    return "\n".join(lines)
