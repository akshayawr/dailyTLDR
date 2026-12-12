"""
The Sunday podcast and video: makes this week's episode and sends it on Telegram.

On Sundays, GitHub Actions runs this after the brief. You can also run it yourself:
  - On GitHub: Actions > Sunday Podcast > Run workflow. Sends it only to you.
  - Preview (saves podcast.mp3 and podcast.mp4 here, sends nothing):
        DRY_RUN=1 python -m jobs.podcast
    For the video, first run this once:  python -m playwright install chromium

The audio is sent first, then the video, which takes a few minutes to draw. If the
video fails, you still get the audio.

How they're made is in tldr/news/podcast.py and tldr/video/.
"""

import os
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from jobs.daily import run_link
from tldr.news.article import fetch_paragraphs
from tldr.news.podcast import make_episode
from tldr.services import storage
from tldr.services.history import load_history
from tldr.services.telegram_api import send_audio, send_message, send_video
from tldr.video.make import make_video
from tldr.video.render import HEIGHT, WIDTH

# False: only you (the owner) get them. Change it to True to send them to every subscriber on Sundays.
SEND_TO_EVERYONE = False

SINGAPORE_TIME = timezone(timedelta(hours=8))  # UTC+8
HISTORY_FILE = "data/sent_history.json"
PAUSE_BETWEEN_SUBSCRIBERS = 0.1  # seconds


def send_to_all(people, file, send_one):
    """
    Call send_one(chat_id, file) for each person. Telegram keeps the file, so after
    the first person (you) we just say which file it was instead of uploading it again.
    """
    file_id = send_one(people[0], file)
    for chat_id in people[1:]:
        try:
            send_one(chat_id, file_id)
        except Exception as error:  # one person's problem shouldn't stop the rest
            print(f"Couldn't send to {chat_id}: {error}")
        time.sleep(PAUSE_BETWEEN_SUBSCRIBERS)


def send_podcast(bot_token, people, episode, today):
    title = f"Sunday recap, {today.day} {today:%b %Y}"
    send_to_all(people, episode["mp3"],
                lambda chat_id, audio: send_audio(bot_token, chat_id, audio, episode["caption"], title))
    print(f"Podcast sent to {len(people)} people ({episode['seconds']:.0f} seconds).")


def send_podcast_video(bot_token, people, episode, today):
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "video.mp4"
        seconds = make_video(episode, today, file)
        video = file.read_bytes()
    caption = "🎬 <b>Your week, the video</b>\n<i>Sources are under the audio above.</i>"
    send_to_all(people, video,
                lambda chat_id, file: send_video(bot_token, chat_id, file, caption, seconds, WIDTH, HEIGHT))
    print(f"Video sent to {len(people)} people ({len(video) / 1e6:.0f} MB).")


def who_gets_it(owner):
    """You, plus all the subscribers if that's switched on and this is the real Sunday run."""
    db = storage.connect()
    if not (SEND_TO_EVERYONE and os.environ.get("SUNDAY_RUN") and db):
        return [owner]
    return [owner] + [chat_id for chat_id in storage.load_subscribers(db) if chat_id != owner]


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
    today = datetime.now(SINGAPORE_TIME).date()
    history = load_history(HISTORY_FILE)
    if os.environ.get("DRY_RUN"):
        preview(history, today)
        return

    bot_token, owner = os.environ["TELEGRAM_BOT_TOKEN"], os.environ["TELEGRAM_CHAT_ID"]
    making = "podcast"
    try:
        episode = make_episode(history, today, fetch_paragraphs)
        if not episode:
            print("No stories this week - no podcast.")
            return
        people = who_gets_it(owner)
        send_podcast(bot_token, people, episode, today)
        making = "video"
        send_podcast_video(bot_token, people, episode, today)
    except Exception as error:
        # Only the error's type: its full text could contain the bot token.
        send_message(bot_token, owner, f"⚠️ <b>No {making} this week</b> ({type(error).__name__}).{run_link()}")
        raise  # so the run shows up red on GitHub


if __name__ == "__main__":
    main()
