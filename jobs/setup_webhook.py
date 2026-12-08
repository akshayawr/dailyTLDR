"""
One-time setup: tells Telegram where the webhook lives, and sets the command menu.

You only need to run this again if the webhook's address changes. It's run from
GitHub Actions ("Set up webhook" workflow) so your secrets never touch your laptop.
"""

import os

from tldr.bot.commands import COMMANDS, OWNER_COMMANDS
from tldr.services.telegram_api import call


def as_telegram_commands(commands):
    return [{"command": name, "description": description} for name, description in commands]


def main():
    bot_token = os.environ["TELEGRAM_BOT_TOKEN"]
    secret = os.environ["TELEGRAM_WEBHOOK_SECRET"].strip()  # ignore stray spaces from copy-pasting

    # e.g. "https://daily-tldr.vercel.app" -> "https://daily-tldr.vercel.app/api/webhook"
    url = os.environ["WEBHOOK_URL"].strip().rstrip("/")
    if not url.endswith("/api/webhook"):
        url += "/api/webhook"

    call(bot_token, "setWebhook", {
        "url": url,
        "secret_token": secret,                            # sent with every update, see api/webhook.py
        "allowed_updates": ["message", "callback_query"],  # messages and button taps only
        "drop_pending_updates": True,                      # ignore anything sent before now
    })
    print(f"Webhook set to {url}")

    # Everyone's menu.
    call(bot_token, "setMyCommands", {"commands": as_telegram_commands(COMMANDS)})
    print("Command menu set:", ", ".join(f"/{name}" for name, _ in COMMANDS))

    # Your menu (the owner's) also has /admin. Telegram lets a bot show a
    # different menu in one particular chat - that's what "scope" does here.
    call(bot_token, "setMyCommands", {
        "commands": as_telegram_commands(COMMANDS + OWNER_COMMANDS),
        "scope": {"type": "chat", "chat_id": int(os.environ["TELEGRAM_CHAT_ID"])},
    })
    print("Owner's menu also has:", ", ".join(f"/{name}" for name, _ in OWNER_COMMANDS))

    info = call(bot_token, "getWebhookInfo", {})
    if info.get("last_error_message"):
        print("Telegram reports a webhook error:", info["last_error_message"])


if __name__ == "__main__":
    main()
