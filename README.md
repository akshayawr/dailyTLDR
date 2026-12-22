# ☀️ TLDR Daily

[![Tests](https://github.com/akshayawr/dailyTLDR/actions/workflows/tests.yml/badge.svg)](https://github.com/akshayawr/dailyTLDR/actions/workflows/tests.yml)
[![Daily Brief](https://github.com/akshayawr/dailyTLDR/actions/workflows/daily-brief.yml/badge.svg)](https://github.com/akshayawr/dailyTLDR/actions/workflows/daily-brief.yml)

A Telegram bot that sends a one-minute Singapore and world news video every evening, with the full brief a tap away, and then helps you actually **remember** it.

**🌐 Website:** [dailytldr.vercel.app](https://dailytldr.vercel.app), with today's brief, the past week, and a button to subscribe on Telegram.

## Why I built it

I wanted to stay up to date on the news **without** social media feeds, which are noisy, algorithm-driven and easy to lose time in. So the news comes to me: six stories at 10 AM, under two minutes to read.

But I noticed a second problem: skimming a headline *feels* like knowing the news, yet a day later you can't say what the story was about. So TLDR Daily is designed against headline-skimming. It asks me to put stories into my own words, a technique called retrieval practice that is one of the best-studied ways to make information stick. There's no scoring and no right or wrong. It just asks, I answer, and it shows me the real summary to compare.

## Features

**The daily brief (fetched at 10 AM, sent under the evening video)**
- 3 Singapore headlines (CNA, The Straits Times) and 3 world headlines (BBC, The Guardian), each with a one-line summary. Outlets, tags and follow-ups are in "Tell me more", so the brief stays quick to read.
- **📰 Tell me more:** feed summaries are only about one sentence long, which isn't enough to understand a story. Tapping a story's number makes the bot fetch the article and send its opening paragraphs in the chat, with any jargon in them explained. The recall feature uses these paragraphs too.
- **Smarter ranking:** stories covered by several outlets come first. In the Singapore section, stories that affect daily life rank above individual crime and court cases.
- **Fewer walls:** when a paywalled (🔒 Straits Times) or bot-blocking (The Guardian) outlet shares a story with an easier-to-read one, the brief links to the easier one.
- **🔥 Top-story detection:** a story reported by several outlets is probably the most important, so the bot compares headlines across sources by their key words. Stories with multiple outlets go first, even when each outlet words its headline differently.
- **No repeats:** headlines sent in the past 7 days are never sent again.
- **📅 Sunday recap:** the week's 5 biggest stories, plus everything I wrote that week.

**Making it make sense**
- **🧵 Developing stories:** if a headline continues a story from earlier in the week, "Tell me more" shows the earlier headline, so you can follow how it unfolds. Follow-ups are worded differently, so this uses a looser match than duplicate detection: shared key words, at least one of them a name.
- **📘 Jargon buster:** a glossary of terms (GDP, MAS, CPF, tariff, confidence vote…), written once in plain English. When one appears in the day's stories, the brief explains it.
- **🏷️ "Why it matters" tags:** keyword rules label stories 💰 Your wallet, 🌐 Big picture, 🇸🇬 SG life or 🎓 Students.
- **🧵 Follow this story:** the "Tell me more" message has a button to follow that story. New developments on it are flagged in your brief (🧵 Story you follow), and ones that didn't make the top 3 get their own section. Matching uses the newest headline as well as the first, so the story can drift (day 5's headline may share nothing with day 1's). Up to 5 stories; `/follow` lists them with stop buttons, and stories with no news for 14 days drop off on their own.
- **📌 Followed topics:** `/follow Nvidia` marks every story about it, including ones that didn't make the top 3.

**Making it stick**
- **🧠 Recall:** each day the bot asks what I remember about yesterday's biggest story. I reply in a line, and it shows the real summary so I can compare.
- **📖 Deep read:** I pick one story to read properly. At 9 PM the bot asks me to sum it up in one line. One story understood beats six glanced at.
- **📓 Journal:** every takeaway is saved. `/journal` shows recent ones.
- **🔖 Reading list:** save any story for later from the brief or `/light`, see the list with `/saved`, and tick stories off with ✅. The Sunday recap reminds me what's still waiting.
- **🌤️ `/light`:** lighter reads (Singapore lifestyle and feel-good stories) for heavy days, with a filter that drops anything about death, war, crime and the like.
- **📊 `/stats`:** current and best streak, takeaways written, reading list size, and the topics I read about most.
- **✍️ Streak:** a day counts when I write a takeaway, not when I tap a button, so the streak measures understanding rather than opening the app.

**❓ Ask about the news (`/ask`)**
- `/ask why are MRT fares going up?` answers from articles the bot has saved, citing each claim like [1] and linking the sources, so you can check them.
- It uses **RAG** (retrieval-augmented generation): each day's articles are saved to Supabase with **embeddings** (lists of numbers describing what each text is about, made by Gemini). Up to 5 articles are found for each question, and Gemini answers using only those.
- **Hybrid search:** **pgvector** finds articles with a similar meaning, Postgres full-text search finds ones with the same words, and the two rankings are combined (reciprocal rank fusion).
- **Relevance cutoff:** articles that aren't close enough to the question are dropped. If none are left, it says so instead of letting the AI guess.
- **Follow-ups:** after a question, `/ask why?` works. Gemini first rewrites it as a full question, and the reply shows how it was understood.
- **Dates:** "this week" or "the last 3 days" only searches that time, and newer articles get a small boost.
- **Measured:** `python -m evals.ask_eval` runs 33 test questions (25 our articles can answer, 8 they can't). On the first day's 40 articles, a right article was in the top 5 for all 25, and all 8 off-topic questions were turned away. Meaning-only search did just as well on a set this small; the keywords are there for exact names as the collection grows.
- Up to 5 questions a day per person, so the free Gemini quota lasts for everyone. Only your last question and its answer are remembered, for follow-ups, and they're deleted after an hour (or with `/stop`).

**🎧 Sunday podcast and 🎬 video**
- The Sunday brief has two buttons, **🎧 Listen** and **🎬 Watch**, for a 2-minute episode of the week's biggest stories, with links to every article. Nothing is sent unless you tap. If you tap while it's still being made, it arrives when it's ready.
- **Script:** Gemini writes it from the articles' opening paragraphs, and only those. Then it's **fact-checked twice**: every number must appear in the articles, and a second AI request looks for claims they don't make. Mistakes are sent back to be rewritten, and if a script can't pass, there's no episode that week.
- **Voice:** Gemini reads it, then a speech-to-text model (**Whisper**) listens to the recording. If words are missing or extra, it's recorded again.
- **Video:** a vertical, animated web page in the website's style, photographed 25 times a second by an invisible browser (**Playwright**) and joined with **ffmpeg**. The sun travels through the episode, facts pop up as they're said, and captions highlight each word, using the times Whisper heard them. Stories that aren't sad or about wrongdoing can get a photo from **Wikimedia Commons**: the AI looks at the search results and picks one that really fits, or none, and the photographer is credited. No outlets' photos, and no AI-generated footage.
- If the best free model is too busy, a backup takes over. If something fails, the brief has already gone out, and only I get an alert.
- **On the website:** the latest episode plays there too, and stays until next week's is ready. The files are kept in Supabase Storage, and old ones are deleted.
- Every subscriber gets the buttons. Set `OFFER_TO_EVERYONE = False` in `tldr/bot/episodes.py` to keep them to myself.

**🎬 Daily video**
- After a week of using it, I found I'd skip reading the brief but always watched the Sunday video. So Monday to Saturday, the brief waits until the evening and comes as a **one-minute video** of the day's top 2 Singapore and top 2 world stories, at about 9:10 PM.
- It's made just like the Sunday one (same fact-checks, voice check and look), with a shorter script.
- Under the video: a **🧠 recall question** about one of its stories, and a **📰 Read today's brief** button for the full brief, with "Tell me more", saving and following.
- If the video can't be made, the brief comes instead, so no day is missed. On Sundays, the brief comes at 10 AM, with the weekly episode.
- Only one question at a time: if the 9 PM deep-read check-in is waiting for an answer, the video doesn't ask its recall question too. A story picked from the evening brief is checked in on the next evening.
- **Free-tier friendly:** the free Gemini tier allows only about 10 voice and 20 writing requests a day per model. A video takes 1–3 and 4–6, and the daily video starts with different models from the Sunday one, so neither uses up the other's quota.
- Every subscriber gets it. Set `DAILY_VIDEO_TO_EVERYONE = False` in `tldr/bot/episodes.py` to keep it to myself, and everyone else gets the 10 AM brief.

**Open to everyone**
- Anyone can `/start` the bot to subscribe. Each person gets their own copy of the brief, greeted by name, with their own followed topics, streak, journal and reading list.
- The news is fetched and ranked **once** a day, then personalised for each subscriber. If one person has blocked the bot, they're unsubscribed and everyone else still gets their brief.
- `/stop` unsubscribes and **deletes** everything stored about that person.
- An owner-only `/admin` command shows subscribers, joins and leaves, and how many people actually used the bot in the past week.

**Commands:** the menu shows `/today` · `/ask` · `/saved` · `/journal` · `/follow` · `/help`. These work too: `/sg` · `/world` · `/light` · `/stats` · `/streak` · `/unfollow` · `/name` · `/stop`

**Engineering**
- **$0 to run:** free RSS feeds, GitHub Actions, and the free tiers of Vercel, Upstash, Supabase and the Gemini API.
- **Secure webhook:** Telegram signs every request with a secret token, and the webhook rejects anything without it. `/admin` only works from the owner's account.
- **Resilient:** if the connection to Telegram drops, it retries. If a news feed is down, the brief still goes out from the other sources. If a run fails, the bot sends me a Telegram alert linking to the error log. The alert deliberately leaves out error details, which can contain the bot token.
- **Tested:** 294 automated tests, run on every push, including full conversations with the bot against an in-memory fake database and a fake Telegram.

## How it works

```
         GitHub Actions (scheduled)                          Vercel (serverless)
 ┌──────────────────────────────────────────┐     ┌──────────────────────────────────────┐
 │ 10:00 AM jobs/daily.py                   │     │ api/webhook.py ◄── Telegram calls    │
 │   RSS feeds → rank → brief + recall Q    │     │   verify secret → tldr/bot/          │
 │ 9:00 PM  jobs/evening.py                 │     │   commands · takeaways · buttons     │
 │   deep-read check-in, then daily video   │     │   + the website                      │
 │ Sundays  jobs/podcast.py                 │     └──────────────────┬───────────────────┘
 │   script → voice → video                 │                        │
 └────────────┬──────────────────┬──────────┘                        │
              │                  │                                   │
              ▼                  ▼                                   ▼
  data/sent_history.json    Upstash Redis  ◄─────────────────────────┘
  (committed to the repo)   today's brief · your pick · pending question · journal

              Supabase (saved articles): the daily job writes them, /ask searches them
              Gemini: embeddings, /ask answers, and the podcast's script and voice
```

- **GitHub Actions** runs the jobs: no server, nothing to keep on. GitHub's own scheduler can run hours late, so **cron-job.org** triggers them on time, with GitHub's schedule kept as a backup. The backup starts each job every half hour, and the job checks the clock: the first run from 10 AM sends the brief (9 PM for the check-in) and the rest skip, so a late run never sends at 5 AM or twice.
- **Vercel** hosts the webhook, which only runs when a message arrives, and the website.
- The **podcast and video** are a second GitHub Actions job, started by the daily one on Sundays. It needs an invisible browser and a speech model, which the other jobs and Vercel don't have to install.
- **Upstash Redis** is the shared memory between the two.
- **Supabase** (Postgres + pgvector) stores articles and their embeddings for `/ask`: the daily job writes them, the webhook searches them.

## Tech

Python 3.12 · `feedparser` · `requests` · `upstash-redis` · `pytest` · Telegram Bot API · GitHub Actions (cron and CI) · Vercel serverless functions · Upstash Redis · Supabase (Postgres + pgvector) · Gemini API (embeddings, answers, scripts and voice) · Whisper · Playwright · ffmpeg

## Project structure

```
dailyTLDR/
├── api/
│   └── webhook.py            The web address Telegram calls, and the website (served by Vercel)
├── jobs/                     Things that run on a schedule, or once (run by GitHub Actions)
│   ├── daily.py              10 AM: fetch the news once, and keep each subscriber's brief for the video (sent on Sundays)
│   ├── evening.py            9 PM: deep-read check-ins
│   ├── daily_video.py        Mon-Sat, after the check-ins: the one-minute video (in place of the 10 AM brief)
│   ├── podcast.py            Sundays, after the brief: make the podcast and video
│   └── setup_webhook.py      One-time: register the webhook and command menu with Telegram
├── tldr/                     The bot's code
│   ├── news/                 Getting the news and turning it into a brief
│   │   ├── feeds.py          ✏️ The news sources
│   │   ├── tags.py           ✏️ Keyword rules for "why it matters" tags
│   │   ├── glossary.py       ✏️ The jargon buster's terms and meanings
│   │   ├── fetch.py          Downloads feeds, detects shared stories, ranks headlines
│   │   ├── article.py        Reads an article's opening paragraphs for "Tell me more"
│   │   ├── threads.py        Spots developing stories across the past week
│   │   ├── brief.py          Builds and formats the brief
│   │   ├── ask.py            /ask: saves articles, finds related ones, answers with sources
│   │   ├── podcast.py        The Sunday podcast: script, fact-check, voice
│   │   └── recap.py          The Sunday week in review
│   ├── bot/                  Talking to people
│   │   ├── commands.py       Replies to commands, takeaways and button taps
│   │   ├── admin.py          The owner-only /admin summary
│   │   ├── reflection.py     Recall, streak and journal logic
│   │   ├── episodes.py       The Sunday brief's Listen and Watch buttons
│   │   ├── reading_list.py   Saving stories for later
│   │   └── stats.py          The /stats summary
│   ├── services/             Connecting to other services
│   │   ├── telegram_api.py   The Telegram Bot API
│   │   ├── storage.py        The Upstash Redis database
│   │   ├── articles_db.py    Supabase + pgvector: saved articles and their embeddings
│   │   ├── files.py          Supabase Storage: the website's podcast and video
│   │   ├── gemini.py         The Gemini API: embeddings, answers and the podcast's voice
│   │   └── history.py        Recently sent headlines (JSON in the repo)
│   ├── video/                The Sunday video
│   │   ├── timing.py         When each word is said, for captions (Whisper)
│   │   ├── scenes.py         What each story's scene shows
│   │   ├── photos.py         Finds free photos on Wikimedia Commons
│   │   ├── page.html         ✏️ The look: an animated web page
│   │   ├── render.py         Turns the page into an .mp4
│   │   └── make.py           Puts those steps together
│   └── website.py            The website: today's brief and the past week
├── supabase/
│   └── schema.sql            The articles table and search functions for /ask
├── evals/
│   ├── ask_eval.py           Measures how often /ask finds the right article
│   └── ask_questions.json    ✏️ The test questions and the articles they should find
├── tests/                    294 automated tests, run on every push
└── data/                     The sent-headline history, updated daily by the bot
```

✏️ = lists you can edit to change what the bot does, no other code needed.

## Run it locally

From the project folder:

```bash
pip install -r requirements-dev.txt
DRY_RUN=1 python -m jobs.daily           # preview the brief without sending
RECAP=1 DRY_RUN=1 python -m jobs.daily   # preview with the Sunday recap
pytest                                   # run the tests
```

To preview the Sunday podcast and video (saves `podcast.mp3` and `podcast.mp4`, sends nothing). It needs a Gemini key in your `.env`, see below:

```bash
pip install -r requirements-podcast.txt
python -m playwright install chromium
set -a; source .env; set +a
DRY_RUN=1 python -m jobs.podcast
```

### Setting up /ask

1. **Supabase:** create a free project at [supabase.com](https://supabase.com). Open **SQL Editor**, paste in all of `supabase/schema.sql`, and press **Run**. Do this again whenever that file changes (it never deletes your articles).
2. **Gemini:** get a free API key at [aistudio.google.com](https://aistudio.google.com) (**Get API key**).
3. **Keys:** add `SUPABASE_URL`, `SUPABASE_SECRET_KEY` and `GEMINI_API_KEY` in three places:
   - GitHub: **Settings > Secrets and variables > Actions** (the daily job saves articles)
   - Vercel: **Project > Settings > Environment Variables**, then redeploy (the webhook answers questions)
   - Your own computer: copy `.env.example` to `.env` and fill it in. `.env` is never committed.
4. Run the **Set up webhook** workflow again, so `/ask` appears in the bot's menu.

Articles are saved after each daily brief, so `/ask` has something to answer from after the next one.

### Sending messages exactly on time

Without this, GitHub's backup schedule sends the brief some time after 10 AM, and the check-in some time after 9 PM.

1. **GitHub token:** [create a fine-grained token](https://github.com/settings/personal-access-tokens/new) for this repository only, with **Actions: Read and write**.
2. **cron-job.org:** create a job that runs every day at 10:00, time zone Asia/Singapore, with:
   - URL: `https://api.github.com/repos/akshayawr/dailyTLDR/actions/workflows/daily-brief.yml/dispatches`
   - Method: `POST`
   - Headers: `Authorization: Bearer YOUR_TOKEN` and `Accept: application/vnd.github+json`
   - Body: `{"ref":"main"}`
3. **Evening check-in:** make a copy of that job for 21:00, with `evening-checkin.yml` in the URL instead of `daily-brief.yml`.

The token lives only in cron-job.org. Never put it in the code.

## Roadmap

- [x] Daily brief with read-more buttons, top-story ranking, no repeats, failure alerts, tests
- [x] Sunday "week in review" recap
- [x] Interactive commands via a webhook
- [x] Recall questions, deep reads, journal and streak
- [x] Developing stories, jargon buster, tags, followed topics
- [x] Reading list, `/stats`, `/light`
- [x] Tell me more, smarter ranking, readable-outlet preference
- [x] Greeting by name, open subscriptions, website
- [x] `/ask`: questions answered from saved articles, with sources
- [x] Sunday podcast and video for every subscriber, sent when asked for
- [x] The latest podcast and video on the website
- [ ] History in Upstash, token expiry reminder
