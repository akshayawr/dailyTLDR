"""
TLDR Daily - the daily brief. GitHub Actions runs this file every day at 10 AM.

What it does:
  1. Fetches the latest Singapore and world headlines from RSS feeds, once,
     skipping any it already sent in the last week.
  2. Sends every subscriber their own copy: greeted by name, with their
     followed topics, streak, and buttons for "Tell me more", picking a
     story to read properly, and saving for later.
  3. Asks each subscriber what they remember about yesterday's biggest story.
  On Sundays, it also adds a recap of the week, their takeaways and reading list.
  4. Saves the day's articles to Supabase with their embeddings, for /ask.
  5. On Sundays, starts making the podcast and video (see jobs/podcast.py). The brief has
     buttons to ask for them.
  If you get the daily video (see tldr/bot/episodes.py), your brief isn't sent now: it's
  kept for the video at about 9 PM, which has a button for it (see jobs/daily_video.py).
  If anything goes wrong, it sends the owner (you) an alert.

Run it yourself, from the project folder (the one with README.md):
  - Preview only (prints the message, sends nothing):  DRY_RUN=1 python -m jobs.daily
  - Preview with the Sunday recap on any day:  RECAP=1 DRY_RUN=1 python -m jobs.daily
  - Really send it:  set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID, then  python -m jobs.daily
  - Send even if today's brief already went out:  FORCE=1 python -m jobs.daily
"""

import os
import time
from datetime import datetime, timedelta, timezone

from tldr.news.article import fetch_paragraphs
from tldr.news.ask import save_new_articles
from tldr.services import articles_db, storage
from tldr.news.brief import ACTION_ROW, all_headlines, fetch_shared_brief, format_brief, personalise
from tldr.services.history import add_today, load_history, recently_sent_titles, save_history
from tldr.bot import episodes
from tldr.bot.reading_list import reminder_section
from tldr.news.recap import week_in_review_section
from tldr.news.threads import update_stories
from tldr.bot.reflection import (choose_recall_story, journal_section, recall_question,
                        skip_button, streak_line)
from tldr.services.telegram_api import TelegramError, send_message

SINGAPORE_TIME = timezone(timedelta(hours=8))  # UTC+8
HISTORY_FILE = "data/sent_history.json"
BRIEF_HOUR = 10  # 10 AM: the brief is never sent earlier than this (Singapore time)
SUNDAY = 6  # Python numbers the weekdays from Monday = 0 to Sunday = 6

# Telegram allows about 30 messages a second. Pausing between subscribers
# keeps us well under that.
PAUSE_BETWEEN_SUBSCRIBERS = 0.1  # seconds


def reason_to_skip(now, history, force):
    """
    Why this run shouldn't send the brief, or None if it should.

    Several triggers start this job: cron-job.org at 10:00, plus GitHub's own
    schedule, which checks every half hour but can itself run many hours late.
    So the job checks the clock: the first run from 10 AM onwards sends the
    brief, and all the others skip.
    """
    if force:
        return None
    if now.hour < BRIEF_HOUR:
        return f"It's only {now:%H:%M} in Singapore"
    if now.date().isoformat() in history:
        return "Today's brief was already sent"
    return None


def run_link():
    """A link to this GitHub Actions run's log, or "" when run on your laptop."""
    run_id = os.environ.get("GITHUB_RUN_ID")
    if not run_id:
        return ""
    run_url = f"{os.environ['GITHUB_SERVER_URL']}/{os.environ['GITHUB_REPOSITORY']}/actions/runs/{run_id}"
    return f'\n<a href="{run_url}">See what went wrong</a>'


def failure_alert(error):
    """A short message telling you the brief failed, with a link to the details."""
    # We only include the error's type (e.g. "ConnectionError"), not its full
    # text, because some errors contain the request URL - which has the bot token in it.
    return f"⚠️ <b>TLDR Daily failed today</b> ({type(error).__name__}).{run_link()}"


