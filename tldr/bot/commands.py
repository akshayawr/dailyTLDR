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

from tldr.bot import episodes, reading_list
from tldr.bot.admin import admin_message
from tldr.services import storage
from tldr.news.article import fetch_paragraphs
from tldr.news.brief import (ACTION_ROW, SECTIONS, fetch_brief_headlines, fetch_light_headlines,
                   format_brief, format_section, link_buttons, tell_me_more_message)
from tldr.news.feeds import SINGAPORE_FEEDS, WORLD_FEEDS
from tldr.news.fetch import get_headlines
from tldr.bot.reflection import format_takeaway, reply_to_takeaway, streak
from tldr.bot.stats import stats_message
from tldr.news import ask, threads
from tldr.services import articles_db
from tldr.services.gemini import GeminiError
from tldr.services.telegram_api import answer_button, send_message, send_typing

SINGAPORE_TIME = timezone(timedelta(hours=8))  # UTC+8
LATEST_HEADLINES = 5  # how many headlines /sg and /world show
MAX_FOLLOWS = 10       # how many topics you can follow
MAX_TOPIC_LENGTH = 30
MAX_NAME_LENGTH = 30
MAX_SUBSCRIBERS = 200  # keeps the bot well inside the free plans it runs on

# Commands that fetch news live and take a few seconds, so we show "typing..." first.
SLOW_COMMANDS = {"today", "sg", "world", "light", "ask"}
ASKS_PER_DAY = 5  # per person, so a few people can't use up the free Gemini quota for everyone

# When the messages arrive, for the bot's replies. The actual times are set in
# cron-job.org (with backup schedules in .github/workflows, and BRIEF_HOUR in
# jobs/daily.py) - if you change them there, change them here too.
BRIEF_TIME = "10 AM"  # the brief is fetched then; on Sundays it's sent then too
CHECKIN_TIME = "9 PM"
CHECKIN_HOUR = 21
VIDEO_TIME = "about 9 PM"  # the daily video, Monday to Saturday, after the check-ins (see jobs/daily_video.py)

# The commands in the chat's Menu button (jobs/setup_webhook.py sends this list to
# Telegram). It's short on purpose: the rest are in MORE_COMMANDS.
COMMANDS = [
    ("today", "Get today's brief"),
    ("ask", "Ask about the news, e.g. /ask why are fares rising?"),
    ("saved", "Your reading list"),
    ("journal", "Your recent takeaways"),
    ("follow", "Follow a topic, e.g. /follow Fed"),
    ("help", "What this bot does, and more commands"),
]

# These work too, but are only listed in /help.
MORE_COMMANDS = [
    ("sg", "Latest Singapore headlines"),
    ("world", "Latest world headlines"),
    ("light", "Lighter reads for a heavy day"),
    ("stats", "Your streak and reading stats"),
    ("unfollow", "Stop following a topic"),
    ("name", "Change what I call you"),
    ("stop", "Unsubscribe and delete your data"),
]

# Only shown in the owner's (your) menu. See jobs/setup_webhook.py.
OWNER_COMMANDS = [
    ("admin", "Subscribers and activity (only you see this)"),
]

HELP_TEXT = (
    "☀️ <b>TLDR Daily</b>\n\n"
    f"Every evening at {VIDEO_TIME} I send you a one-minute video of the day's top news. "
    "Tap 📰 under it for the full brief: 3 Singapore and 3 world headlines. "
    f"On Sundays the brief comes at {BRIEF_TIME} instead, with a recap of the week.\n\n"
    "To help the news actually stick:\n"
    "🧠 I'll ask what you remember about one of the day's stories. Reply in your own words, "
    "then I'll show you what it was really about.\n"
    f"📖 Tap <b>Pick one to read</b> on the brief, and I'll check in at {CHECKIN_TIME} to hear what you took away.\n"
    "🔖 Tap <b>Save for later</b> to add a story to your reading list (/saved).\n"
    "✍️ Each day you write a takeaway adds to your streak.\n\n"
    "To help the news make sense:\n"
    "🧵 If a story continues one from earlier in the week, I'll show you the earlier headline.\n"
    "📘 I'll explain jargon like GDP or CPF when it comes up.\n"
    "🏷️ Tags show why a story matters to you, like 💰 Your wallet.\n"
    "📌 Follow topics with /follow, and I'll flag every story about them.\n"
    "❓ /ask a question about the news, and I'll answer from articles I've saved, with sources.\n"
    "🧵 Tap <b>Follow this story</b> under Tell me more, and I'll flag new developments on it.\n\n"
    + "\n".join(f"/{name} - {description}" for name, description in COMMANDS[:-1])
    + "\n\n<b>More commands</b>\n"
    + "\n".join(f"/{name} - {description}" for name, description in MORE_COMMANDS)
)


