"""
Sends messages to Telegram.

Telegram bots are controlled through a simple web API: we send an HTTPS
request to api.telegram.org with our bot token, and Telegram delivers the
message. Docs: https://core.telegram.org/bots/api#sendmessage
"""

import requests

TELEGRAM_MESSAGE_LIMIT = 4096  # Telegram rejects messages longer than this


def send_message(bot_token, chat_id, text):
    """Send `text` (formatted with simple HTML like <b>bold</b>) to a Telegram chat."""
    if len(text) > TELEGRAM_MESSAGE_LIMIT:
        raise ValueError(f"Message is {len(text)} characters; Telegram's limit is {TELEGRAM_MESSAGE_LIMIT}.")

    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    response = requests.post(url, timeout=30, json={
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "HTML",              # lets us use <b>, <i> and <a href> tags
        "disable_web_page_preview": True,  # stops Telegram adding a big link preview
    })

    # If Telegram says something went wrong (bad token, wrong chat ID...),
    # stop with a clear error message so we notice it in GitHub Actions.
    if not response.ok:
        raise RuntimeError(f"Telegram error {response.status_code}: {response.text}")
