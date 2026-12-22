"""
The Sunday podcast and video: sent only to people who ask for them.

The Sunday brief has two buttons, 🎧 Listen and 🎬 Watch. The episode takes a few
minutes to make after the brief goes out (see jobs/podcast.py), so a tap can come
before it's ready. Then we note who wants it, and the job sends it when it's done.

Also who gets the daily video (jobs/daily_video.py) in place of the 10 AM brief.
"""

from tldr.services import storage
from tldr.services.telegram_api import send_audio, send_message, send_video

# True: every subscriber gets the buttons. Change it to False to offer them only to you (the owner).
OFFER_TO_EVERYONE = True

# The daily video comes at about 9 PM, in place of the 10 AM brief.
# True: every subscriber gets it. False: only you (the owner) do, and everyone else the
# 10 AM brief. If you change it, change the bot's wording too (HELP_TEXT and start() in
# tldr/bot/commands.py, and the times in tldr/website.py).
DAILY_VIDEO_TO_EVERYONE = True
SUNDAY = 6  # Python numbers the weekdays from Monday = 0 to Sunday = 6

NAMES = {"audio": "podcast", "video": "video"}

OFFER_TEXT = "<b>🎧 Prefer to listen or watch?</b>\nThis week is also a 2-minute podcast and video. Tap below if you'd like one."


def is_offered_to(chat_id, owner):
    return OFFER_TO_EVERYONE or str(chat_id) == str(owner)


def gets_daily_video(chat_id, owner, today):
    """
    Whether this person's brief waits for the evening video. Never on Sundays:
    then everyone gets the brief at 10 AM, with the week's episode.
    """
    return today.weekday() != SUNDAY and (DAILY_VIDEO_TO_EVERYONE or str(chat_id) == str(owner))


def read_brief_buttons(day):
    return [[{"text": "📰 Read today's brief", "callback_data": f"brief:{day}"}]]


def send_held_brief(db, bot_token, chat_id, day, note=""):
    """Send the brief that was kept back for the video, with `note` above it. False if there isn't one."""
    held = storage.load_held_brief(db, chat_id, day)
    if not held:
        return False
    send_message(bot_token, chat_id, note + held["text"], held["buttons"])
    return True


def button_row(day):
    return [{"text": "🎧 Listen", "callback_data": f"episode:audio:{day}"},
            {"text": "🎬 Watch", "callback_data": f"episode:video:{day}"}]


def send_episode(bot_token, chat_id, kind, item, silent=False):
    """
    Send the podcast ("audio") or the video. `item` is what to send: its "file" (the
    bytes, or Telegram's file_id once it's been uploaded), "caption" and other details.
    """
    if kind == "audio":
        return send_audio(bot_token, chat_id, item["file"], item["caption"], item["title"], silent)
    return send_video(bot_token, chat_id, item["file"], item["caption"],
                      item["seconds"], item["width"], item["height"], silent)


def tapped(db, bot_token, chat_id, kind, day, today):
    """Someone tapped Listen or Watch. Sends it if it's ready. Returns the message to pop up."""
    name = NAMES[kind]
    # Note that they want it before checking if it's ready. If the job finishes at this
    # very moment, either it or we will see the note, so the tap can't get lost.
    storage.want_episode(db, chat_id, day, kind)
    item = storage.load_episode(db, day, kind)
    if item is None and day == today.isoformat():
        return f"The {name} is still being made. I'll send it here as soon as it's ready."

    claimed = storage.claim_episode(db, chat_id, day, kind)
    if item is None:
        return "That episode is too old now (I keep them for 8 days)."
    if item.get("failed"):
        return f"Sorry, there's no {name} this week."
    if claimed:  # if not, the job is already sending it
        send_episode(bot_token, chat_id, kind, item)
    return None