def today_in_singapore():
    return datetime.now(SINGAPORE_TIME).date()


def is_private_chat(message):
    """The bot only works in one-to-one chats, not groups, so every brief is personal."""
    return message.get("chat", {}).get("type", "private") == "private"


def handle_update(update, db, bot_token, owner_chat_id):
    """Work out what kind of update this is and pass it to the right function."""
    if "callback_query" in update:
        callback = update["callback_query"]
        if is_private_chat(callback["message"]):
            if db:
                storage.mark_active(db, callback["message"]["chat"]["id"], today_in_singapore().isoformat())
            handle_button(callback, db, bot_token)
    elif "message" in update and "text" in update["message"]:
        message = update["message"]
        chat_id = message["chat"]["id"]
        if not is_private_chat(message):
            return  # ignore group chats
        if db:
            storage.mark_active(db, chat_id, today_in_singapore().isoformat())

        # Remember your first name the first time we hear from you, so the
        # brief can say "Hi Akshaya!". /name changes it, and that sticks.
        first_name = message.get("from", {}).get("first_name")
        if db and first_name and not storage.load_name(db, chat_id):
            storage.save_name(db, chat_id, first_name[:MAX_NAME_LENGTH])

        text = message["text"].strip()
        if text.startswith("/"):
            handle_command(text, chat_id, db, bot_token, owner_chat_id)
        else:
            handle_text(text, chat_id, db, bot_token)


# --- Commands -----------------------------------------------------------------

def handle_command(text, chat_id, db, bot_token, owner_chat_id=None):
    # "/today@TLDRDailyBot extra words" -> "today"
    command = text.split()[0][1:].split("@")[0].lower()
    if command in SLOW_COMMANDS:
        send_typing(bot_token, chat_id)

    if command == "admin" and str(chat_id) == str(owner_chat_id):
        send_admin(chat_id, db, bot_token)
    elif command == "start":
        start(chat_id, db, bot_token)
    elif command == "stop":
        stop(chat_id, db, bot_token, owner_chat_id)
    elif command == "today":
        send_today(chat_id, db, bot_token)
    elif command == "ask":
        ask_question(command_argument(text), chat_id, db, bot_token, is_owner=str(chat_id) == str(owner_chat_id))
    elif command == "sg":
        send_latest(chat_id, bot_token, "singapore", SINGAPORE_FEEDS)
    elif command == "world":
        send_latest(chat_id, bot_token, "world", WORLD_FEEDS)
    elif command == "streak":
        send_streak(chat_id, db, bot_token)
    elif command == "journal":
        send_journal(chat_id, db, bot_token)
    elif command == "light":
        send_light(chat_id, db, bot_token)
    elif command == "saved":
        send_saved(chat_id, db, bot_token)
    elif command == "stats":
        today = today_in_singapore()
        text = stats_message(storage.load_takeaways(db, chat_id), storage.load_saved(db, chat_id),
                             storage.load_follows(db, chat_id), today)
        send_message(bot_token, chat_id, text)
    elif command == "name":
        change_name(command_argument(text), chat_id, db, bot_token)
    elif command == "follow":
        follow_topic(command_argument(text), chat_id, db, bot_token)
    elif command == "unfollow":
        unfollow_topic(command_argument(text), chat_id, db, bot_token)
    else:  # /help, or anything we don't recognise
        send_message(bot_token, chat_id, HELP_TEXT)


