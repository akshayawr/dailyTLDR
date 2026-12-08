"""
TLDR Daily - the evening job. GitHub Actions runs this file every day at 9 PM.

If you picked a story to read properly earlier today, it asks you to sum it
up in one line. If you didn't pick one, it does nothing - no nagging.
"""

import os
from datetime import datetime, timedelta, timezone

import storage
from reflection import deep_read_question, skip_button
from telegram_api import send_message

SINGAPORE_TIME = timezone(timedelta(hours=8))  # UTC+8


def main():
    today = datetime.now(SINGAPORE_TIME).date().isoformat()
    bot_token = os.environ["TELEGRAM_BOT_TOKEN"]
    chat_id = os.environ["TELEGRAM_CHAT_ID"]

    db = storage.connect()
    if not db:
        print("No database configured - nothing to do.")
        return

    pick = storage.load_pick(db, chat_id, today)
    if not pick:
        print("No story picked today - nothing to do.")
        return

    # If you already wrote about it today, don't ask again.
    already_written = any(
        t["date"] == today and t["title"] == pick["title"]
        for t in storage.load_takeaways(db, chat_id)
    )
    if already_written:
        print("Already wrote about today's pick - nothing to do.")
        return

    # Like the daily brief, this can be started by more than one trigger.
    # Only the first one should send the check-in.
    if storage.checkin_sent(db, chat_id, today) and not os.environ.get("FORCE"):
        print("Already sent today's check-in - skipping.")
        return

    send_message(bot_token, chat_id, deep_read_question(pick), skip_button())
    storage.set_waiting(db, chat_id, {"kind": "deep_read", "headline": pick})
    storage.mark_checkin_sent(db, chat_id, today)
    print("Check-in sent!")


if __name__ == "__main__":
    main()
