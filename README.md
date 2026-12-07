# ☀️ TLDR Daily

[![Tests](https://github.com/akshayawr/dailyTLDR/actions/workflows/tests.yml/badge.svg)](https://github.com/akshayawr/dailyTLDR/actions/workflows/tests.yml)
[![Daily Brief](https://github.com/akshayawr/dailyTLDR/actions/workflows/daily-brief.yml/badge.svg)](https://github.com/akshayawr/dailyTLDR/actions/workflows/daily-brief.yml)

A Telegram bot that sends me a short Singapore and world news brief every morning, and then helps me actually **remember** it.

## Why I built it

I wanted to stay up to date on the news **without** social media feeds, which are noisy, algorithm-driven and easy to lose time in. So the news comes to me: six stories at 7:30 AM, under two minutes to read.

But I noticed a second problem: skimming a headline *feels* like knowing the news, yet a day later you can't say what the story was about. So TLDR Daily is designed against headline-skimming. It asks me to put stories into my own words, a technique called retrieval practice that is one of the best-studied ways to make information stick. There's no scoring and no right or wrong. It just asks, I answer, and it shows me the real summary to compare.

## Features

**The morning brief (7:30 AM)**
- 3 Singapore headlines (CNA, The Straits Times) and 3 world headlines (BBC, Reuters), each with a one-line summary and a read-more button.
- **🔥 Top-story detection:** a story reported by several outlets is probably the most important, so the bot compares headlines across sources by their key words. Stories with multiple outlets go first, even when each outlet words its headline differently.
- **No repeats:** headlines sent in the past 7 days are never sent again.
- **📅 Sunday recap:** the week's 5 biggest stories, plus everything I wrote that week.

**Making it stick**
- **🧠 Recall:** each morning the bot asks what I remember about yesterday's biggest story. I reply in a line, and it shows the real summary so I can compare.
- **📖 Deep read:** I pick one story to read properly. At 9 PM the bot asks me to sum it up in one line. One story understood beats six glanced at.
- **📓 Journal:** every takeaway is saved. `/journal` shows recent ones.
- **✍️ Streak:** a day counts when I write a takeaway, not when I tap a button, so the streak measures understanding rather than opening the app.

**Commands:** `/today` · `/sg` · `/world` · `/streak` · `/journal` · `/help`

**Engineering**
- **$0 to run:** free RSS feeds, GitHub Actions, Vercel's free tier and Upstash's free tier. No paid APIs.
- **Secure webhook:** Telegram signs every request with a secret token, and the webhook rejects anything without it. Only the owner's chat ID gets responses.
- **Resilient:** if a news feed is down, the brief still goes out from the other sources. If a run fails, the bot sends me a Telegram alert linking to the error log. The alert deliberately leaves out error details, which can contain the bot token.
- **Tested:** 50 automated tests, run on every push, including full conversations with the bot against an in-memory fake database and a fake Telegram.

## How it works

```
         GitHub Actions (scheduled)                          Vercel (serverless)
 ┌──────────────────────────────────────────┐     ┌──────────────────────────────────────┐
 │ 7:30 AM  morning.py                      │     │ api/webhook.py ◄── Telegram calls    │
 │   RSS feeds → rank → brief + recall Q    │     │   verify secret → bot.py             │
 │ 9:00 PM  evening.py                      │     │   commands · takeaways · buttons     │
 │   deep-read check-in                     │     └──────────────────┬───────────────────┘
 └────────────┬──────────────────┬──────────┘                        │
              │                  │                                   │
              ▼                  ▼                                   ▼
  data/sent_history.json    Upstash Redis  ◄─────────────────────────┘
  (committed to the repo)   today's brief · your pick · pending question · journal
```

- **GitHub Actions** runs the scheduled jobs: no server, nothing to keep on.
- **Vercel** hosts the webhook, which only runs when a message arrives.
- **Upstash Redis** is the shared memory between the two.

## Tech

Python 3.12 · `feedparser` · `requests` · `upstash-redis` · `pytest` · Telegram Bot API · GitHub Actions (cron and CI) · Vercel serverless functions · Upstash Redis

## Project structure

| File | What it does |
|------|--------------|
| `morning.py` | Morning job: brief, pick button, recall question |
| `evening.py` | Evening job: deep-read check-in |
| `api/webhook.py` | The web address Telegram calls; checks the secret, then hands off to `bot.py` |
| `bot.py` | Replies to commands, takeaways and button taps |
| `brief.py` | Fetches and formats the brief |
| `news.py` | Downloads feeds, cleans text, detects shared stories, ranks headlines |
| `reflection.py` | Recall, streak and journal logic (no internet or database, easy to test) |
| `recap.py` | The Sunday week in review |
| `storage.py` | Reads and writes Upstash Redis |
| `history.py` | Remembers recently sent headlines (JSON in the repo) |
| `telegram_api.py` | Talks to the Telegram Bot API |
| `feeds.py` | The list of RSS sources |
| `setup_webhook.py` | One-time: registers the webhook and command menu with Telegram |
| `tests/` | Automated tests, run on every push |

## Run it locally

```bash
pip install -r requirements-dev.txt
DRY_RUN=1 python morning.py          # preview the brief without sending
RECAP=1 DRY_RUN=1 python morning.py  # preview with the Sunday recap
pytest                               # run the tests
```

## Roadmap

- [x] Daily brief with read-more buttons, top-story ranking, no repeats, failure alerts, tests
- [x] Sunday "week in review" recap
- [x] Interactive commands via a webhook
- [x] Recall questions, deep reads, journal and streak
- [ ] 🧵 Developing stories: link today's update to earlier days of the same story
- [ ] Let anyone subscribe
