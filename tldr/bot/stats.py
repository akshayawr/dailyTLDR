"""
The /stats command: a summary of your reading habit.

Everything here is plain logic: no internet, no database.
"""

from collections import Counter
from datetime import date, timedelta
from html import escape

from tldr.bot.reflection import streak

TOP_TAGS = 3


def longest_streak(takeaways):
    """The most days in a row you've ever written a takeaway."""
    days = sorted({date.fromisoformat(t["date"]) for t in takeaways})
    best = current = 0
    previous = None
    for day in days:
        current = current + 1 if previous and day - previous == timedelta(days=1) else 1
        best = max(best, current)
        previous = day
    return best


def top_tags(takeaways, saved):
    """The tags that come up most in the stories you write about and save."""
    counts = Counter(tag for item in takeaways + saved for tag in item.get("tags", []))
    return counts.most_common(TOP_TAGS)


def stats_message(takeaways, saved, follows, today):
    week_ago = today - timedelta(days=7)
    this_week = [t for t in takeaways if date.fromisoformat(t["date"]) > week_ago]
    recalls = sum(1 for t in takeaways if t.get("kind") == "recall")
    deep_reads = sum(1 for t in takeaways if t.get("kind") == "deep_read")

    lines = ["<b>📊 Your stats</b>", ""]
    lines.append(f"✍️ Streak: <b>{streak(takeaways, today)} days</b> (best: {longest_streak(takeaways)})")
    lines.append(f"📓 Takeaways: <b>{len(takeaways)}</b> total · {len(this_week)} this week")
    lines.append(f"     🧠 {recalls} recalls · 📖 {deep_reads} deep reads")
    lines.append(f"🔖 Reading list: {len(saved)} saved")

    tags = top_tags(takeaways, saved)
    if tags:
        lines.append("🏷️ You read most about: " + " · ".join(f"{tag} ({count})" for tag, count in tags))
    if follows:
        lines.append("📌 Following: " + ", ".join(escape(topic, quote=False) for topic in follows))
    if takeaways:
        first_day = min(date.fromisoformat(t["date"]) for t in takeaways)
        lines += ["", f"<i>Writing takeaways since {first_day:%d %b %Y}</i>"]
    return "\n".join(lines)