def ask_question(question, chat_id, db, bot_token, is_owner=False):
    """/ask: answer a question from saved articles (see tldr/news/ask.py)."""
    articles = articles_db.connect()
    if not articles:
        send_message(bot_token, chat_id, "Sorry, /ask isn't switched on yet.")
        return
    if not question:
        send_message(bot_token, chat_id,
                     "❓ Ask me anything about recent news, and I'll answer from the articles I've saved, "
                     "with sources. For example:\n\n<code>/ask why are MRT fares going up?</code>\n"
                     "<code>/ask any scams this week?</code>\n\n"
                     "You can follow up too, like <code>/ask why?</code>")
        return
    if len(question) > ask.MAX_QUESTION_LENGTH:
        send_message(bot_token, chat_id, f"That's a long one! Keep questions under {ask.MAX_QUESTION_LENGTH} characters.")
        return
    if db and not is_owner and storage.count_ask(db, chat_id, today_in_singapore().isoformat()) > ASKS_PER_DAY:
        send_message(bot_token, chat_id, f"You've asked {ASKS_PER_DAY} questions today, which is the daily limit. "
                                         "Ask again tomorrow!")
        return

    try:
        previous = storage.load_last_ask(db, chat_id) if db else None
        text, exchange = ask.answer_question(articles, question, today_in_singapore(), previous)
        if db and exchange:
            storage.save_last_ask(db, chat_id, exchange)
    except GeminiError as error:
        print(f"/ask failed: {error}")  # shows up in Vercel's logs
        text = ("I'm getting too many questions right now. Try again in a minute."
                if error.status == 429 else "Sorry, something went wrong answering that. Try again later.")
    except Exception as error:
        print(f"/ask failed: {type(error).__name__}: {error}")
        text = "Sorry, something went wrong answering that. Try again later."
    send_message(bot_token, chat_id, text)


def start(chat_id, db, bot_token):
    """/start: subscribe to the daily brief (Telegram sends this when someone first opens the bot)."""
    name = storage.load_name(db, chat_id)
    hello = f"👋 Hi {escape(name, quote=False)}!" if name else "👋 Hi!"

    if storage.is_subscribed(db, chat_id):
        text = f"{hello} You're already subscribed. Your next video arrives at {VIDEO_TIME}."
    elif storage.count_subscribers(db) >= MAX_SUBSCRIBERS:
        text = f"{hello} Sorry, TLDR Daily is full right now. Please try again another day."
    else:
        storage.subscribe(db, chat_id)
        storage.log_event(db, "join", today_in_singapore().isoformat())
        text = (f"{hello} You're subscribed to <b>TLDR Daily</b>.\n\n"
                f"Every evening at {VIDEO_TIME} you'll get a one-minute video of the day's top news. "
                "Tap 📰 under it for the full brief, and a story's number for its key paragraphs, "
                "right here in the chat.\n\n"
                "Want today's now? Send /today. Changed your mind? Send /stop.")
    send_message(bot_token, chat_id, text)


def stop(chat_id, db, bot_token, owner_chat_id):
    """/stop: unsubscribe, and delete everything stored about this person."""
    if str(chat_id) == str(owner_chat_id):
        send_message(bot_token, chat_id, "You're the owner, so you always get the brief 🙂")
        return
    if storage.is_subscribed(db, chat_id):
        storage.log_event(db, "leave", today_in_singapore().isoformat())
    storage.unsubscribe(db, chat_id)
    storage.delete_user_data(db, chat_id)
    send_message(bot_token, chat_id,
                 "👋 You've unsubscribed, and I've deleted your name, takeaways, reading list "
                 "and topics. Send /start any time to come back.")


def send_admin(chat_id, db, bot_token):
    """/admin (owner only): subscribers, joins and leaves, and how many people actually use it."""
    today = today_in_singapore()
    week = [(today - timedelta(days=n)).isoformat() for n in range(7)]
    # Only count people who are still subscribed, so the percentage makes sense.
    subscribers = set(storage.load_subscribers(db))
    text = admin_message(
        len(subscribers),
        storage.load_events(db),
        storage.active_users(db, week) & subscribers,
        storage.active_users(db, [today.isoformat()]) & subscribers,
        today,
    )
    send_message(bot_token, chat_id, text)


def command_argument(text):
    """The words after a command: "/follow Federal Reserve" -> "Federal Reserve"."""
    parts = text.split(maxsplit=1)
    return parts[1].strip() if len(parts) > 1 else ""


def change_name(name, chat_id, db, bot_token):
    if not name:
        current = storage.load_name(db, chat_id)
        text = (f"I call you <b>{escape(current, quote=False)}</b>." if current else "I don't know your name yet.")
        text += "\n\nTo change it, send it after the command, like <code>/name Akshaya</code>."
    elif len(name) > MAX_NAME_LENGTH:
        text = f"That's a bit long. Keep it under {MAX_NAME_LENGTH} characters."
    else:
        storage.save_name(db, chat_id, name)
        text = f"👋 Got it, I'll call you <b>{escape(name, quote=False)}</b>."
    send_message(bot_token, chat_id, text)


