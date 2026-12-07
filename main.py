"""
TLDR Daily - the entry point. GitHub Actions runs this file every morning.

What it does:
  1. Fetches the latest Singapore and world headlines from RSS feeds,
     skipping any it already sent in the last week.
  2. Formats them into one short message with "read more" buttons.
  3. Sends that message to you on Telegram, and remembers what it sent.
  On Sundays, it also adds a recap of the week's biggest stories.
  If anything goes wrong, it sends you an alert instead.

Run it yourself:
  - Preview only (prints the message, sends nothing):  DRY_RUN=1 python main.py
  - Preview with the Sunday recap on any day:  RECAP=1 DRY_RUN=1 python main.py
  - Really send it:  set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID, then  python main.py
"""

import os
from datetime import datetime, timedelta, timezone
from html import escape

from feeds import HEADLINES_PER_SECTION, SINGAPORE_FEEDS, WORLD_FEEDS
from history import add_today, load_history, recently_sent_titles, save_history
from news import get_headlines
from recap import week_in_review_section
from telegram_api import send_message

SINGAPORE_TIME = timezone(timedelta(hours=8))  # UTC+8
HISTORY_FILE = "data/sent_history.json"
SUNDAY = 6  # Python numbers the weekdays from Monday = 0 to Sunday = 6


def format_headline(number, headline):
    """Format one headline as a few lines of Telegram-friendly HTML."""
    # escape() turns characters like < and & into safe codes, so a headline
    # containing them can't break Telegram's HTML formatting.
    title = escape(headline["title"], quote=False)

    # 🔥 marks a story that more than one outlet is covering.
    if len(headline["covered_by"]) > 1:
        title = "🔥 " + title

    lines = [f"{number}. <b>{title}</b>"]
    if headline["blurb"]:
        lines.append(f"<i>{escape(headline['blurb'], quote=False)}</i>")
    lines.append(f"— {' · '.join(headline['covered_by'])}")
    return "\n".join(lines)


def format_section(heading, headlines):
    """Build one section of the brief, e.g. the Singapore headlines."""
    if not headlines:
        return f"<b>{heading}</b>\nCouldn't load headlines today."

    lines = [format_headline(i, h) for i, h in enumerate(headlines, start=1)]
    return f"<b>{heading}</b>\n\n" + "\n\n".join(lines)


def make_buttons(flag, headlines):
    """One row of "read more" buttons for a section: [🇸🇬 1] [🇸🇬 2] [🇸🇬 3]"""
    return [(f"{flag} {i}", h["link"]) for i, h in enumerate(headlines, start=1)]


def build_brief(today, history, include_recap=False):
    """
    Put the whole message together.

    Returns three things: the message text, the buttons, and the list of
    headlines that were included (so we can remember them).

    The brief is a list of sections joined together. To add a new feature
    later (like a streak counter), write a function that returns its text
    and add it to the `sections` list.
    """
    skip_titles = recently_sent_titles(history)
    singapore, singapore_failed = get_headlines(SINGAPORE_FEEDS, HEADLINES_PER_SECTION, skip_titles)
    world, world_failed = get_headlines(WORLD_FEEDS, HEADLINES_PER_SECTION, skip_titles)
    all_headlines = singapore + world

    sections = [
        f"☀️ <b>TLDR Daily</b> · {today:%A, %d %B %Y}",
        format_section("🇸🇬 Singapore", singapore),
        format_section("🌍 World", world),
    ]

    if include_recap:
        recap = week_in_review_section(history, today.date())
        if recap:
            sections.append(recap)

    # Idea for later:
    # sections.append(streak_section())        # "🔥 5-day streak!"

    footer = []
    if any(len(h["covered_by"]) > 1 for h in all_headlines):
        footer.append("🔥 = covered by multiple outlets")
    failed = singapore_failed + world_failed
    if failed:
        footer.append(f"⚠️ Couldn't reach: {', '.join(failed)}")
    if footer:
        sections.append("<i>" + "\n".join(footer) + "</i>")

    buttons = [make_buttons("🇸🇬", singapore), make_buttons("🌍", world)]
    buttons = [row for row in buttons if row]  # drop empty rows

    return "\n\n".join(sections), buttons, all_headlines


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


def main():
    today = datetime.now(SINGAPORE_TIME)
    history = load_history(HISTORY_FILE)

    # The recap goes out on Sundays. Setting RECAP=1 shows it on any day, for testing.
    include_recap = today.weekday() == SUNDAY or bool(os.environ.get("RECAP"))

    if os.environ.get("DRY_RUN"):
        brief, buttons, _ = build_brief(today, history, include_recap)
        print(brief)
        print("\nButtons:", [[label for label, _ in row] for row in buttons])
        return

    # These come from GitHub Secrets (or your terminal when testing).
    # They are never written in the code.
    bot_token = os.environ["TELEGRAM_BOT_TOKEN"]
    chat_id = os.environ["TELEGRAM_CHAT_ID"]

    try:
        brief, buttons, headlines = build_brief(today, history, include_recap)
        send_message(bot_token, chat_id, brief, buttons)
    except Exception as error:
        send_message(bot_token, chat_id, failure_alert(error))
        raise  # still fail the run, so it shows up red on GitHub

    history = add_today(history, today.date(), headlines)
    save_history(HISTORY_FILE, history)
    print("Brief sent!")


if __name__ == "__main__":
    main()
