"""
How the bot replies when you message it or tap a button.

Telegram sends every message and button tap to our webhook (api/webhook.py)
as an "update" - a dictionary describing what happened. handle_update()
looks at it and decides what to do.

The kinds of things that can happen:
  - You send a command like /today          -> handle_command()
  - You send normal text (e.g. a takeaway)  -> handle_text()
  - You tap a button with callback data     -> handle_button()
"""

from datetime import datetime, timedelta, timezone
from html import escape

import storage
from brief import SECTIONS, fetch_brief_headlines, format_brief, format_section, link_buttons
from feeds import SINGAPORE_FEEDS, WORLD_FEEDS
from news import get_headlines
from reflection import format_takeaway, reply_to_takeaway, streak
from telegram_api import answer_button, send_message

SINGAPORE_TIME = timezone(timedelta(hours=8))  # UTC+8
LATEST_HEADLINES = 5  # how many headlines /sg and /world show

# The bot's commands. setup_webhook.py sends this list to Telegram, so it
# appears in the chat's Menu button.
COMMANDS = [
    ("today", "Get today's brief"),
    ("sg", "Latest Singapore headlines"),
    ("world", "Latest world headlines"),
    ("streak", "See your streak"),
    ("journal", "Your recent takeaways"),
    ("help", "What this bot does"),
]

HELP_TEXT = (
    "☀️ <b>TLDR Daily</b>\n\n"
    "Every morning at 7:30 I send you 3 Singapore and 3 world headlines.\n\n"
    "To help the news actually stick:\n"
    "🧠 I'll ask what you remember about yesterday's big story. Reply in your own words, "
    "then I'll show you what it was really about.\n"
    "📖 Tap <b>Pick one to read properly</b> on the brief, and I'll check in at 9 PM.\n"
    "✍️ Each day you write a takeaway adds to your streak.\n\n"
    + "\n".join(f"/{name} - {description}" for name, description in COMMANDS)
)


def today_in_singapore():
    return datetime.now(SINGAPORE_TIME).date()


def handle_update(update, db, bot_token, owner_chat_id):
    """Work out what kind of update this is and pass it to the right function."""
    if "callback_query" in update:
        handle_button(update["callback_query"], db, bot_token, owner_chat_id)
    elif "message" in update and "text" in update["message"]:
        message = update["message"]
        chat_id = message["chat"]["id"]

        # For now, the bot only talks to you (its owner).
        if str(chat_id) != str(owner_chat_id):
            send_message(bot_token, chat_id, "🔒 TLDR Daily is private for now.")
            return

        text = message["text"].strip()
        if text.startswith("/"):
            handle_command(text, chat_id, db, bot_token)
        else:
            handle_text(text, chat_id, db, bot_token)


# --- Commands -----------------------------------------------------------------

def handle_command(text, chat_id, db, bot_token):
    # "/today@TLDRDailyBot extra words" -> "today"
    command = text.split()[0][1:].split("@")[0].lower()

    if command == "today":
        send_today(chat_id, db, bot_token)
    elif command == "sg":
        send_latest(chat_id, bot_token, "singapore", SINGAPORE_FEEDS)
    elif command == "world":
        send_latest(chat_id, bot_token, "world", WORLD_FEEDS)
    elif command == "streak":
        send_streak(chat_id, db, bot_token)
    elif command == "journal":
        send_journal(chat_id, db, bot_token)
    else:  # /start, /help, or anything we don't recognise
        send_message(bot_token, chat_id, HELP_TEXT)


def send_today(chat_id, db, bot_token):
    """Re-send this morning's brief. Before 7:30 AM, build a fresh one instead."""
    today = today_in_singapore()
    headlines = storage.load_brief(db, today.isoformat()) if db else None
    if not headlines:
        headlines = fetch_brief_headlines()
    text, buttons = format_brief(today, headlines)
    send_message(bot_token, chat_id, text, buttons)


def send_latest(chat_id, bot_token, section, feeds):
    """The newest headlines from one section, fetched right now."""
    heading, flag = SECTIONS[section]
    headlines, _ = get_headlines(feeds, LATEST_HEADLINES)
    text = format_section(f"{heading} · latest", headlines)
    send_message(bot_token, chat_id, text, [link_buttons(flag, headlines)])


