"""
The Sunday podcast and video: makes this week's episode, for people who ask for it.

On Sundays, GitHub Actions runs this after the brief. You can also run it yourself:
  - On GitHub: Actions > Sunday Podcast > Run workflow. Sends it only to you. Tick
    the box to put it on the website too.
  - Preview (saves podcast.mp3 and podcast.mp4 here, sends nothing):
        DRY_RUN=1 python -m jobs.podcast
    For the video, first run this once:  python -m playwright install chromium

The Sunday brief has 🎧 Listen and 🎬 Watch buttons (see tldr/bot/episodes.py), and
only people who tap them get anything. The audio is ready first, then the video,
which takes a few minutes to draw. If the video fails, there's still the audio.

Once both are done they go on the website, replacing last week's.

How they're made is in tldr/news/podcast.py and tldr/video/.
"""

import os
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from jobs.daily import run_link
from tldr.bot.episodes import NAMES, send_episode
from tldr.news.article import fetch_paragraphs
from tldr.news.podcast import make_episode, with_credits
from tldr.services import articles_db, files, storage
from tldr.services.history import load_history
from tldr.services.telegram_api import delete_message, send_message
from tldr.video.make import make_video
from tldr.video.render import HEIGHT, WIDTH, web_version

SINGAPORE_TIME = timezone(timedelta(hours=8))  # UTC+8
HISTORY_FILE = "data/sent_history.json"
PAUSE_BETWEEN_SUBSCRIBERS = 0.1  # seconds


def upload(bot_token, owner, kind, item):
    """
    Give Telegram the file, and return its file_id, which sends it to anyone instantly.
    Telegram only takes files as messages, so we send it to you without a sound, then delete it.
    """
    message = send_episode(bot_token, owner, kind, item, silent=True)
    try:
        delete_message(bot_token, owner, message["message_id"])
    except Exception as error:  # then you just have an extra copy
        print(f"Couldn't delete the uploaded {kind}: {type(error).__name__}")
    return message[kind]["file_id"]


def tell_waiting(db, day, kind, send_one):
    """Call send_one(chat_id) for everyone who tapped the button before it was ready."""
    for chat_id in storage.who_wants_episode(db, day, kind):
        if not storage.claim_episode(db, chat_id, day, kind):
            continue  # they tapped again, and the bot has just sent it
        try:
            send_one(chat_id)
        except Exception as error:  # one person's problem shouldn't stop the rest
            print(f"Couldn't send to {chat_id}: {error}")
        time.sleep(PAUSE_BETWEEN_SUBSCRIBERS)


def publish(db, bot_token, owner, day, kind, item):
    """Make it ready for the buttons, and send it to everyone already waiting. Without `db`, just send it to you."""
    item = {**item, "file": upload(bot_token, owner, kind, item)}
    if not db:
        send_episode(bot_token, owner, kind, item)
        return
    storage.save_episode(db, day, kind, item)
    tell_waiting(db, day, kind, lambda chat_id: send_episode(bot_token, chat_id, kind, item))


def give_up(db, bot_token, owner, day, kinds):
    """There's no episode: tell the people waiting, and anyone who taps the button later."""
    for kind in kinds:
        storage.save_episode(db, day, kind, {"failed": True})
        tell_waiting(db, day, kind, lambda chat_id: chat_id == str(owner) or send_message(
            bot_token, chat_id, f"Sorry, there's no {NAMES[kind]} this week."))  # you get an alert instead


def video_item(episode, today):
    """The video, ready to send, and the photos in it."""
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "video.mp4"
        seconds, photos = make_video(episode, today, file)
        return {"file": file.read_bytes(), "caption": with_credits(episode["caption"].replace("🎧", "🎬", 1), photos),
                "seconds": seconds, "width": WIDTH, "height": HEIGHT}, photos


def put_on_website(db, episode, video, photos, now):
    """Upload the episode, and make it the one the website shows (see episode_section() in tldr/website.py)."""
    supabase = articles_db.connect()
    if not (db and supabase):
        print("No database or Supabase keys - not putting the episode on the website.")
        return
    version = f"{now:%Y-%m-%d-%H%M}"  # new names every time, so nobody's browser shows an old copy
    small, cover = web_version(video)
    files.make_bucket(supabase)
    before = storage.load_website_episode(db)
    storage.save_website_episode(db, {
        "version": version, "day": now.date().isoformat(), "seconds": episode["seconds"],
        "audio": files.save_file(supabase, f"{version}.mp3", episode["mp3"], "audio/mpeg"),
        "video": files.save_file(supabase, f"{version}.mp4", small, "video/mp4"),
        "cover": files.save_file(supabase, f"{version}.jpg", cover, "image/jpeg"),
        "stories": [{key: story[key] for key in ("title", "link", "covered_by")} for story in episode["stories"]],
        "photos": [{"credit": photo["credit"], "page": photo["page"]} for photo in photos],
    })
    # Keep the one before too, because someone might be watching it right now.
    files.delete_files_except(supabase, [version] + ([before["version"]] if before else []))
    print("The episode is on the website.")


def preview(history, today):
    episode = make_episode(history, today, fetch_paragraphs)
    if not episode:
        print("No stories this week - no podcast.")
        return
    Path("podcast.mp3").write_bytes(episode["mp3"])
    print(f"{episode['script']}\n\n{episode['caption']}\n\nSaved podcast.mp3 ({episode['seconds']:.0f} seconds). "
          "Now drawing the video, which takes a few minutes...")
    make_video(episode, today, "podcast.mp4")
    print("Saved podcast.mp4")


def main():
    now = datetime.now(SINGAPORE_TIME)
    today = now.date()
    history = load_history(HISTORY_FILE)
    if os.environ.get("DRY_RUN"):
        preview(history, today)
        return

    bot_token, owner = os.environ["TELEGRAM_BOT_TOKEN"], os.environ["TELEGRAM_CHAT_ID"]
    # Run by hand, it's a test: it doesn't touch the buttons, and is only sent to you.
    db = storage.connect() if os.environ.get("SUNDAY_RUN") else None
    day = today.isoformat()
    to_make = ["audio", "video"]
    try:
        episode = make_episode(history, today, fetch_paragraphs)
        if episode:
            publish(db, bot_token, owner, day, "audio", {
                "file": episode["mp3"], "caption": episode["caption"],
                "title": f"Sunday recap, {today.day} {today:%b %Y}"})
            to_make.remove("audio")
            video, photos = video_item(episode, today)
            publish(db, bot_token, owner, day, "video", video)
            to_make.remove("video")
            print("The podcast and video are ready.")
        else:
            print("No stories this week - no podcast.")
            if db:
                give_up(db, bot_token, owner, day, to_make)
            return
    except Exception as error:
        # Only the error's type: its full text could contain the bot token.
        send_message(bot_token, owner, f"⚠️ <b>No {NAMES[to_make[0]]} this week</b> ({type(error).__name__}).{run_link()}")
        if db:
            give_up(db, bot_token, owner, day, to_make)
        raise  # so the run shows up red on GitHub

    if db or os.environ.get("WEBSITE"):
        try:
            put_on_website(storage.connect(), episode, video["file"], photos, now)
        except Exception as error:
            send_message(bot_token, owner, f"⚠️ <b>The episode isn't on the website</b> ({type(error).__name__}). "
                                           f"It still shows the one before.{run_link()}")
            raise


if __name__ == "__main__":
    main()
