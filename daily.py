"""
TLDR Daily - the daily brief. GitHub Actions runs this file every day at 12 PM.

What it does:
  1. Fetches the latest Singapore and world headlines from RSS feeds,
     skipping any it already sent in the last week.
  2. Sends them as one short message with "read more" buttons, plus a
     button to pick one story to read properly.
  3. Asks what you remember about yesterday's biggest story.
  On Sundays, it also adds a recap of the week and your takeaways.
  If anything goes wrong, it sends you an alert instead.

Run it yourself:
  - Preview only (prints the message, sends nothing):  DRY_RUN=1 python daily.py
  - Preview with the Sunday recap on any day:  RECAP=1 DRY_RUN=1 python daily.py
  - Really send it:  set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID, then  python daily.py
  - Send even if today's brief already went out:  FORCE=1 python daily.py
"""

import os
from datetime import datetime, timedelta, timezone

import storage
from brief import ACTION_ROW, all_headlines, fetch_brief_headlines, format_brief
from history import add_today, load_history, recently_sent_titles, save_history
from reading_list import reminder_section
from recap import week_in_review_section
from reflection import (choose_recall_story, journal_section, recall_question,
                        skip_button, streak_line)
from telegram_api import send_message

SINGAPORE_TIME = timezone(timedelta(hours=8))  # UTC+8
HISTORY_FILE = "data/sent_history.json"
SUNDAY = 6  # Python numbers the weekdays from Monday = 0 to Sunday = 6


def failure_alert(error):
    """A short message telling you the brief failed, with a link to the details."""
    # We only include the error's type (e.g. "ConnectionError"), not its full
    # text, because some errors contain the request URL - which has the bot token in it.
    alert = f"⚠️ <b>TLDR Daily failed today</b> ({type(error).__name__})."

    # GitHub Actions provides these, so we can link straight to the failed run's log.
    run_id = os.environ.get("GITHUB_RUN_ID")
    if run_id:
        run_url = f"{os.environ['GITHUB_SERVER_URL']}/{os.environ['GITHUB_REPOSITORY']}/actions/runs/{run_id}"
        alert += f'\n<a href="{run_url}">See what went wrong</a>'
    return alert


def build_daily_brief(today, history, takeaways, follows, saved, include_recap, tell_me_more=False):
    """Fetch the news and build the message. Returns (headlines, text, buttons)."""
    headlines = fetch_brief_headlines(recently_sent_titles(history), history, today, follows)

    extra_sections = []
    if include_recap:
        extra_sections.append(week_in_review_section(history, today))
        extra_sections.append(journal_section(takeaways, today))
        extra_sections.append(reminder_section(saved))
    extra_sections.append(streak_line(takeaways, today))

    text, buttons = format_brief(today, headlines, extra_sections, tell_me_more)
    return headlines, text, buttons


def send_recall_question(db, bot_token, chat_id, history, today):
    """Ask what you remember about yesterday's biggest story."""
    yesterday = today - timedelta(days=1)
    picked = storage.load_pick(db, chat_id, yesterday.isoformat())
    story = choose_recall_story(
        history.get(yesterday.isoformat(), []),
        picked_title=picked["title"] if picked else None,
    )
    if not story:
        return

    send_message(bot_token, chat_id, recall_question(story), skip_button())
    # Remember what we asked, so the webhook knows what your reply is about.
    storage.set_waiting(db, chat_id, {"kind": "recall", "headline": story})


def main():
    now = datetime.now(SINGAPORE_TIME)
    today = now.date()
    history = load_history(HISTORY_FILE)

    # The recap goes out on Sundays. Setting RECAP=1 shows it on any day, for testing.
    include_recap = today.weekday() == SUNDAY or bool(os.environ.get("RECAP"))

    # The database is optional: without it, you still get the brief,
    # just without the pick button, recall question, streak and journal.
    db = storage.connect()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "")
    takeaways = storage.load_takeaways(db, chat_id) if db else []
    follows = storage.load_follows(db, chat_id) if db else []
    saved = storage.load_saved(db, chat_id) if db else []

    if os.environ.get("DRY_RUN"):
        _, text, buttons = build_daily_brief(today, history, takeaways, follows, saved, include_recap)
        print(text)
        print("\nButtons:", [[button["text"] for button in row] for row in buttons])
        return

    # The brief can be started by more than one trigger (cron-job.org at 12:00,
    # plus GitHub's own schedule as a backup). Only the first one should send it.
    if today.isoformat() in history and not os.environ.get("FORCE"):
        print("Today's brief was already sent - skipping. (Set FORCE=1 to send it anyway.)")
        return

    # These come from GitHub Secrets (or your terminal when testing).
    # They are never written in the code.
    bot_token = os.environ["TELEGRAM_BOT_TOKEN"]

    try:
        headlines, text, buttons = build_daily_brief(
            today, history, takeaways, follows, saved, include_recap, tell_me_more=bool(db))
        if db:
            buttons.append(ACTION_ROW)
        send_message(bot_token, chat_id, text, buttons)

        # Remember everything that was sent, including the 📌 extras, so none of it repeats.
        history = add_today(history, today, all_headlines(headlines) + headlines["following"])
        save_history(HISTORY_FILE, history)

        if db:
            # Save today's headlines so the webhook can use them (for /today and picking).
            storage.save_brief(db, today.isoformat(), headlines)
            send_recall_question(db, bot_token, chat_id, history, today)
    except Exception as error:
        send_message(bot_token, chat_id, failure_alert(error))
        raise  # still fail the run, so it shows up red on GitHub

    print("Brief sent!")


if __name__ == "__main__":
    main()
