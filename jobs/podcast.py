"""
The Sunday podcast: makes this week's episode and sends it on Telegram.

On Sundays, jobs/daily.py runs this after the brief. You can also run it yourself:
  - On GitHub: Actions > Sunday Podcast > Run workflow. Sends it only to you.
  - Preview (saves podcast.mp3 here, sends nothing):  DRY_RUN=1 python -m jobs.podcast

How the episode is made is in tldr/news/podcast.py.
"""

import os
import time
from datetime import datetime, timedelta, timezone

from tldr.news.article import fetch_paragraphs
from tldr.news.podcast import make_episode
from tldr.services.history import load_history
from tldr.services.telegram_api import send_audio

# False: only you (the owner) get the podcast. Change it to True to send it to every subscriber.
SEND_TO_EVERYONE = False

SINGAPORE_TIME = timezone(timedelta(hours=8))  # UTC+8
HISTORY_FILE = "data/sent_history.json"
PREVIEW_FILE = "podcast.mp3"
PAUSE_BETWEEN_SUBSCRIBERS = 0.1  # seconds


def send_podcast(bot_token, owner, subscribers, history, today):
    """Make the episode once, then send it to you, and to everyone else if that's switched on."""
    episode = make_episode(history, today, fetch_paragraphs)
    if not episode:
        print("No stories this week - no podcast.")
        return

    title = f"Sunday recap, {today.day} {today:%b %Y}"
    # Yours goes first. Telegram keeps the file, so for the others we just say which one it was.
    file_id = send_audio(bot_token, owner, episode["mp3"], episode["caption"], title)
    print(f"Podcast sent to the owner ({episode['seconds']:.0f} seconds).")

    if not SEND_TO_EVERYONE:
        return
    for chat_id in subscribers:
        if chat_id == owner:
            continue
        try:
            send_audio(bot_token, chat_id, file_id, episode["caption"], title)
        except Exception as error:  # one person's problem shouldn't stop the rest
            print(f"Couldn't send the podcast to {chat_id}: {error}")
        time.sleep(PAUSE_BETWEEN_SUBSCRIBERS)


def main():
    today = datetime.now(SINGAPORE_TIME).date()
    history = load_history(HISTORY_FILE)

    if os.environ.get("DRY_RUN"):
        episode = make_episode(history, today, fetch_paragraphs)
        if not episode:
            print("No stories this week - no podcast.")
            return
        with open(PREVIEW_FILE, "wb") as file:
            file.write(episode["mp3"])
        print(f"{episode['script']}\n\n{episode['caption']}\n\nSaved {PREVIEW_FILE} ({episode['seconds']:.0f} seconds)")
        return

    send_podcast(os.environ["TELEGRAM_BOT_TOKEN"], os.environ["TELEGRAM_CHAT_ID"], [], history, today)


if __name__ == "__main__":
    main()