def follow_list_text(topics):
    if not topics:
        return "📌 You're not following any topics yet."
    return "📌 You're following: " + ", ".join(f"<b>{escape(t, quote=False)}</b>" for t in topics)


def stories_list(stories):
    """Your followed stories, with a button to stop following each one."""
    if not stories:
        return "", None
    lines = ["🧵 <b>Stories you follow</b>"]
    lines += [f"{i}. {escape(story['latest'], quote=False)}" for i, story in enumerate(stories, start=1)]
    buttons = [[{"text": f"Stop following {i}", "callback_data": f"unstory:{i - 1}"}
                for i in range(1, len(stories) + 1)]]
    return "\n".join(lines), buttons


def follow_topic(topic, chat_id, db, bot_token):
    topics = storage.load_follows(db, chat_id)
    if not topic:
        stories_text, buttons = stories_list(storage.load_stories(db, chat_id))
        text = (f"{follow_list_text(topics)}\n\n"
                "To follow a topic, send it after the command, like <code>/follow Fed</code> "
                "or <code>/follow Nvidia</code>. I'll flag stories about it in your daily brief.")
        if stories_text:
            text += "\n\n" + stories_text
        send_message(bot_token, chat_id, text, buttons)
        return
    elif len(topic) > MAX_TOPIC_LENGTH:
        text = f"That's a bit long. Keep topics under {MAX_TOPIC_LENGTH} characters, like a name or a short phrase."
    elif topic.lower() in (t.lower() for t in topics):
        text = f"You're already following <b>{escape(topic, quote=False)}</b>."
    elif len(topics) >= MAX_FOLLOWS:
        text = f"You can follow up to {MAX_FOLLOWS} topics. Use /unfollow to make room."
    else:
        topics.append(topic)
        storage.save_follows(db, chat_id, topics)
        text = (f"📌 Following <b>{escape(topic, quote=False)}</b>. "
                "I'll flag stories about it in your daily brief, even ones that don't make the top 3.")
    send_message(bot_token, chat_id, text)


def unfollow_topic(topic, chat_id, db, bot_token):
    topics = storage.load_follows(db, chat_id)
    remaining = [t for t in topics if t.lower() != topic.lower()]
    if not topic:
        text = f"{follow_list_text(topics)}\n\nTo stop following one, send e.g. <code>/unfollow Fed</code>."
    elif len(remaining) == len(topics):
        text = f"You weren't following <b>{escape(topic, quote=False)}</b>.\n{follow_list_text(topics)}"
    else:
        storage.save_follows(db, chat_id, remaining)
        text = f"Stopped following <b>{escape(topic, quote=False)}</b>."
    send_message(bot_token, chat_id, text)


def send_today(chat_id, db, bot_token):
    """Re-send today's brief. If it hasn't been sent yet, build a fresh one instead."""
    today = today_in_singapore()
    stored = storage.load_brief(db, today.isoformat()) if db else None
    if stored:
        # Picking, saving and "Tell me more" only work on the stored brief.
        text, buttons = format_brief(today, stored, tell_me_more=True, name=storage.load_name(db, chat_id))
        buttons.append(ACTION_ROW)
    else:
        text, buttons = format_brief(today, fetch_brief_headlines())
    send_message(bot_token, chat_id, text, buttons)


def send_latest(chat_id, bot_token, section, feeds):
    """The newest headlines from one section, fetched right now."""
    heading, flag = SECTIONS[section]
    headlines, _ = get_headlines(feeds, LATEST_HEADLINES)
    text = format_section(f"{heading} · latest", headlines, show_outlets=True)
    send_message(bot_token, chat_id, text, [link_buttons(flag, headlines)])


def send_light(chat_id, db, bot_token):
    """Lighter reads, with buttons to open or save each one."""
    headlines = fetch_light_headlines(LATEST_HEADLINES)
    if not headlines:
        send_message(bot_token, chat_id, "🌤️ Couldn't load lighter reads right now. Try again later.")
        return

    storage.save_light(db, chat_id, headlines)  # so the 🔖 buttons know which story is which
    for headline in headlines:
        headline["covered_by"] = [headline["source"]]  # show just the outlet, no 🔥
    text = format_section("🌤️ Lighter reads", headlines, show_outlets=True)
    buttons = [
        link_buttons("🌤️", headlines),
        [{"text": f"🔖 {i}", "callback_data": f"save:light:{i - 1}"} for i in range(1, len(headlines) + 1)],
    ]
    send_message(bot_token, chat_id, text, buttons)


