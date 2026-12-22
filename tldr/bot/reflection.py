"""
The "actually remember the news" features: recall questions, deep-read
check-ins, your journal of takeaways, and your streak.

There's no scoring or right/wrong here. The bot asks what you remember, you
answer in your own words, and it shows you the real summary to compare.
Putting things in your own words (called "retrieval practice") is one of
the most reliable ways to make information stick.

Everything in this file is plain logic: no internet, no database. That
makes it easy to test.
"""

from datetime import date, timedelta
from html import escape


def skip_button():
    return [[{"text": "Skip", "callback_data": "skip"}]]


def streak(takeaways, today):
    """
    How many days in a row you've written at least one takeaway.

    If you haven't written one yet today, the streak counts up to yesterday,
    so it doesn't look "broken" before you've had a chance to write.
    """
    days = {date.fromisoformat(t["date"]) for t in takeaways}
    day = today if today in days else today - timedelta(days=1)
    count = 0
    while day in days:
        count += 1
        day -= timedelta(days=1)
    return count


def streak_line(takeaways, today):
    """A short line for the bottom of the brief, or "" if there's no streak yet."""
    days = streak(takeaways, today)
    if days == 0:
        return ""
    return f"✍️ <b>{days}-day streak</b> of putting the news in your own words"


def choose_recall_story(yesterdays_headlines, picked_title=None):
    """
    Pick yesterday's story to ask you about: the most widely covered one.

    We skip stories without a blurb (we'd have nothing to show you afterwards)
    and the story you picked to read properly (you already wrote about that).
    """
    candidates = [
        h for h in yesterdays_headlines
        if isinstance(h, dict) and h.get("blurb") and h["title"] != picked_title
    ]
    if not candidates:
        return None
    # max() returns the first of any ties, which is the higher-ranked story.
    return max(candidates, key=lambda h: len(h["covered_by"]))


def recall_question(headline):
    title = escape(headline["title"], quote=False)
    return (
        "🧠 <b>Quick recall</b>\n\n"
        f"Yesterday's big story: <b>{title}</b>\n\n"
        "What do you remember about it? Reply with a line in your own words."
    )


def deep_read_question(headline, name=None, picked_last_night=False):
    title = escape(headline["title"], quote=False)
    hello = f"Hey {escape(name, quote=False)}! " if name else ""
    when = "Last night" if picked_last_night else "Earlier today"
    return (
        f"🌙 <b>{hello}Deep read check-in</b>\n\n"
        f"{when} you picked: <b>{title}</b>\n\n"
        "In one line, what was it about?"
    )


def reply_to_takeaway(question, streak_days, paragraphs=()):
    """
    What the bot says after you answer a question. For a recall question,
    `paragraphs` (the article's opening paragraphs, if we could read them)
    are shown so you can compare. Otherwise it falls back to the feed summary.
    """
    headline = question["headline"]
    lines = []
    if question["kind"] == "recall":
        # Show what the story was really about, to compare with what you remembered.
        lines.append("Here's what it was about:")
        if paragraphs:
            lines += [escape(paragraph, quote=False) for paragraph in paragraphs]
        else:
            lines.append(f"<i>{escape(headline['blurb'], quote=False)}</i>")
        lines.append(f'<a href="{escape(headline["link"], quote=True)}">Read the full story</a>')
        lines.append("")
    lines.append(f"✍️ Saved to your journal · <b>{streak_days}-day streak</b>")
    return "\n".join(lines)


def format_takeaway(takeaway):
    """One journal entry: • "what you wrote" on <story> (Tue)"""
    text = escape(takeaway["text"], quote=False)
    title = escape(takeaway["title"], quote=False)
    day = date.fromisoformat(takeaway["date"])
    return f"• “{text}”\n   <i>on {title} ({day:%a})</i>"


def journal_section(takeaways, today):
    """For the Sunday recap: everything you wrote in the past week."""
    week_ago = today - timedelta(days=7)
    this_week = [t for t in takeaways if date.fromisoformat(t["date"]) > week_ago]
    if not this_week:
        return ""
    # Oldest first, so it reads like a diary of the week.
    entries = [format_takeaway(t) for t in reversed(this_week)]
    return "<b>📓 Your week in your words</b>\n" + "\n".join(entries)