def personal_brief(db, chat_id, today, history, shared, candidates, skip_titles, include_recap):
    """Build one subscriber's brief. Returns (text, buttons, their personalised headlines)."""
    takeaways = storage.load_takeaways(db, chat_id) if db else []
    follows = storage.load_follows(db, chat_id) if db else []
    saved = storage.load_saved(db, chat_id) if db else []
    name = storage.load_name(db, chat_id) if db else None
    stories = storage.load_stories(db, chat_id) if db else []

    headlines = personalise(shared, candidates, follows, skip_titles, stories)

    extra_sections = []
    if include_recap:
        extra_sections.append(week_in_review_section(history, today))
        extra_sections.append(journal_section(takeaways, today))
        extra_sections.append(reminder_section(saved))
    # Only on GitHub, because that's where the podcast gets made.
    offer_episode = bool(include_recap and db and os.environ.get("GITHUB_OUTPUT")
                         and episodes.is_offered_to(chat_id, os.environ.get("TELEGRAM_CHAT_ID")))
    if offer_episode:
        extra_sections.append(episodes.OFFER_TEXT)
    extra_sections.append(streak_line(takeaways, today))

    # Without the database, the buttons just open the articles.
    text, buttons = format_brief(today, headlines, extra_sections, tell_me_more=bool(db), name=name)
    if db:
        buttons.append(ACTION_ROW)
    if offer_episode:
        buttons.append(episodes.button_row(today.isoformat()))
    return text, buttons, headlines


def remember_story_news(db, chat_id, headlines, today):
    """Note today's news on the stories they follow, and drop ones gone quiet."""
    stories = storage.load_stories(db, chat_id)
    if stories:
        titles = [h["title"] for h in all_headlines(headlines) + headlines.get("stories", [])]
        storage.save_stories(db, chat_id, update_stories(stories, titles, today))


def send_recall_question(db, bot_token, chat_id, history, today):
    """Ask what they remember about yesterday's biggest story."""
    yesterday = today - timedelta(days=1)
    picked = storage.load_pick(db, chat_id, yesterday.isoformat())
    story = choose_recall_story(
        history.get(yesterday.isoformat(), []),
        picked_title=picked["title"] if picked else None,
    )
    if not story:
        return

    send_message(bot_token, chat_id, recall_question(story), skip_button())
    # Remember what we asked, so the webhook knows what their reply is about.
    storage.set_waiting(db, chat_id, {"kind": "recall", "headline": story})


def send_to_everyone(db, bot_token, owner, subscribers, send_one):
    """
    Call send_one(chat_id) for each subscriber. One person's problem doesn't
    stop everyone else's brief: if they blocked the bot, they're unsubscribed;
    any other error is collected and reported to the owner at the end.
    Returns how many were sent successfully.
    """
    sent = 0
    failures = []
    for chat_id in subscribers:
        try:
            send_one(chat_id)
            sent += 1
        except TelegramError as error:
            if error.status == 403 and chat_id != owner:  # they blocked the bot or deleted their account
                print(f"Subscriber {chat_id} blocked the bot - unsubscribing them.")
                storage.unsubscribe(db, chat_id)
                storage.log_event(db, "leave", datetime.now(SINGAPORE_TIME).date().isoformat())
            else:
                print(f"Couldn't send to {chat_id}: {error}")
                failures.append((chat_id, error))
        except Exception as error:
            print(f"Couldn't send to {chat_id}: {error}")
            failures.append((chat_id, error))
        time.sleep(PAUSE_BETWEEN_SUBSCRIBERS)

    if failures:
        error_types = ", ".join(sorted({type(error).__name__ for _, error in failures}))
        send_message(bot_token, owner,
                     f"⚠️ <b>TLDR Daily couldn't reach {len(failures)} of {len(subscribers)} "
                     f"subscribers today</b> ({error_types}).{run_link()}")
        # If you (the owner) didn't get it, fail the run so it shows up red on GitHub.
        if any(chat_id == owner for chat_id, _ in failures):
            raise failures[0][1]
    return sent


