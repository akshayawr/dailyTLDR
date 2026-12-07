# ☀️ TL;DR Daily

A Telegram bot that sends me a short current-affairs brief every morning at 7:30 AM (Singapore time). It has 3 Singapore headlines and 3 world headlines, each with a one-line summary and a link.

## Why I built it

I wanted to stay up to date on Singapore and world news **without** relying on social media feeds, which are noisy, algorithm-driven and easy to lose time in. Rather than relying on myself to remember to check the news, the news comes to me: six stories, under two minutes to read, then on with my day.

## How it works

```
GitHub Actions (daily cron, 7:30 AM SGT)
        │
        ▼
main.py ──► news.py ──► RSS feeds (CNA, Straits Times, BBC, Reuters)
        │                 fetch → clean HTML → trim to 1-line blurb → mix sources
        ▼
telegram_api.py ──► Telegram Bot API ──► 📱 my phone
```

- **Sources:** free public RSS feeds. No paid APIs, no AI. It **runs for $0**.
- **Hosting:** GitHub Actions runs the script on a schedule, so no server or laptop has to stay on.
- **Security:** the bot token and chat ID are stored as encrypted GitHub Secrets, never in the code.
- **Resilience:** if one news feed is down, the brief still goes out using the other sources.

## Tech

Python 3.12 · `feedparser` · `requests` · Telegram Bot API · GitHub Actions

## Project structure

| File | What it does |
|------|--------------|
| `main.py` | Entry point: builds the brief and sends it |
| `feeds.py` | The list of RSS sources (edit here to change sources) |
| `news.py` | Downloads feeds, cleans up text, picks headlines |
| `telegram_api.py` | Sends the message through the Telegram Bot API |
| `.github/workflows/daily-brief.yml` | The daily schedule |

## Run it locally

```bash
pip install -r requirements.txt
DRY_RUN=1 python main.py          # preview the message without sending
```

## Roadmap

- [ ] Daily quiz question about yesterday's news
- [ ] Reading streak counter
- [ ] Sunday "week in review" recap

The brief is built from a list of independent sections (`build_brief()` in `main.py`), so each of these can be added as a new section without changing the existing code.
