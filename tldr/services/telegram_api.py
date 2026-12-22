"""
Talks to Telegram.

Telegram bots are controlled through a simple web API: we send an HTTPS
request to api.telegram.org with our bot token and the name of a "method"
(like sendMessage), and Telegram does it. Docs: https://core.telegram.org/bots/api
"""

import html
import json
import re
import time

import requests

TELEGRAM_MESSAGE_LIMIT = 4096  # Telegram rejects messages longer than this

# If the connection drops (a brief network hiccup), try again after these
# pauses: 1 second, then 3 seconds. So up to 3 tries in total.
RETRY_PAUSES = [1, 3]


class TelegramError(RuntimeError):
    """Telegram said no. `status` is the error code, e.g. 403 if someone blocked the bot."""

    def __init__(self, status, text):
        super().__init__(f"Telegram error {status}: {text}")
        self.status = status


def call(bot_token, method, data, files=None):
    """Call any Telegram Bot API method and return Telegram's answer. `files` are uploaded with it."""
    url = f"https://api.telegram.org/bot{bot_token}/{method}"

    # Only dropped connections are retried. If Telegram answers with an error
    # (e.g. a wrong token, or someone blocked the bot), trying again won't help.
    for pause in RETRY_PAUSES + [None]:
        try:
            if files:
                response = requests.post(url, data=data, files=files, timeout=120)
            else:
                response = requests.post(url, json=data, timeout=30)
            break
        except requests.ConnectionError:
            if pause is None:
                raise  # out of tries
            print(f"Connection to Telegram dropped ({method}) - trying again in {pause}s.")
            time.sleep(pause)

    # If Telegram says something went wrong (bad token, wrong chat ID...),
    # stop with a clear error message so we notice it.
    if not response.ok:
        raise TelegramError(response.status_code, response.text)
    return response.json()["result"]


def send_message(bot_token, chat_id, text, buttons=None):
    """
    Send `text` (formatted with simple HTML like <b>bold</b>) to a Telegram chat.

    `buttons` is optional: a list of rows, where each row is a list of buttons.
    They appear as tappable buttons under the message. A button either opens
    a link, or sends a hidden message ("callback data") back to the bot:

        [[{"text": "🇸🇬 1", "url": "https://..."}],
         [{"text": "Skip", "callback_data": "skip"}]]
    """
    # Telegram only counts the text you actually see, not the HTML tags or
    # link addresses, so we remove those before measuring.
    visible_length = len(html.unescape(re.sub(r"<[^>]+>", "", text)))
    if visible_length > TELEGRAM_MESSAGE_LIMIT:
        raise ValueError(f"Message is {visible_length} characters; Telegram's limit is {TELEGRAM_MESSAGE_LIMIT}.")

    message = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "HTML",              # lets us use <b>, <i> and <a href> tags
        "disable_web_page_preview": True,  # stops Telegram adding a big link preview
    }
    if buttons:
        # Telegram calls buttons under a message an "inline keyboard".
        message["reply_markup"] = {"inline_keyboard": buttons}

    return call(bot_token, "sendMessage", message)


def send_audio(bot_token, chat_id, audio, caption, title, silent=False):
    """
    Send a sound that plays right in the chat. `audio` is the bytes of an .mp3
    file, or the "file_id" of one Telegram already has, so the same file doesn't have
    to be uploaded again for every person. `silent` means no notification sound.
    Returns the sent message, which has the file_id in ["audio"]["file_id"].
    """
    message = {"chat_id": chat_id, "caption": caption, "parse_mode": "HTML",
               "title": title, "performer": "TLDR Daily", "disable_notification": silent}
    if isinstance(audio, str):
        return call(bot_token, "sendAudio", {**message, "audio": audio})
    return call(bot_token, "sendAudio", message, files={"audio": (f"{title}.mp3", audio, "audio/mpeg")})


def send_video(bot_token, chat_id, video, caption, seconds, width, height, silent=False, buttons=None):
    """Like send_audio(), for an .mp4 file (up to 50 MB). `buttons` are like send_message()'s."""
    message = {"chat_id": chat_id, "caption": caption, "parse_mode": "HTML",
               "duration": round(seconds), "width": width, "height": height, "supports_streaming": True,
               "disable_notification": silent}
    if buttons:
        keyboard = {"inline_keyboard": buttons}
        # Sent along with a file, it has to be written out as JSON text.
        message["reply_markup"] = keyboard if isinstance(video, str) else json.dumps(keyboard)
    if isinstance(video, str):
        return call(bot_token, "sendVideo", {**message, "video": video})
    return call(bot_token, "sendVideo", message, files={"video": ("tldr-daily.mp4", video, "video/mp4")})


def delete_message(bot_token, chat_id, message_id):
    call(bot_token, "deleteMessage", {"chat_id": chat_id, "message_id": message_id})


def send_typing(bot_token, chat_id):
    """
    Show "typing..." at the top of the chat while the bot works on a slow reply
    (like fetching the news). It disappears when the reply arrives. If it fails,
    that's fine - it's only a nicety, so we carry on without it.
    """
    try:
        call(bot_token, "sendChatAction", {"chat_id": chat_id, "action": "typing"})
    except Exception as error:
        print(f"Couldn't show typing: {error}")


def answer_button(bot_token, callback_query_id, text=None):
    """
    Tell Telegram we've handled a button tap. Without this, the button shows
    a loading spinner for a while. `text` pops up briefly at the top of the chat.
    """
    data = {"callback_query_id": callback_query_id}
    if text:
        data["text"] = text
    return call(bot_token, "answerCallbackQuery", data)
