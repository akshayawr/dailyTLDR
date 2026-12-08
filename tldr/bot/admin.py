"""
/admin: how the bot is doing, for the owner only.

Plain logic: it takes numbers already loaded from the database and turns
them into a message, so it's easy to test.
"""

from datetime import date, timedelta


def admin_message(subscriber_count, events, active_this_week, active_today, today):
    """
    `events` is the join/leave log, `active_this_week` and `active_today` are
    sets of chat IDs. "Active" means they sent a message or tapped a button.
    """
    week_ago = today - timedelta(days=7)
    recent = [e for e in events if date.fromisoformat(e["date"]) > week_ago]
    joined = sum(1 for e in recent if e["kind"] == "join")
    left = sum(1 for e in recent if e["kind"] == "leave")
    share = round(100 * len(active_this_week) / subscriber_count) if subscriber_count else 0

    return "\n".join([
        "🛠️ <b>Admin</b>",
        "",
        f"👥 Subscribers: <b>{subscriber_count}</b>",
        f"📈 Past 7 days: +{joined} joined · −{left} left",
        f"🔥 Active in the past 7 days: <b>{len(active_this_week)}</b> ({share}% of subscribers)",
        f"☀️ Active today: {len(active_today)}",
        "",
        "<i>Active = sent a message or tapped a button.</i>",
    ])
