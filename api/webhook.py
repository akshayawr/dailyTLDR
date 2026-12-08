"""
The webhook: the web address Telegram calls whenever you message the bot.

Vercel turns every Python file in the api/ folder into a web address, so this
file becomes https://<your-project>.vercel.app/api/webhook. Vercel only runs
it when a request arrives, so it costs nothing while nobody is messaging.

The actual reply logic lives in bot.py. This file just:
  1. checks the request really came from Telegram,
  2. reads the update and hands it to bot.py,
  3. tells Telegram "got it" (200 OK).
"""

import hmac
import json
import os
import sys
import traceback
from http.server import BaseHTTPRequestHandler

# Let this file import the modules in the main project folder (bot.py etc.).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import storage  # noqa: E402
from bot import handle_update  # noqa: E402


def came_from_telegram(headers):
    """
    When we registered the webhook (setup_webhook.py), we gave Telegram a secret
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
        print("Rejected: the request had no secret. Was setup_webhook.py run?")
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
        """Visiting the address in a browser shows this, to check it's running."""
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write("TLDR Daily webhook is running ✅".encode())
