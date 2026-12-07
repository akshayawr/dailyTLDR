# ☀️ TLDR Daily

[![Tests](https://github.com/akshayawr/dailyTLDR/actions/workflows/tests.yml/badge.svg)](https://github.com/akshayawr/dailyTLDR/actions/workflows/tests.yml)
[![Daily Brief](https://github.com/akshayawr/dailyTLDR/actions/workflows/daily-brief.yml/badge.svg)](https://github.com/akshayawr/dailyTLDR/actions/workflows/daily-brief.yml)

A Telegram bot that sends me a short current-affairs brief every morning at 7:30 AM (Singapore time). It has 3 Singapore headlines and 3 world headlines, each with a one-line summary and a button to read the full article.

## Why I built it

I wanted to stay up to date on Singapore and world news **without** relying on social media feeds, which are noisy, algorithm-driven and easy to lose time in. Rather than relying on myself to remember to check the news, the news comes to me: six stories, under two minutes to read, then on with my day.

## Features

- **🔥 Top-story detection:** a story reported by several outlets is probably the most important, so the bot compares headlines across sources by their key words. Stories with multiple outlets go first and are marked 🔥, even when each outlet words its headline differently.
- **No repeats:** the bot remembers what it sent over the past 7 days, stored as a JSON file that the workflow commits back to the repo, and never sends the same headline twice.
- **📅 Sunday recap:** every Sunday the brief ends with the week's 5 biggest stories, chosen from the bot's own history by how many outlets covered them, with the same story shown only once even if its headline changed during the week.
- **Balanced sources:** headlines alternate between outlets, and near-duplicate stories are shown only once.
- **Resilient:** if one news feed is down, the brief still goes out using the others, with a note saying which source was unreachable.
- **Failure alerts:** if a run fails, the bot sends me a Telegram alert linking to the error log, so I'm not left without a brief and no idea why. The alert deliberately leaves out error details, which can contain the bot token.
- **$0 to run:** free public RSS feeds, free GitHub Actions scheduling, no paid APIs, no server.
- **Secrets stay secret:** the bot token and chat ID live in encrypted GitHub Secrets, never in the code.

## How it works

```
GitHub Actions (daily cron, 7:30 AM SGT)
        │
        ▼
main.py ──► news.py ──► RSS feeds (CNA, Straits Times, BBC, Reuters)
   │          fetch → clean HTML → 1-line blurbs → mix sources
   │          → detect multi-outlet stories → rank → skip already-sent
   │
   ├──► history.py ──► data/sent_history.json (committed back to the repo)
   ├──► recap.py   ──► Sundays: week's top stories from the history
   │
   ▼
telegram_api.py ──► Telegram Bot API ──► 📱 message + "read more" buttons
```

## Tech

Python 3.12 · `feedparser` · `requests` · `pytest` · Telegram Bot API · GitHub Actions (scheduled jobs and CI)

## Project structure

| File | What it does |
|------|--------------|
| `main.py` | Entry point: builds the brief, sends it, alerts on failure |
| `feeds.py` | The list of RSS sources (edit here to change sources) |
| `news.py` | Downloads feeds, cleans text, detects shared stories, ranks headlines |
| `history.py` | Remembers recently sent headlines |
| `recap.py` | Builds the Sunday "week in review" |
| `telegram_api.py` | Sends messages and buttons through the Telegram Bot API |
| `tests/` | Automated tests (run on every push by GitHub Actions) |
| `.github/workflows/daily-brief.yml` | The daily schedule |
| `.github/workflows/tests.yml` | Runs the tests on every push |

## Run it locally

```bash
pip install -r requirements-dev.txt
DRY_RUN=1 python main.py          # preview the message without sending
RECAP=1 DRY_RUN=1 python main.py  # preview with the Sunday recap
pytest                            # run the tests
```

## Roadmap

- [x] Read-more buttons, top-story ranking, no repeats, failure alerts, automated tests
- [x] Sunday "week in review" recap
- [ ] Interactive commands (`/today`, `/sg`, `/world`) via a webhook
- [ ] Reading streak counter
- [ ] Let anyone subscribe

The brief is built from a list of independent sections (`build_brief()` in `main.py`), so each new feature can be added as a section without changing the existing code.