def send_saved(chat_id, db, bot_token):
    text, buttons = reading_list.reading_list_message(storage.load_saved(db, chat_id))
    send_message(bot_token, chat_id, text, buttons)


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
        "tags": headline.get("tags", []),
        "text": text,
    })
    storage.clear_waiting(db, chat_id)

    days = streak(storage.load_takeaways(db, chat_id), today)
    # For a recall question, show the article's opening (not just the one-line summary).
    paragraphs = []
    if question["kind"] == "recall":
        paragraphs = fetch_paragraphs(headline["link"], skip_text=headline.get("blurb", ""))[:2]
    send_message(bot_token, chat_id, reply_to_takeaway(question, days, paragraphs))


# --- Buttons ------------------------------------------------------------------

def handle_button(callback, db, bot_token):
    """
    A button with "callback data" was tapped. The data tells us which one:
        "skip"            - skip the current question
        "pick"            - show the stories to choose from
        "pick:world:2"    - you chose the 3rd world story (counting from 0)
        "save"            - show the stories you can save for later
        "save:light:0"    - save the 1st /light story to your reading list
        "more:2026-12-08:world:1" - "Tell me more" about the 2nd world story that day
        "done:7"          - tick story number 7 off your reading list
        "story:2026-12-08:world:1" - follow (or stop following) that story
        "unstory:0"       - stop following the 1st story in your /follow list
        "episode:audio:2026-12-13" - send me that Sunday's podcast (or "video")
        "brief:2026-12-22" - send the brief that was kept back for that day's video
    """
    chat_id = callback["message"]["chat"]["id"]
    data = callback.get("data", "")

    if data == "skip":
        storage.clear_waiting(db, chat_id)
        answer_button(bot_token, callback["id"], "No worries, skipped 👍")
    elif data == "pick":
        answer_button(bot_token, callback["id"])
        show_story_options(chat_id, db, bot_token, "pick", "📖 Which story will you read properly today?")
    elif data.startswith("pick:"):
        _, section, index = data.split(":")
        answer_button(bot_token, callback["id"])
        save_pick(chat_id, db, bot_token, section, int(index))
    elif data == "save":
        answer_button(bot_token, callback["id"])
        show_story_options(chat_id, db, bot_token, "save", "🔖 Which story do you want to save for later?")
    elif data.startswith("save:"):
        _, section, index = data.split(":")
        answer_button(bot_token, callback["id"], save_for_later(chat_id, db, section, int(index)))
    elif data.startswith("more:"):
        _, day, section, index = data.split(":")
        answer_button(bot_token, callback["id"])
        send_typing(bot_token, chat_id)  # reading the article takes a second or two
        send_more(chat_id, db, bot_token, day, section, int(index))
    elif data.startswith("story:"):
        _, day, section, index = data.split(":")
        answer_button(bot_token, callback["id"], toggle_story(chat_id, db, day, section, int(index)))
    elif data.startswith("unstory:"):
        stories = storage.load_stories(db, chat_id)
        index = int(data.split(":")[1])
        if index < len(stories):
            storage.save_stories(db, chat_id, stories[:index] + stories[index + 1:])
            answer_button(bot_token, callback["id"], "Stopped following that story")
        else:
            answer_button(bot_token, callback["id"], "That list is out of date. Send /follow to see it again.")
    elif data.startswith("episode:"):
        _, kind, day = data.split(":")
        answer_button(bot_token, callback["id"],
                      episodes.tapped(db, bot_token, chat_id, kind, day, today_in_singapore()))
    elif data.startswith("brief:"):
        day = data.split(":")[1]
        if episodes.send_held_brief(db, bot_token, chat_id, day):
            answer_button(bot_token, callback["id"])
        elif day == today_in_singapore().isoformat():  # you got it this morning after all
            answer_button(bot_token, callback["id"])
            send_today(chat_id, db, bot_token)
        else:
            answer_button(bot_token, callback["id"], "That brief is too old now (I keep them for 8 days).")
    elif data.startswith("done:"):
        saved = storage.load_saved(db, chat_id)
        storage.save_saved(db, chat_id, reading_list.remove_story(saved, int(data.split(":")[1])))
        answer_button(bot_token, callback["id"], "✅ Ticked off your reading list")
    else:
        answer_button(bot_token, callback["id"])


