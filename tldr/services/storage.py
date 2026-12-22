"""
Saves and loads the bot's data in an Upstash Redis database.

Redis is a simple database that stores values under names called "keys",
a bit like a giant Python dictionary that lives on the internet. Both the
daily GitHub jobs and the Vercel webhook connect to the same database, which
is how they share information (like which story you picked to read).

The keys we use:
    brief:2026-12-08        that day's headlines (kept for 8 days, for the website)
    subscribers             everyone who gets the daily brief (a set of chat IDs)
    pick:<chat>:2026-12-08  the story you chose to read properly that day
    waiting:<chat>          the question the bot is waiting for you to answer
    checkin:<chat>:2026-12-08  set once the evening check-in was sent that day
    takeaways:<chat>        everything you've written, newest first
    follows:<chat>          the topics you follow, e.g. ["Fed", "Nvidia"]
    stories:<chat>          the developing stories you follow (🧵 Follow this story)
    saved:<chat>            your reading list (stories saved for later)
    light:<chat>            the last /light stories shown (kept for 1 day)
    name:<chat>             what the bot calls you, e.g. "Akshaya"
    asks:<chat>:2026-12-08  how many /ask questions you asked that day (kept for 1 day)
    last_ask:<chat>         your last /ask question and its answer, so you can follow up (kept for 1 hour)
    active:2026-12-08       everyone who used the bot that day (kept for 8 days, for /admin)
    episode:2026-12-13:audio   that Sunday's podcast (or :video), for its button (kept for 8 days)
    website_episode         the episode on the website (kept until the next one replaces it)
    wanted:2026-12-13:audio    who tapped Listen (or :video, Watch) before it was ready (kept for 1 day)
    held:<chat>:2026-12-22     your brief that day, if you get the daily video instead: its 📰 button sends it (kept for 8 days)
    daily_video:2026-12-22     how that day's video went: "started", "sent" or "failed" (kept for 3 days)
    events                  a log of joins and leaves, newest first (for /admin)

Every function takes `db` (the database connection) as its first argument.
That lets the tests pass in a pretend database instead of a real one.
"""

import json
import os

from upstash_redis import Redis

ONE_HOUR = 60 * 60  # in seconds
ONE_DAY = 24 * ONE_HOUR
THREE_DAYS = 3 * ONE_DAY
EIGHT_DAYS = 8 * ONE_DAY
MAX_TAKEAWAYS = 1000


def connect():
    """
    Connect to the database, using the address and password from the
    environment. Returns None if they aren't set (e.g. a local preview),
    so the bot can still send the brief without the extra features.
    """
    # Vercel's Upstash integration may name these either way, so accept both.
    url = os.environ.get("UPSTASH_REDIS_REST_URL") or os.environ.get("KV_REST_API_URL")
    token = os.environ.get("UPSTASH_REDIS_REST_TOKEN") or os.environ.get("KV_REST_API_TOKEN")
    if not url or not token:
        return None
    return Redis(url=url, token=token, allow_telemetry=False)


# Redis stores text, so we turn Python lists/dicts into JSON text to save them,
# and back again when loading.

def _save(db, key, value, expires_in=None):
    """Save `value` under `key`. It's deleted after `expires_in` seconds, or kept forever if None."""
    db.set(key, json.dumps(value, ensure_ascii=False), ex=expires_in)


def _load(db, key):
    raw = db.get(key)
    return json.loads(raw) if raw else None


# --- Today's brief ------------------------------------------------------------

def save_brief(db, day, brief_headlines):
    _save(db, f"brief:{day}", brief_headlines, EIGHT_DAYS)


def load_brief(db, day):
    return _load(db, f"brief:{day}")


# --- Subscribers -----------------------------------------------------------------
# A Redis "set": a list where each chat ID appears at most once. Adding and
# removing happen in one step on the database, so two people subscribing at
# the same moment can't overwrite each other.

def subscribe(db, chat_id):
    db.sadd("subscribers", str(chat_id))


def unsubscribe(db, chat_id):
    db.srem("subscribers", str(chat_id))


def is_subscribed(db, chat_id):
    return bool(db.sismember("subscribers", str(chat_id)))


def load_subscribers(db):
    return sorted(db.smembers("subscribers") or [])


def count_subscribers(db):
    return db.scard("subscribers")


# --- Activity, for /admin -----------------------------------------------------------

def mark_active(db, chat_id, day):
    """Note that someone used the bot (sent a message or tapped a button) on `day`."""
    db.sadd(f"active:{day}", str(chat_id))
    db.expire(f"active:{day}", EIGHT_DAYS)


def active_users(db, days):
    """Everyone who used the bot on any of `days` (each person counted once)."""
    users = set()
    for day in days:
        users.update(db.smembers(f"active:{day}") or [])
    return users


def log_event(db, kind, day):
    """Record a "join" or "leave" on `day`."""
    db.lpush("events", json.dumps({"kind": kind, "date": day}))
    db.ltrim("events", 0, 999)  # keep the newest 1000


def load_events(db):
    return [json.loads(raw) for raw in db.lrange("events", 0, 999)]


def delete_user_data(db, chat_id):
    """Erase everything stored about one person (for /stop)."""
    db.delete(*(f"{kind}:{chat_id}" for kind in
                ("name", "follows", "stories", "saved", "takeaways", "waiting", "light", "last_ask")))


# --- The story you picked to read properly -----------------------------------

