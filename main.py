"""
TL;DR Daily - the entry point. GitHub Actions runs this file every morning.

What it does:
  1. Fetches the latest Singapore and world headlines from RSS feeds.
  2. Formats them into one short message.
  3. Sends that message to you on Telegram.

Run it yourself:
  - Preview only (prints the message, sends nothing):  DRY_RUN=1 python main.py
  - Really send it:  set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID, then  python main.py
"""

import os
from datetime import datetime, timedelta, timezone
from html import escape

from feeds import HEADLINES_PER_SECTION, SINGAPORE_FEEDS, WORLD_FEEDS
from news import get_headlines
from telegram_api import send_message

SINGAPORE_TIME = timezone(timedelta(hours=8))  # UTC+8


def format_headline(number, headline):
    """Format one headline as a few lines of Telegram-friendly HTML."""
    # escape() turns characters like < and & into safe codes, so a headline
    # containing them can't break Telegram's HTML formatting.
    title = escape(headline["title"], quote=False)
    link = escape(headline["link"], quote=True)
    blurb = escape(headline["blurb"], quote=False) if headline["blurb"] else f"via {headline['source']}"

    return f'{number}. <b>{title}</b>\n<i>{blurb}</i>\n<a href="{link}">Read on {headline["source"]}</a>'


def headlines_section(heading, feeds):
    """Build one section of the brief, e.g. the Singapore headlines."""
    headlines = get_headlines(feeds, HEADLINES_PER_SECTION)
    if not headlines:
        return f"<b>{heading}</b>\nCouldn't load headlines today."

    lines = [format_headline(i, h) for i, h in enumerate(headlines, start=1)]
    return f"<b>{heading}</b>\n\n" + "\n\n".join(lines)


def build_brief(today):
    """
    Put the whole message together.

    The brief is a list of sections joined together. To add a new feature
    later (a quiz, a streak counter, a Sunday recap), write a function that
    returns its text and add it to this list - nothing else needs to change.
    """
    sections = [
        f"☀️ <b>TL;DR Daily</b> — {today:%A, %d %B %Y}",
        headlines_section("🇸🇬 Singapore", SINGAPORE_FEEDS),
        headlines_section("🌍 World", WORLD_FEEDS),
    ]

    # Ideas for later:
    # sections.append(quiz_section())          # question about yesterday's news
    # sections.append(streak_section())        # "🔥 5-day streak!"
    # if today.weekday() == 6:                 # 6 means Sunday
    #     sections.append(week_in_review_section())

    return "\n\n".join(sections)


def main():
    today = datetime.now(SINGAPORE_TIME)
    brief = build_brief(today)

    if os.environ.get("DRY_RUN"):
        print(brief)
        return

    # These come from GitHub Secrets (or your terminal when testing).
    # They are never written in the code.
    bot_token = os.environ["TELEGRAM_BOT_TOKEN"]
    chat_id = os.environ["TELEGRAM_CHAT_ID"]

    send_message(bot_token, chat_id, brief)
    print("Brief sent!")


if __name__ == "__main__":
    main()