def show_story_options(chat_id, db, bot_token, action, question):
    """Show one button per story in today's brief, e.g. for picking or saving."""
    headlines = storage.load_brief(db, today_in_singapore().isoformat())
    if not headlines:
        send_message(bot_token, chat_id, f"There's no brief for today yet. Try again after {BRIEF_TIME}.")
        return

    buttons = [
        [{"text": f"{flag} {i + 1}", "callback_data": f"{action}:{key}:{i}"}
         for i in range(len(headlines[key]))]
        for key, (_, flag) in SECTIONS.items()
    ]
    buttons = [row for row in buttons if row]  # drop empty rows
    send_message(bot_token, chat_id, question, buttons)


def send_more(chat_id, db, bot_token, day, section, index):
    """"Tell me more": the opening paragraphs of one story from a brief."""
    brief_headlines = storage.load_brief(db, day) or {}
    headlines = brief_headlines.get(section, [])
    if index >= len(headlines):
        send_message(bot_token, chat_id, "That brief is too old now (I keep them for 8 days). Try /today.")
        return

    headline = headlines[index]
    paragraphs = fetch_paragraphs(headline["link"], skip_text=headline["blurb"])
    following = threads.is_following(storage.load_stories(db, chat_id), headline["title"])
    follow_button = {"text": "🧵 Stop following this story" if following else "🧵 Follow this story",
                     "callback_data": f"story:{day}:{section}:{index}"}
    # The save button only works for today's brief, since saving looks it up by today's date.
    text, buttons = tell_me_more_message(headline, paragraphs, f"save:{section}:{index}", follow_button)
    if day != today_in_singapore().isoformat():
        buttons[0] = buttons[0][:1]  # drop the save button for older briefs
    send_message(bot_token, chat_id, text, buttons)


def toggle_story(chat_id, db, day, section, index):
    """Follow a story from a brief, or stop following it. Returns the message to pop up."""
    headlines = (storage.load_brief(db, day) or {}).get(section, [])
    if index >= len(headlines):
        return "That brief is too old now. Try from today's brief."

    headline = headlines[index]
    stories = storage.load_stories(db, chat_id)
    if threads.is_following(stories, headline["title"]):
        storage.save_stories(db, chat_id, threads.stop_following(stories, headline["title"]))
        return "Stopped following this story"
    if len(stories) >= threads.MAX_STORIES:
        return (f"You already follow {threads.MAX_STORIES} stories. "
                "Send /follow to see them and stop following one.")
    storage.save_stories(db, chat_id, threads.start_following(stories, headline, today_in_singapore()))
    return (f"🧵 Following. I'll flag new developments in your brief. Stories that go quiet for "
            f"{threads.QUIET_DAYS_BEFORE_DROPPING} days drop off on their own.")


def save_for_later(chat_id, db, section, index):
    """Add a story from today's brief (or the last /light) to your reading list.
    Returns the short message to pop up."""
    if section == "light":
        headlines = storage.load_light(db, chat_id) or []
    else:
        brief_headlines = storage.load_brief(db, today_in_singapore().isoformat()) or {}
        headlines = brief_headlines.get(section, [])
    if index >= len(headlines):
        return "That list has expired. Try again from today's brief or /light."

    saved, popup = reading_list.add_story(storage.load_saved(db, chat_id), headlines[index], today_in_singapore())
    storage.save_saved(db, chat_id, saved)
    return popup


def save_pick(chat_id, db, bot_token, section, index):
    today = today_in_singapore().isoformat()
    headlines = storage.load_brief(db, today)
    if not headlines or section not in SECTIONS or index >= len(headlines[section]):
        send_message(bot_token, chat_id, "That brief has expired. Pick from today's brief instead.")
        return

    headline = headlines[section][index]
    storage.save_pick(db, chat_id, today, headline)

    title = escape(headline["title"], quote=False)
    # Picked after tonight's check-in (as happens with the evening video): then it's tomorrow's.
    when = CHECKIN_TIME if datetime.now(SINGAPORE_TIME).hour < CHECKIN_HOUR else f"{CHECKIN_TIME} tomorrow"
    text = (f"📖 Good pick: <b>{title}</b>\n\n"
            f"Take your time with it. I'll check in at {when} to hear what you took away.")
    send_message(bot_token, chat_id, text, [[{"text": "Open the article", "url": headline["link"]}]])