def save_pick(db, chat_id, day, headline):
    _save(db, f"pick:{chat_id}:{day}", headline, THREE_DAYS)


def load_pick(db, chat_id, day):
    return _load(db, f"pick:{chat_id}:{day}")


# --- The question the bot is waiting for you to answer -----------------------

def set_waiting(db, chat_id, question):
    """`question` is a dict like {"kind": "recall", "headline": {...}}"""
    _save(db, f"waiting:{chat_id}", question, ONE_DAY)


def get_waiting(db, chat_id):
    return _load(db, f"waiting:{chat_id}")


def clear_waiting(db, chat_id):
    db.delete(f"waiting:{chat_id}")


# --- Whether the evening check-in was already sent ---------------------------

def mark_checkin_sent(db, chat_id, day):
    db.set(f"checkin:{chat_id}:{day}", "1", ex=THREE_DAYS)


def checkin_sent(db, chat_id, day):
    return db.get(f"checkin:{chat_id}:{day}") is not None


# --- Topics you follow ---------------------------------------------------------

def load_follows(db, chat_id):
    return _load(db, f"follows:{chat_id}") or []


def save_follows(db, chat_id, topics):
    _save(db, f"follows:{chat_id}", topics)


# --- Stories you follow ------------------------------------------------------
# Each is a dict like {"title": "...", "latest": "...", "since": "2026-12-08",
# "last_seen": "2026-12-09"}. See tldr/news/threads.py.

def load_stories(db, chat_id):
    return _load(db, f"stories:{chat_id}") or []


def save_stories(db, chat_id, stories):
    _save(db, f"stories:{chat_id}", stories)


# --- Your reading list ----------------------------------------------------------

def load_saved(db, chat_id):
    return _load(db, f"saved:{chat_id}") or []


def save_saved(db, chat_id, items):
    _save(db, f"saved:{chat_id}", items)


# --- The last /light stories (so their save buttons know which story is which) --

def save_light(db, chat_id, headlines):
    _save(db, f"light:{chat_id}", headlines, ONE_DAY)


def load_light(db, chat_id):
    return _load(db, f"light:{chat_id}")


# --- How many /ask questions you've asked today ------------------------------------

def count_ask(db, chat_id, day):
    """Add one to today's /ask count and return the new count."""
    key = f"asks:{chat_id}:{day}"
    count = db.incr(key)
    db.expire(key, ONE_DAY)
    return count


# --- The Sunday podcast and video -------------------------------------------------
# `kind` is "audio" or "video". See tldr/bot/episodes.py.

def save_episode(db, day, kind, item):
    """`item` is what to send, or {"failed": True} if it couldn't be made."""
    _save(db, f"episode:{day}:{kind}", item, EIGHT_DAYS)


def load_episode(db, day, kind):
    return _load(db, f"episode:{day}:{kind}")


def want_episode(db, chat_id, day, kind):
    db.sadd(f"wanted:{day}:{kind}", str(chat_id))
    db.expire(f"wanted:{day}:{kind}", ONE_DAY)


def who_wants_episode(db, day, kind):
    return sorted(db.smembers(f"wanted:{day}:{kind}") or [])


def claim_episode(db, chat_id, day, kind):
    """
    Cross someone off the list, just before sending it to them. True if they were
    still on it, so if two programs try at the same moment, only one sends it.
    """
    return bool(db.srem(f"wanted:{day}:{kind}", str(chat_id)))


# --- The daily video (see jobs/daily_video.py) ---------------------------------------

def hold_brief(db, chat_id, day, text, buttons):
    """Keep someone's brief for later, instead of sending it at 10 AM."""
    _save(db, f"held:{chat_id}:{day}", {"text": text, "buttons": buttons}, EIGHT_DAYS)


def load_held_brief(db, chat_id, day):
    return _load(db, f"held:{chat_id}:{day}")


def set_daily_video(db, day, status):
    _save(db, f"daily_video:{day}", status, THREE_DAYS)


def load_daily_video(db, day):
    return _load(db, f"daily_video:{day}")


def save_website_episode(db, episode):
    """Its links, date and stories. See put_on_website() in jobs/podcast.py."""
    _save(db, "website_episode", episode)


def load_website_episode(db):
    return _load(db, "website_episode")


# --- Your last /ask question, so a follow-up like "why?" makes sense ---------------

def save_last_ask(db, chat_id, exchange):
    """`exchange` is {"question": ..., "answer": ...}. It deletes itself after an hour."""
    _save(db, f"last_ask:{chat_id}", exchange, ONE_HOUR)


def load_last_ask(db, chat_id):
    return _load(db, f"last_ask:{chat_id}")


# --- Your name -------------------------------------------------------------------

def save_name(db, chat_id, name):
    _save(db, f"name:{chat_id}", name)


def load_name(db, chat_id):
    return _load(db, f"name:{chat_id}")


# --- Your takeaways (the journal) --------------------------------------------

def add_takeaway(db, chat_id, takeaway):
    """`takeaway` is a dict like {"date": "2026-12-08", "title": ..., "text": ...}"""
    key = f"takeaways:{chat_id}"
    db.lpush(key, json.dumps(takeaway, ensure_ascii=False))  # add to the front
    db.ltrim(key, 0, MAX_TAKEAWAYS - 1)                      # keep the newest 1000


def load_takeaways(db, chat_id):
    """All your takeaways, newest first."""
    return [json.loads(raw) for raw in db.lrange(f"takeaways:{chat_id}", 0, MAX_TAKEAWAYS - 1)]