def send_streak(chat_id, db, bot_token):
    takeaways = storage.load_takeaways(db, chat_id)
    days = streak(takeaways, today_in_singapore())
    if not takeaways:
        text = ("✍️ No streak yet.\n\nAnswer a recall question or check in on a deep read, "
                "and each day you write something adds to your streak.")
    else:
        text = (f"✍️ <b>{days}-day streak</b>\n"
                f"📓 {len(takeaways)} takeaways written in total")
    send_message(bot_token, chat_id, text)


def send_journal(chat_id, db, bot_token):
    takeaways = storage.load_takeaways(db, chat_id)[:7]
    if not takeaways:
        send_message(bot_token, chat_id, "📓 Your journal is empty. Your takeaways will show up here.")
        return
    entries = [format_takeaway(t) for t in takeaways]
    send_message(bot_token, chat_id, "<b>📓 Your recent takeaways</b>\n\n" + "\n\n".join(entries))


# --- Normal text (your takeaways) --------------------------------------------

def handle_text(text, chat_id, db, bot_token):
    """If the bot asked you something, your message is the answer. Save it."""
    question = storage.get_waiting(db, chat_id)
    if not question:
        send_message(bot_token, chat_id, "Send /help to see what I can do.")
        return

    today = today_in_singapore()
    headline = question["headline"]
    storage.add_takeaway(db, chat_id, {
        "date": today.isoformat(),
        "kind": question["kind"],
        "title": headline["title"],
        "link": headline["link"],
        "text": text,
    })
    storage.clear_waiting(db, chat_id)

    days = streak(storage.load_takeaways(db, chat_id), today)
    send_message(bot_token, chat_id, reply_to_takeaway(question, days))


# --- Buttons ------------------------------------------------------------------

def handle_button(callback, db, bot_token, owner_chat_id):
    """
    A button with "callback data" was tapped. The data tells us which one:
        "skip"            - skip the current question
        "pick"            - show the stories to choose from
        "pick:world:2"    - you chose the 3rd world story (counting from 0)
    """
    chat_id = callback["message"]["chat"]["id"]
    data = callback.get("data", "")

    if str(chat_id) != str(owner_chat_id):
        answer_button(bot_token, callback["id"])
        return

    if data == "skip":
        storage.clear_waiting(db, chat_id)
        answer_button(bot_token, callback["id"], "No worries, skipped 👍")
    elif data == "pick":
        answer_button(bot_token, callback["id"])
        show_pick_options(chat_id, db, bot_token)
    elif data.startswith("pick:"):
        _, section, index = data.split(":")
        answer_button(bot_token, callback["id"])
        save_pick(chat_id, db, bot_token, section, int(index))
    else:
        answer_button(bot_token, callback["id"])


def show_pick_options(chat_id, db, bot_token):
    headlines = storage.load_brief(db, today_in_singapore().isoformat())
    if not headlines:
        send_message(bot_token, chat_id, "There's no brief for today yet. Try again after 7:30 AM.")
        return

    buttons = [
        [{"text": f"{flag} {i + 1}", "callback_data": f"pick:{key}:{i}"}
         for i in range(len(headlines[key]))]
        for key, (_, flag) in SECTIONS.items()
    ]
    send_message(bot_token, chat_id, "📖 Which story will you read properly today?", buttons)


def save_pick(chat_id, db, bot_token, section, index):
    today = today_in_singapore().isoformat()
    headlines = storage.load_brief(db, today)
    if not headlines or section not in SECTIONS or index >= len(headlines[section]):
        send_message(bot_token, chat_id, "That brief has expired. Pick from today's brief instead.")
        return

    headline = headlines[section][index]
    storage.save_pick(db, chat_id, today, headline)

    title = escape(headline["title"], quote=False)
    text = (f"📖 Good pick: <b>{title}</b>\n\n"
            "Take your time with it. I'll check in at 9 PM to hear what you took away.")
    send_message(bot_token, chat_id, text, [[{"text": "Open the article", "url": headline["link"]}]])
