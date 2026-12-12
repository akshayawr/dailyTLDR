"""
TLDR Daily - the evening job. GitHub Actions runs this file every day at 9 PM.

For each subscriber who picked a story to read properly earlier today, it asks
them to sum it up in one line. Anyone who didn't pick one hears nothing - no nagging.
"""

import os
from datetime import datetime, timedelta, timezone

from tldr.services import storage
from jobs.daily import send_to_everyone
from tldr.bot.reflection import deep_read_question, skip_button
from tldr.services.telegram_api import send_message

SINGAPORE_TIME = timezone(timedelta(hours=8))  # UTC+8
CHECKIN_HOUR = 21  # 9 PM: check-ins are never sent earlier than this (Singapore time)
EVERYONE = "everyone"  # used in place of a chat ID, to note that the whole job ran today


def reason_to_skip(db, now, force):
    """
    Why this run shouldn't send check-ins, or None if it should.

    Like the daily brief, several triggers start this job and GitHub's can be
    many hours late, so the first run from 9 PM sends and the others skip.
    """
    if force:
        return None
    if now.hour < CHECKIN_HOUR:
        return f"It's only {now:%H:%M} in Singapore"
    if storage.checkin_sent(db, EVERYONE, now.date().isoformat()):
        return "Tonight's check-ins were already sent"
    return None


def check_in(db, bot_token, chat_id, today):
    """Send one subscriber their check-in, if they picked a story and haven't written about it."""
    pick = storage.load_pick(db, chat_id, today)
    if not pick:
        return

    # If they already wrote about it today, don't ask again.
    already_written = any(
        t["date"] == today and t["title"] == pick["title"]
        for t in storage.load_takeaways(db, chat_id)
    )
    if already_written:
        return

    # Like the daily brief, this can be started by more than one trigger.
    # Only the first one should send the check-in.
    if storage.checkin_sent(db, chat_id, today) and not os.environ.get("FORCE"):
        return

    question = deep_read_question(pick, storage.load_name(db, chat_id))
    send_message(bot_token, chat_id, question, skip_button())
    storage.set_waiting(db, chat_id, {"kind": "deep_read", "headline": pick})
    storage.mark_checkin_sent(db, chat_id, today)


def main():
    now = datetime.now(SINGAPORE_TIME)
    today = now.date().isoformat()
    bot_token = os.environ["TELEGRAM_BOT_TOKEN"]
    owner = os.environ["TELEGRAM_CHAT_ID"]

    db = storage.connect()
    if not db:
        print("No database configured - nothing to do.")
        return

    skip = reason_to_skip(db, now, force=os.environ.get("FORCE"))
    if skip:
        print(f"{skip} - skipping. (Set FORCE=1 to send anyway.)")
        return

    subscribers = storage.load_subscribers(db) or [owner]
    send_to_everyone(db, bot_token, owner, subscribers, lambda chat_id: check_in(db, bot_token, chat_id, today))
    storage.mark_checkin_sent(db, EVERYONE, today)
    print(f"Checked in on {len(subscribers)} subscribers.")


if __name__ == "__main__":
    main()