def main():
    now = datetime.now(SINGAPORE_TIME)
    today = now.date()
    history = load_history(HISTORY_FILE)
    skip_titles = recently_sent_titles(history)

    # The recap goes out on Sundays. Setting RECAP=1 shows it on any day, for testing.
    include_recap = today.weekday() == SUNDAY or bool(os.environ.get("RECAP"))

    # The database is optional: without it, only you get the brief, and
    # without the buttons, recall question, streak and journal.
    db = storage.connect()
    owner = os.environ.get("TELEGRAM_CHAT_ID", "")

    if os.environ.get("DRY_RUN"):
        shared, candidates = fetch_shared_brief(skip_titles, history, today)
        text, buttons, _ = personal_brief(db, owner, today, history, shared, candidates, skip_titles, include_recap)
        print(text)
        print("\nButtons:", [[button["text"] for button in row] for row in buttons])
        return

    skip = reason_to_skip(now, history, force=os.environ.get("FORCE"))
    if skip:
        print(f"{skip} - skipping. (Set FORCE=1 to send it anyway.)")
        return

    # These come from GitHub Secrets (or your terminal when testing).
    # They are never written in the code.
    bot_token = os.environ["TELEGRAM_BOT_TOKEN"]

    # Step 1: fetch the news once, for everyone.
    try:
        shared, candidates = fetch_shared_brief(skip_titles, history, today)
    except Exception as error:
        send_message(bot_token, owner, failure_alert(error))
        raise  # still fail the run, so it shows up red on GitHub

    history = add_today(history, today, all_headlines(shared))
    save_history(HISTORY_FILE, history)

    if db:
        # Save today's headlines for the webhook (/today, buttons) and the website.
        storage.save_brief(db, today.isoformat(), shared)
        storage.subscribe(db, owner)  # you always get the brief
        subscribers = storage.load_subscribers(db)
    else:
        subscribers = [owner]

    # Step 2: send everyone their own copy.
    def send_one(chat_id):
        text, buttons, headlines = personal_brief(db, chat_id, today, history, shared, candidates,
                                                  skip_titles, include_recap)
        if db and episodes.gets_daily_video(chat_id, owner, today):
            # The video asks its own recall question, about today's news.
            storage.hold_brief(db, chat_id, today.isoformat(), text, buttons)
            remember_story_news(db, chat_id, headlines, today)
            return
        send_message(bot_token, chat_id, text, buttons)
        if db:
            remember_story_news(db, chat_id, headlines, today)
            send_recall_question(db, bot_token, chat_id, history, today)

    sent = send_to_everyone(db, bot_token, owner, subscribers, send_one)
    print(f"Brief sent to {sent} of {len(subscribers)} subscribers!")

    # Step 3: save today's articles for /ask. This comes after the brief, so
    # if Supabase or Gemini is down, everyone still got their brief.
    save_articles_for_ask(bot_token, owner, shared, candidates, today)

    # Step 4: on Sundays, ask for the podcast and video. They take a while, so
    # they're made by a separate job that starts when this one is done.
    if include_recap:
        ask_for_podcast()


def ask_for_podcast():
    """Tell GitHub Actions to run the podcast job next (see .github/workflows/daily-brief.yml)."""
    output_file = os.environ.get("GITHUB_OUTPUT")  # only set when running on GitHub
    if output_file:
        with open(output_file, "a", encoding="utf-8") as file:
            file.write("podcast=yes\n")


def save_articles_for_ask(bot_token, owner, shared, candidates, today):
    """Embed and save today's articles. A failure only sends you an alert."""
    articles = articles_db.connect()
    if not articles:
        print("SUPABASE_URL / SUPABASE_SECRET_KEY not set - skipping saving articles for /ask.")
        return
    try:
        saved = save_new_articles(articles, all_headlines(shared), candidates, today, fetch_paragraphs)
        print(f"Saved {saved} new articles for /ask.")
    except Exception as error:
        print(f"Couldn't save articles for /ask: {error}")
        send_message(bot_token, owner, f"⚠️ <b>Couldn't save today's articles for /ask</b> "
                                       f"({type(error).__name__}). The brief went out as normal.{run_link()}")


if __name__ == "__main__":
    main()
