"""
The daily video: today's top stories in about a minute, sent at about 9 PM in place
of the 10 AM brief, to the people who get it (see gets_daily_video() in tldr/bot/episodes.py).

The evening job starts it after the 9 PM check-ins, Monday to Saturday (on Sundays
there's the weekly episode instead). It's made like the Sunday episode (see
tldr/news/podcast.py and tldr/video/), from the top 2 Singapore and top 2 world
stories in today's brief. Under the video are a recall question about one of them,
and a 📰 button that sends the brief itself.

If the video can't be made, they get the brief instead, so they never miss a day.

Run it yourself:
  - On GitHub: Actions > Daily Video > Run workflow. It's a test: only you get it.
  - Preview (saves daily.mp4 here, sends nothing):  DRY_RUN=1 python -m jobs.daily_video
"""

import os
import tempfile
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path

from jobs.daily import run_link, send_to_everyone
from tldr.bot import episodes
from tldr.bot.reflection import choose_recall_story
from tldr.news.article import fetch_paragraphs
from tldr.news.feeds import HEADLINES_PER_SECTION
from tldr.news.podcast import make_episode, with_credits
from tldr.services import storage
from tldr.services.history import load_history
from tldr.services.telegram_api import send_message, send_video
from tldr.video.make import make_video
from tldr.video.render import HEIGHT, WIDTH

SINGAPORE_TIME = timezone(timedelta(hours=8))  # UTC+8
HISTORY_FILE = "data/sent_history.json"
STORIES_PER_SECTION = 2
FALLBACK_NOTE = "🎬 <i>No video today, sorry. Here's your brief instead.</i>\n\n"


def todays_stories(db, history, today):
    """The top 2 Singapore and top 2 world stories in today's brief, or [] if there was no brief today."""
    day = today.isoformat()
    brief = storage.load_brief(db, day) if db else None
    if brief:
        picked = brief["singapore"][:STORIES_PER_SECTION] + brief["world"][:STORIES_PER_SECTION]
    else:  # a preview without the database: the history has the Singapore stories first, then the world's
        sent = [story for story in history.get(day, []) if isinstance(story, dict)]
        picked = sent[:STORIES_PER_SECTION] + sent[HEADLINES_PER_SECTION:HEADLINES_PER_SECTION + STORIES_PER_SECTION]
    return [{**story, "sent_on": today} for story in picked]


def recall_story(stories):
    """The story the recall question is about (the most widely covered), saved the way the bot expects it."""
    story = choose_recall_story(stories)
    return story and {key: story[key] for key in ("title", "blurb", "link", "covered_by")}


def waiting_for_check_in(db, chat_id):
    """Whether tonight's deep-read check-in is waiting for their answer. Then the video doesn't ask a question too."""
    question = storage.get_waiting(db, chat_id)
    return bool(question and question["kind"] == "deep_read")


def video_caption(seconds, today, recall, photos):
    lines = [f"🎬 <b>Today in {max(1, round(seconds / 60))} min</b> · {today:%a} {today.day} {today:%b}"]
    if recall:
        lines += ["", f"🧠 <b>Quick recall:</b> what do you remember about "
                      f"<b>{escape(recall['title'], quote=False)}</b>? Reply with a line in your own words."]
    lines += ["", "<i>Written and read by AI from today's articles. Tap 📰 for the brief, with links to every story.</i>"]
    return with_credits("\n".join(lines), photos)


def reason_to_skip(db, today):
    """Why the evening's run shouldn't make a video, or None if it should."""
    if today.weekday() == episodes.SUNDAY:
        return "It's Sunday, the day of the weekly episode"
    status = storage.load_daily_video(db, today.isoformat())
    if status:
        return f"Today's video was already {status}"
    return None


def make_daily_video(history, today, stories):
    """Returns (the .mp4 as bytes, its length in seconds, its photos). Takes a few minutes."""
    episode = make_episode(history, today, fetch_paragraphs, show="daily", stories=stories)
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "video.mp4"
        seconds, photos = make_video(episode, today, file)
        return file.read_bytes(), seconds, photos


def preview(db, history, today):
    stories = todays_stories(db, history, today)
    if not stories:
        print("No brief today - no video.")
        return
    episode = make_episode(history, today, fetch_paragraphs, show="daily", stories=stories)
    print(f"{episode['script']}\n\n({episode['seconds']:.0f} seconds.) Now drawing the video, which takes a few minutes...")
    seconds, photos = make_video(episode, today, "daily.mp4")
    print(f"Saved daily.mp4\n\n{video_caption(seconds, today, recall_story(stories), photos)}")


def main():
    today = datetime.now(SINGAPORE_TIME).date()
    day = today.isoformat()
    history = load_history(HISTORY_FILE)
    db = storage.connect()
    if os.environ.get("DRY_RUN"):
        preview(db, history, today)
        return

    bot_token, owner = os.environ["TELEGRAM_BOT_TOKEN"], os.environ["TELEGRAM_CHAT_ID"]
    # Started by the evening job, it's the real thing. Run by hand, it's a test, only for you.
    daily_run = bool(os.environ.get("DAILY_RUN"))
    if daily_run:
        if not db:
            print("No database configured - nothing to do.")
            return
        skip = reason_to_skip(db, today)
        if skip:
            print(f"{skip} - skipping.")
            return
        viewers = [chat_id for chat_id in storage.load_subscribers(db)
                   if episodes.gets_daily_video(chat_id, owner, today)]
        if not viewers:
            print("Nobody gets the daily video.")
            return
        storage.set_daily_video(db, day, "started")
    else:
        viewers = [owner]

    stories = todays_stories(db, history, today)
    try:
        if not stories:
            send_message(bot_token, owner, "⚠️ <b>No daily video today</b>: there was no brief to make it from.")
            if daily_run:
                storage.set_daily_video(db, day, "failed")
            return
        video, seconds, photos = make_daily_video(history, today, stories)
    except Exception as error:
        # Only the error's type: its full text could contain the bot token.
        send_message(bot_token, owner, f"⚠️ <b>No daily video today</b> ({type(error).__name__}).{run_link()}")
        if daily_run:
            storage.set_daily_video(db, day, "failed")
            send_to_everyone(db, bot_token, owner, viewers,
                             lambda chat_id: episodes.send_held_brief(db, bot_token, chat_id, day, FALLBACK_NOTE))
        raise  # so the run shows up red on GitHub

    recall = recall_story(stories)
    uploaded = {}  # once Telegram has the video, everyone after the first gets its file_id

    def send_one(chat_id):
        # One question at a time, or their answer could be saved against the wrong one.
        asking = recall if recall and db and not waiting_for_check_in(db, chat_id) else None
        message = send_video(bot_token, chat_id, uploaded.get("id", video), video_caption(seconds, today, asking, photos),
                             seconds, WIDTH, HEIGHT, buttons=episodes.read_brief_buttons(day))
        uploaded.setdefault("id", message["video"]["file_id"])
        if asking:
            # Remember what we asked, so the webhook knows what their reply is about.
            storage.set_waiting(db, chat_id, {"kind": "recall", "headline": recall})

    sent = send_to_everyone(db, bot_token, owner, viewers, send_one)
    if daily_run:
        storage.set_daily_video(db, day, "sent")
    print(f"The daily video went to {sent} of {len(viewers)}.")


if __name__ == "__main__":
    main()
