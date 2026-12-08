"""
The webhook and the website.

Telegram calls /api/webhook whenever someone messages the bot (POST requests).
Anyone visiting dailytldr.vercel.app in a browser gets the website (GET requests).

Vercel turns every Python file in the api/ folder into a web address, so this
file becomes https://<your-project>.vercel.app/api/webhook. Vercel only runs
it when a request arrives, so it costs nothing while nobody is messaging.

The actual reply logic lives in tldr/bot/commands.py. This file just:
  1. checks the request really came from Telegram,
  2. reads the update and hands it to tldr/bot/commands.py,
  3. tells Telegram "got it" (200 OK).
"""

import hmac
import json
import os
import sys
import traceback
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlparse

# Let this file import the tldr package from the main project folder.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tldr.services import storage  # noqa: E402
from tldr import website  # noqa: E402
from tldr.bot.commands import handle_update  # noqa: E402
from tldr.services.telegram_api import call  # noqa: E402

SINGAPORE_TIME = timezone(timedelta(hours=8))  # UTC+8

# The bot's @username, for the website's "Get it on Telegram" button.
# Looked up from Telegram once, then remembered while this function stays warm.
_bot_username = None


def bot_username():
    global _bot_username
    if _bot_username is None:
        try:
            _bot_username = call(os.environ["TELEGRAM_BOT_TOKEN"], "getMe", {})["username"]
        except Exception:
            traceback.print_exc()
            return None  # the page still works, just without the button
    return _bot_username


def came_from_telegram(headers):
    """
    When we registered the webhook (jobs/setup_webhook.py), we gave Telegram a secret
    password. Telegram sends it with every request. Anyone else who finds the web
    address won't know it, so their requests are rejected.
    """
    # .strip() removes stray spaces or line breaks that sneak in when copy-pasting.
    expected = os.environ.get("TELEGRAM_WEBHOOK_SECRET", "").strip()
    received = headers.get("X-Telegram-Bot-Api-Secret-Token", "").strip()

    # Log why a request was rejected (never the secret itself), to help debugging.
    if not expected:
        print("Rejected: TELEGRAM_WEBHOOK_SECRET isn't set on Vercel (redeploy after adding it).")
        return False
    if not received:
        print("Rejected: the request had no secret. Was the Set up webhook workflow run?")
        return False

    # compare_digest compares safely, without leaking hints through timing.
    if not hmac.compare_digest(expected, received):
        print("Rejected: wrong secret. Check Vercel and GitHub have the same TELEGRAM_WEBHOOK_SECRET.")
        return False
    return True


class handler(BaseHTTPRequestHandler):
    def do_POST(self):
        if not came_from_telegram(self.headers):
            self.send_response(401)
            self.end_headers()
            return

        length = int(self.headers.get("Content-Length", 0))
        update = json.loads(self.rfile.read(length))

        try:
            handle_update(
                update,
                storage.connect(),
                os.environ["TELEGRAM_BOT_TOKEN"],
                os.environ["TELEGRAM_CHAT_ID"],
            )
        except Exception:
            # Print the error to Vercel's logs (Project > Logs) so we can debug it.
            traceback.print_exc()

        # Always say "got it". If we returned an error, Telegram would keep
        # re-sending the same update over and over.
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"ok")

    def do_GET(self):
        path = urlparse(self.path).path

        if path.startswith("/api/webhook"):
            # Visiting the webhook in a browser shows this, to check it's running.
            self.respond(200, "text/plain", "TLDR Daily webhook is running ✅")
        elif path in ("/", "/index.html"):
            today = datetime.now(SINGAPORE_TIME).date()
            page = website.build_page(storage.connect(), today, bot_username())
            # Let Vercel's CDN keep a copy for 5 minutes, so lots of visitors
            # don't each cost a trip to the database.
            self.respond(200, "text/html", page, cache="public, s-maxage=300, stale-while-revalidate=600")
        else:
            self.respond(404, "text/plain", "Not found. Try https://dailytldr.vercel.app")

    def respond(self, status, content_type, body, cache=None):
        self.send_response(status)
        self.send_header("Content-Type", f"{content_type}; charset=utf-8")
        if cache:
            self.send_header("Cache-Control", cache)
        self.end_headers()
        self.wfile.write(body.encode())
