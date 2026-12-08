"""
The website at dailytldr.vercel.app.

A landing page (what the bot does, how to get it) built around real data: the
phone preview shows the latest actual brief, and below it are today's stories
and the past week's, all read from the briefs the daily job saves in the database.

It shows only headlines, one-line summaries and links to the original articles -
never the articles' paragraphs, which belong to the outlets that wrote them.

build_page() returns the whole page as one string of HTML. The styling and the
little bit of JavaScript are built in; the only other things it loads are fonts.
"""

import random
from datetime import date, timedelta
from html import escape
from string import Template

from tldr.news.brief import PAYWALLED, SECTIONS
from tldr.services import storage

DAYS_SHOWN = 7
REPO_URL = "https://github.com/akshayawr/dailyTLDR"
BRIEF_TIME = "12 PM"
PREVIEW_STORIES = 2       # stories per section in the phone preview
PREVIEW_TITLE_LENGTH = 72
STARS = 28                # stars in the night sky before the sunrise

SECTION_NAMES = {"singapore": "Singapore", "world": "World"}

# Where the news comes from, for the "sources" section.
SOURCES = [
    ("CNA", "Singapore"),
    ("The Straits Times", "Singapore"),
    ("BBC News", "World"),
    ("The Guardian", "World"),
]

# Each tag gets its own pastel colour (a CSS class, defined in the page's styles).
TAG_COLOURS = {"💰": "mint", "🌐": "lavender", "🇸🇬": "peach", "🎓": "sky"}


# --- Icons ------------------------------------------------------------------------------
# Line icons from Lucide (lucide.dev, free to use). Drawn with SVG instead of
# emojis, so they look the same on every phone and computer.

def icon(paths, size=22):
    return (f'<svg aria-hidden="true" width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" '
            f'stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{paths}</svg>')


ICONS = {
    "book": '<path d="M12 7v14"/><path d="M3 18a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h5a4 4 0 0 1 4 4 4 4 0 0 1 4-4h5a1 1 0 0 1 1 1v13a1 1 0 0 1-1 1h-6a3 3 0 0 0-3 3 3 3 0 0 0-3-3z"/>',
    "bulb": '<path d="M15 14c.2-1 .7-1.7 1.5-2.5 1-.9 1.5-2.2 1.5-3.5A6 6 0 0 0 6 8c0 1 .2 2.2 1.5 3.5.7.7 1.3 1.5 1.5 2.5"/><path d="M9 18h6"/><path d="M10 22h4"/>',
    "bookmark": '<path d="m19 21-7-4-7 4V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v16z"/>',
    "bell": '<path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9"/><path d="M10.3 21a1.94 1.94 0 0 0 3.4 0"/>',
    "send": '<path d="m22 2-7 20-4-9-9-4Z"/><path d="M22 2 11 13"/>',
    "play": '<polygon points="6 3 20 12 6 21 6 3"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2v2"/><path d="M12 20v2"/><path d="m4.93 4.93 1.41 1.41"/><path d="m17.66 17.66 1.41 1.41"/><path d="M2 12h2"/><path d="M20 12h2"/><path d="m6.34 17.66-1.41 1.41"/><path d="m19.07 4.93-1.41 1.41"/>',
    "github": '<path d="M15 22v-4a4.8 4.8 0 0 0-1-3.5c3 0 6-2 6-5.5.08-1.25-.27-2.48-1-3.5.28-1.15.28-2.35 0-3.5 0 0-1 0-3 1.5-2.64-.5-5.36-.5-8 0C6 2 5 2 5 2c-.3 1.15-.3 2.35 0 3.5A5.403 5.403 0 0 0 4 9c0 3.5 3 5.5 6 5.5-.39.49-.68 1.05-.85 1.65-.17.6-.22 1.23-.15 1.85v4"/><path d="M9 18c-4.51 2-5-2-7-2"/>',
}

TELEGRAM_ICON = ('<svg aria-hidden="true" viewBox="0 0 24 24" width="18" height="18"><path fill="currentColor" '
                 'd="M21.4 3.6 2.9 10.7c-1.2.5-1.2 2.2.1 2.6l4.6 1.5 1.8 5.4c.3 1 1.6 1.2 2.3.4l2.5-2.8 '
                 '4.7 3.4c.9.6 2.1.2 2.3-.9l3-14.5c.3-1.4-1-2.5-2.3-2.2zM9.6 14.6l8.3-7.4-6.9 8.7-.3 3.3z"/></svg>')


# --- Small helpers -------------------------------------------------------------------------

def short(text, length):
    """Cut `text` to `length` characters at a word boundary, adding "…"."""
    if len(text) <= length:
        return text
    return text[:length].rsplit(" ", 1)[0] + "…"


def day_label(day, today):
    if day == today:
        return "Today"
    if day == today - timedelta(days=1):
        return "Yesterday"
    return f"{day:%A}"


def telegram_link(bot_username):
    return f"https://t.me/{escape(bot_username, quote=True)}?start=web"


def stars_html():
    """Little dots scattered over the night sky. Same places every time (seeded), so the page doesn't jump."""
    rng = random.Random(7)
    dots = []
    for _ in range(STARS):
        x, y = rng.uniform(2, 98), rng.uniform(4, 62)
        size = rng.choice([1, 1.5, 2, 2.5])
        delay = rng.uniform(0, 3)
        dots.append(f'<i style="left:{x:.1f}%;top:{y:.1f}%;width:{size}px;height:{size}px;animation-delay:{delay:.1f}s,0.4s"></i>')
    return "".join(dots)


# --- Pieces of the page -----------------------------------------------------------------------

def chip(tag):
    colour = next((name for emoji, name in TAG_COLOURS.items() if tag.startswith(emoji)), "sand")
    return f'<span class="chip {colour}">{escape(tag)}</span>'


def story_card(headline):
    """One story: tags, headline (linking to the article), summary, outlets, follow-up."""
    title = escape(headline["title"], quote=False)
    link = escape(headline["link"], quote=True)
    parts = ['<article class="story">']

    tags = headline.get("tags", [])
    if tags:
        parts.append('<div class="chips">' + "".join(chip(t) for t in tags) + "</div>")

    fire = '<span class="fire" title="Covered by multiple outlets">🔥</span> ' if len(headline["covered_by"]) > 1 else ""
    parts.append(f'<h4>{fire}<a href="{link}" target="_blank" rel="noopener">{title}</a></h4>')

    if headline.get("blurb"):
        parts.append(f'<p>{escape(headline["blurb"], quote=False)}</p>')

    outlets = [f"{escape(name)} 🔒" if name in PAYWALLED else escape(name) for name in headline["covered_by"]]
    parts.append(f'<div class="outlets">{" · ".join(outlets)}</div>')

    thread = headline.get("thread")
    if thread:
        day = date.fromisoformat(thread["date"])
        parts.append(f'<div class="thread">🧵 Follow-up to {day:%a}’s: {escape(thread["title"], quote=False)}</div>')

    parts.append("</article>")
    return "\n".join(parts)


def brief_columns(brief_headlines):
    """The Singapore and world stories of one brief, side by side."""
    columns = []
    for key in SECTIONS:
        cards = "\n".join(story_card(h) for h in brief_headlines.get(key, [])) or '<p class="muted">No stories.</p>'
        columns.append(f'<div class="column"><h3 class="label {key}">{SECTION_NAMES[key]}</h3>{cards}</div>')
    return f'<div class="columns">{"".join(columns)}</div>'


def earlier_day(day, brief_headlines, today):
    """An earlier day, folded away: tap to see its headlines."""
    items = []
    for key in SECTIONS:
        for h in brief_headlines.get(key, []):
            link = escape(h["link"], quote=True)
            items.append(f'<li><span class="mini-label {key}">{SECTION_NAMES[key]}</span>'
                         f'<a href="{link}" target="_blank" rel="noopener">{escape(h["title"], quote=False)}</a>'
                         f'<span class="muted"> · {escape(h["covered_by"][0])}</span></li>')
    return (f'<details><summary><span>{day_label(day, today)}</span>'
            f'<span class="muted">{day:%d %b}</span></summary><ul>{"".join(items)}</ul></details>')


def phone_preview(brief_headlines, day):
    """A Telegram-style chat showing the brief, so visitors see exactly what they'd get."""
    if brief_headlines:
        sections = {key: [short(h["title"], PREVIEW_TITLE_LENGTH) for h in brief_headlines.get(key, [])[:PREVIEW_STORIES]]
                    for key in SECTIONS}
        when = f"{day:%A, %d %b}"
    else:  # nothing saved yet: show an example
        sections = {"singapore": ["MRT fares to stay unchanged next year", "New BTO launch draws strong demand"],
                    "world": ["Climate talks wrap up with a new funding deal", "Markets steady ahead of rate decision"]}
        when = "today"

    lines = ['<div class="tg-top"><span class="avatar">' + icon(ICONS["sun"], 18) + '</span>'
             '<span><b>TLDR Daily</b><small>bot</small></span></div>',
             '<div class="tg-chat"><div class="bubble">',
             '<p>☀️ <b>Hi there!</b><br>Here’s your TLDR Daily for ' + escape(when) + ".</p>"]
    for key in SECTIONS:
        flag = "🇸🇬" if key == "singapore" else "🌍"
        lines.append(f'<p class="section"><b>{flag} {SECTION_NAMES[key]}</b></p><ol>')
        lines += [f"<li>{escape(title, quote=False)}</li>" for title in sections[key]]
        lines.append("</ol>")
    lines.append('<span class="time">12:00</span></div>')
    lines.append('<div class="tg-buttons"><span>🇸🇬 1</span><span>🇸🇬 2</span><span>🇸🇬 3</span></div>')
    lines.append('<div class="tg-buttons"><span>📖 Pick one to read</span><span>🔖 Save for later</span></div>')
    lines.append("</div>")
    return "\n".join(lines)


def news_section(briefs, today):
    """Today's brief (or the latest one), then the rest of the week folded away."""
    if not briefs:
        return '<p class="muted center">No briefs yet. Check back after 12 PM.</p>'

    parts = []
    latest_day, latest = briefs[0]
    if latest_day != today:
        parts.append(f'<p class="notice">{icon(ICONS["sun"], 18)} Today’s brief arrives at {BRIEF_TIME} '
                     "Singapore time. Here’s the latest one in the meantime.</p>")
    parts.append(f'<h3 class="day-heading">{day_label(latest_day, today)} <span>{latest_day:%d %B %Y}</span></h3>')
    parts.append(brief_columns(latest))

    if len(briefs) > 1:
        parts.append('<h3 class="day-heading earlier">Earlier this week</h3>')
        parts += [earlier_day(day, brief_headlines, today) for day, brief_headlines in briefs[1:]]
    return "\n".join(parts)


def build_page(db, today, bot_username=None):
    """The whole page, as HTML."""
    # The past week's briefs, newest first.
    briefs = []
    if db:
        for offset in range(DAYS_SHOWN):
            day = today - timedelta(days=offset)
            brief_headlines = storage.load_brief(db, day.isoformat())
            if brief_headlines:
                briefs.append((day, brief_headlines))

    latest_day, latest = briefs[0] if briefs else (today, None)

    if bot_username:
        link = telegram_link(bot_username)
        nav_button = f'<a class="button small" href="{link}">{TELEGRAM_ICON} Open in Telegram</a>'
        hero_button = f'<a class="button" href="{link}">{TELEGRAM_ICON} Get it on Telegram</a>'
        footer_button = f'<a class="button" href="{link}">{TELEGRAM_ICON} Start reading, free</a>'
    else:
        nav_button = hero_button = footer_button = ""

    sources = "".join(f'<div class="source"><b>{name}</b><span>{region}</span></div>' for name, region in SOURCES)

    return PAGE.substitute(
        nav_button=nav_button,
        hero_button=hero_button,
        footer_button=footer_button,
        stars=stars_html(),
        preview=phone_preview(latest, latest_day),
        news=news_section(briefs, today),
        sources=sources,
        repo=REPO_URL,
        brief_time=BRIEF_TIME,
        sun_icon=icon(ICONS["sun"], 18),
        github_icon=icon(ICONS["github"], 18),
        book_icon=icon(ICONS["book"]),
        bulb_icon=icon(ICONS["bulb"]),
        bookmark_icon=icon(ICONS["bookmark"]),
        bell_icon=icon(ICONS["bell"]),
        send_icon=icon(ICONS["send"]),
        play_icon=icon(ICONS["play"]),
        big_sun_icon=icon(ICONS["sun"]),
    )


# The page template. $name placeholders are filled in by build_page().
PAGE = Template("""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>TLDR Daily: the news, actually understood</title>
<meta name="description" content="Singapore and world news in two minutes, every day at $brief_time on Telegram, plus a nudge to actually remember it.">
<meta property="og:title" content="TLDR Daily">
<meta property="og:description" content="Singapore and world news in two minutes, every day at $brief_time on Telegram.">
<meta name="theme-color" content="#131936">
<link rel="icon" href="data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'><rect width='100' height='100' rx='24' fill='%23131936'/><circle cx='50' cy='66' r='24' fill='%23f6b93b'/><rect x='0' y='66' width='100' height='34' fill='%23131936'/></svg>">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Newsreader:opsz,wght@6..72,500;6..72,600&family=Plus+Jakarta+Sans:wght@400;500;600;700&display=swap" rel="stylesheet">
<script>document.documentElement.classList.add("js")</script>
<style>
  :root {
    /* Colours */
    --night: #131936; --night-2: #1e2652; --night-card: #232c5e; --on-night: #f6f2ea; --on-night-muted: #c3c7e0;
    --dawn-purple: #4a3a78; --dawn-rose: #d9798a;
    --cream: #fbf5ea; --paper: #fffdf9; --sand: #f2e8d8; --line: #ebe1cf;
    --ink: #1c2035; --muted: #5e6378;
    --amber: #f6b93b; --amber-ink: #2b2006;
    --mint: #dcf2e3; --lavender: #e8e4fb; --peach: #ffe3d3; --sky: #dcebfa;
    /* Type */
    --serif: "Newsreader", Georgia, "Times New Roman", serif;
    --sans: "Plus Jakarta Sans", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    /* Shape */
    --radius: 20px;
    --shadow: 0 1px 2px rgba(28, 32, 53, 0.05), 0 12px 32px -18px rgba(28, 32, 53, 0.25);
  }
  * { box-sizing: border-box; }
  html { scroll-behavior: smooth; }
  body { margin: 0; background: var(--cream); color: var(--ink); font: 16px/1.6 var(--sans); -webkit-font-smoothing: antialiased; }
  a { color: inherit; }
  :focus-visible { outline: 3px solid var(--amber); outline-offset: 3px; border-radius: 8px; }
  .wrap { max-width: 1080px; margin: 0 auto; padding: 0 20px; }
  section { padding: 88px 0; }
  h1, h2 { font-family: var(--serif); font-weight: 600; letter-spacing: -0.015em; text-wrap: balance; }
  h2 { font-size: clamp(2rem, 4.5vw, 2.8rem); line-height: 1.1; margin: 0 0 12px; }
  .eyebrow { font-size: 0.8rem; font-weight: 700; letter-spacing: 0.14em; text-transform: uppercase; color: #a8661a; margin: 0 0 12px; }
  .lead { color: var(--muted); font-size: 1.1rem; max-width: 34em; margin: 0 0 40px; }
  .center { text-align: center; }
  .center .lead { margin-left: auto; margin-right: auto; }
  .muted { color: var(--muted); }

  /* Buttons */
  .button {
    display: inline-flex; align-items: center; gap: 10px; cursor: pointer;
    background: var(--amber); color: var(--amber-ink); text-decoration: none; font-weight: 700;
    padding: 15px 28px; border-radius: 999px; min-height: 48px;
    box-shadow: 0 12px 32px -12px rgba(246, 185, 59, 0.8);
    transition: transform 0.2s ease, box-shadow 0.2s ease;
  }
  .button:hover { transform: translateY(-2px); box-shadow: 0 16px 36px -12px rgba(246, 185, 59, 0.95); }
  .button.small { padding: 9px 18px; min-height: 40px; font-size: 0.9rem; box-shadow: none; }
  .link { display: inline-flex; align-items: center; gap: 8px; font-weight: 600; text-decoration: none; }
  .link:hover { text-decoration: underline; }

  /* ---------- Hero: a sunrise ---------- */
  .hero {
    position: relative; overflow: hidden; isolation: isolate; color: var(--on-night);
    background: linear-gradient(180deg, #0d1230 0%, var(--night) 45%, var(--night-2) 100%);
    min-height: min(100svh, 900px); display: flex; flex-direction: column;
  }
  .sky { position: absolute; inset: 0; z-index: -1; pointer-events: none; }
  /* Dawn: warm colours that fade in over the night sky */
  .dawn {
    position: absolute; inset: 0;
    background: linear-gradient(180deg, rgba(13, 18, 48, 0) 0%, rgba(74, 58, 120, 0.55) 45%, rgba(217, 121, 138, 0.65) 75%, rgba(245, 168, 129, 0.9) 100%);
    animation: dawn 2.8s ease-out 0.2s both;
  }
  .stars i {
    position: absolute; border-radius: 50%; background: #fff;
    animation: twinkle 3s ease-in-out infinite, stars-fade 2.6s ease-in both;
  }
  /* The sun rises from behind the horizon (the curved top of the next section) */
  .sun {
    position: absolute; left: 50%; bottom: -40px; width: 240px; height: 240px; margin-left: -120px; border-radius: 50%;
    background: radial-gradient(circle at 50% 45%, #fff1c9 0%, #ffd56b 35%, #f6a93b 70%, #f08a4b 100%);
    box-shadow: 0 0 80px 30px rgba(246, 185, 59, 0.45), 0 0 220px 90px rgba(245, 140, 90, 0.3);
    animation: rise 2.8s cubic-bezier(0.2, 0.7, 0.2, 1) 0.2s both;
  }
  .horizon { position: absolute; left: 0; right: 0; bottom: -1px; width: 100%; height: 90px; }
  @keyframes dawn { from { opacity: 0; } to { opacity: 1; } }
  @keyframes rise { from { transform: translateY(230px); } to { transform: translateY(0); } }
  @keyframes twinkle { 50% { transform: scale(0.6); } }
  @keyframes stars-fade { from { opacity: 0.9; } to { opacity: 0.2; } }

  /* width: 100% because the hero is a flex column, which would otherwise shrink these to fit their content */
  .nav { display: flex; align-items: center; justify-content: space-between; gap: 16px; padding-top: 22px; padding-bottom: 22px; width: 100%; }
  .brand { display: inline-flex; align-items: center; gap: 10px; font-weight: 700; text-decoration: none; font-size: 1.05rem; }
  .brand .mark { display: inline-flex; width: 36px; height: 36px; border-radius: 11px; align-items: center; justify-content: center; background: rgba(255, 255, 255, 0.08); border: 1px solid rgba(255, 255, 255, 0.14); color: var(--amber); }
  .nav-links { display: flex; align-items: center; gap: 22px; }
  .nav-links .link { color: var(--on-night-muted); }

  .hero-content { flex: 1; width: 100%; display: flex; flex-direction: column; align-items: center; justify-content: center; text-align: center; padding-top: 24px; padding-bottom: 250px; }
  .pill { display: inline-flex; align-items: center; gap: 8px; padding: 7px 14px; border-radius: 999px; background: rgba(255, 255, 255, 0.08); border: 1px solid rgba(255, 255, 255, 0.14); font-size: 0.85rem; color: var(--on-night-muted); margin-bottom: 22px; }
  .pill svg { color: var(--amber); }
  .hero h1 { font-size: clamp(2.7rem, 7.5vw, 5rem); line-height: 1.02; margin: 0 0 20px; max-width: 13em; }
  .hero h1 em { color: var(--amber); font-style: italic; }
  .hero .lead { color: var(--on-night-muted); font-size: clamp(1.05rem, 2.2vw, 1.2rem); margin: 0 auto 32px; }
  .fine { font-size: 0.85rem; color: var(--on-night-muted); margin: 16px 0 0; }

  /* The hero's text fades up once the light arrives */
  .hero-content > * { animation: fade-up 0.9s ease-out both; }
  .hero-content > :nth-child(1) { animation-delay: 0.9s; }
  .hero-content > :nth-child(2) { animation-delay: 1.05s; }
  .hero-content > :nth-child(3) { animation-delay: 1.2s; }
  .hero-content > :nth-child(4) { animation-delay: 1.35s; }
  .hero-content > :nth-child(5) { animation-delay: 1.5s; }
  @keyframes fade-up { from { opacity: 0; transform: translateY(16px); } to { opacity: 1; transform: none; } }

  /* ---------- The problem, and the phone ---------- */
  .why { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 400px); gap: 64px; align-items: center; }
  .why h2 em { font-style: italic; color: #a8661a; }
  .features { list-style: none; padding: 0; margin: 0; display: grid; gap: 14px; }
  .feature { display: grid; grid-template-columns: auto 1fr; gap: 16px; align-items: start; background: var(--paper); border: 1px solid var(--line); border-radius: var(--radius); padding: 18px 20px; box-shadow: var(--shadow); }
  .feature .ic { display: inline-flex; width: 44px; height: 44px; border-radius: 14px; align-items: center; justify-content: center; color: var(--ink); }
  .feature h3 { margin: 0 0 2px; font-size: 1.02rem; }
  .feature p { margin: 0; color: var(--muted); font-size: 0.95rem; }
  .peach-bg { background: var(--peach); } .lavender-bg { background: var(--lavender); }
  .mint-bg { background: var(--mint); } .sky-bg { background: var(--sky); }

  .phone { background: #fff; border-radius: 40px; padding: 10px; box-shadow: 0 40px 80px -40px rgba(28, 32, 53, 0.55), 0 0 0 1px var(--line); transform: rotate(1.5deg); }
  .tg-top { display: flex; align-items: center; gap: 10px; padding: 12px 14px; border-radius: 30px 30px 0 0; background: #f7f7f5; border-bottom: 1px solid #ecece8; }
  .tg-top .avatar { display: inline-flex; width: 36px; height: 36px; border-radius: 50%; align-items: center; justify-content: center; background: var(--night); color: var(--amber); }
  .tg-top b { display: block; font-size: 0.95rem; line-height: 1.2; }
  .tg-top small { color: #7b8079; font-size: 0.78rem; }
  .tg-chat { padding: 16px 12px 14px; border-radius: 0 0 30px 30px; background: #cfe0bf radial-gradient(rgba(255, 255, 255, 0.35) 1px, transparent 1px) 0 0 / 14px 14px; }
  .bubble { position: relative; background: #fff; border-radius: 16px 16px 16px 4px; padding: 14px 16px 24px; font-size: 0.88rem; line-height: 1.45; box-shadow: 0 1px 2px rgba(0, 0, 0, 0.08); }
  .bubble p { margin: 0 0 6px; }
  .bubble .section { margin: 12px 0 4px; }
  .bubble ol { margin: 0; padding-left: 20px; }
  .bubble li { margin-bottom: 4px; }
  .bubble .time { position: absolute; right: 12px; bottom: 6px; font-size: 0.7rem; color: #858b84; }
  .tg-buttons { display: flex; gap: 4px; margin-top: 4px; }
  .tg-buttons span { flex: 1; text-align: center; font-size: 0.76rem; font-weight: 600; color: #fff; background: rgba(52, 80, 44, 0.62); border-radius: 9px; padding: 8px 4px; }

  /* ---------- How it works ---------- */
  .dark { background: var(--night); color: var(--on-night); }
  .dark .lead { color: var(--on-night-muted); }
  .dark .eyebrow { color: var(--amber); }
  .steps { list-style: none; padding: 0; margin: 0; display: grid; grid-template-columns: repeat(3, 1fr); gap: 16px; counter-reset: step; }
  .step { position: relative; background: var(--night-card); border: 1px solid rgba(255, 255, 255, 0.07); border-radius: var(--radius); padding: 28px 24px; }
  .step .ic { display: inline-flex; width: 48px; height: 48px; border-radius: 14px; align-items: center; justify-content: center; background: rgba(246, 185, 59, 0.14); color: var(--amber); margin-bottom: 18px; }
  .step::before { counter-increment: step; content: "0" counter(step); position: absolute; top: 24px; right: 24px; font-family: var(--serif); font-size: 1.6rem; color: rgba(255, 255, 255, 0.18); }
  .step h3 { margin: 0 0 4px; font-size: 1.1rem; }
  .step p { margin: 0; color: var(--on-night-muted); }

  /* ---------- This week's news ---------- */
  .news { background: var(--paper); }
  .notice { display: flex; align-items: center; justify-content: center; gap: 8px; background: var(--sand); border-radius: 14px; padding: 12px 16px; text-align: center; }
  .day-heading { font-family: var(--serif); font-size: 1.6rem; font-weight: 600; margin: 32px 0 18px; }
  .day-heading span { font-family: var(--sans); color: var(--muted); font-weight: 500; font-size: 0.95rem; margin-left: 8px; }
  .day-heading.earlier { margin-top: 56px; }
  .columns { display: grid; grid-template-columns: 1fr 1fr; gap: 28px; }
  .column { min-width: 0; }
  .label { display: inline-flex; align-items: center; gap: 8px; font-size: 0.8rem; text-transform: uppercase; letter-spacing: 0.12em; color: var(--muted); margin: 0 0 14px; }
  .label::before { content: ""; width: 8px; height: 8px; border-radius: 50%; background: #e2725b; }
  .label.world::before { background: #4f7cc9; }
  .story { background: #fff; border: 1px solid var(--line); border-radius: 18px; padding: 20px; margin-bottom: 14px; box-shadow: var(--shadow); transition: transform 0.2s ease, box-shadow 0.2s ease; }
  .story:hover { transform: translateY(-3px); box-shadow: 0 2px 4px rgba(28, 32, 53, 0.05), 0 18px 40px -20px rgba(28, 32, 53, 0.35); }
  .story h4 { margin: 0 0 8px; font-family: var(--serif); font-size: 1.22rem; font-weight: 600; line-height: 1.3; overflow-wrap: anywhere; }
  .story h4 a { text-decoration: none; }
  .story h4 a:hover { text-decoration: underline; text-decoration-color: var(--amber); text-decoration-thickness: 2px; text-underline-offset: 3px; }
  .story p { margin: 0 0 12px; color: var(--muted); font-size: 0.95rem; overflow-wrap: anywhere; }
  .outlets, .thread { font-size: 0.82rem; color: var(--muted); }
  .outlets { font-weight: 600; }
  .thread { margin-top: 10px; padding-top: 10px; border-top: 1px dashed var(--line); overflow-wrap: anywhere; }
  .chips { margin-bottom: 10px; }
  .chip { display: inline-block; border-radius: 999px; padding: 3px 10px; font-size: 0.76rem; font-weight: 600; margin: 0 6px 4px 0; }
  .chip.mint { background: var(--mint); } .chip.lavender { background: var(--lavender); }
  .chip.peach { background: var(--peach); } .chip.sky { background: var(--sky); } .chip.sand { background: var(--sand); }
  details { background: #fff; border: 1px solid var(--line); border-radius: 16px; margin-bottom: 10px; }
  summary { display: flex; align-items: center; gap: 12px; padding: 16px 20px; cursor: pointer; font-weight: 700; list-style: none; min-height: 48px; }
  summary::-webkit-details-marker { display: none; }
  summary span.muted { font-weight: 500; margin-left: auto; }
  summary::after { content: "+"; color: var(--muted); font-weight: 500; }
  details[open] summary::after { content: "−"; }
  details ul { margin: 0; padding: 0 20px 16px; list-style: none; }
  details li { padding: 10px 0; border-top: 1px solid var(--line); font-size: 0.95rem; }
  details li a { text-decoration: none; font-weight: 600; }
  details li a:hover { text-decoration: underline; }
  .mini-label { display: inline-block; font-size: 0.7rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.08em; color: var(--muted); margin-right: 10px; }

  /* ---------- Sources ---------- */
  .sources { display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; }
  .source { background: var(--paper); border: 1px solid var(--line); border-radius: 16px; padding: 22px; text-align: center; }
  .source b { display: block; font-family: var(--serif); font-size: 1.15rem; font-weight: 600; }
  .source span { font-size: 0.85rem; color: var(--muted); }

  /* ---------- Closing call to action: back to dusk ---------- */
  .closing { text-align: center; color: var(--on-night); background: linear-gradient(180deg, var(--night) 0%, var(--dawn-purple) 60%, var(--dawn-rose) 100%); }
  .closing h2 { color: var(--on-night); }
  .closing .lead { color: var(--on-night-muted); margin-left: auto; margin-right: auto; }
  .closing .made { margin-top: 56px; font-size: 0.88rem; color: rgba(255, 255, 255, 0.88); line-height: 1.8; }
  .closing .made a { color: #fff; }

  /* ---------- Gentle reveal as you scroll (only when JavaScript is on) ---------- */
  .js .reveal { opacity: 0; transform: translateY(22px); transition: opacity 0.7s ease, transform 0.7s ease; }
  .js .reveal.in { opacity: 1; transform: none; }

  /* ---------- Phones and tablets ---------- */
  @media (max-width: 860px) {
    section { padding: 64px 0; }
    .why { grid-template-columns: 1fr; gap: 40px; }
    .phone { max-width: 380px; margin: 0 auto; width: 100%; transform: none; }
    .steps { grid-template-columns: 1fr; gap: 10px; }
    /* On phones, put each step's icon beside its text so the list stays short. */
    .step { display: grid; grid-template-columns: auto 1fr; column-gap: 16px; align-items: center; padding: 18px 20px; }
    .step .ic { grid-row: span 2; margin: 0; }
    .step::before { top: 50%; transform: translateY(-50%); }
    .sources { grid-template-columns: 1fr 1fr; }
    .columns { grid-template-columns: 1fr; gap: 8px; }
    .nav-links .link { display: none; }
  }
  @media (max-width: 480px) {
    .sun { width: 190px; height: 190px; margin-left: -95px; }
    .sun { bottom: -30px; }
    .hero-content { padding-bottom: 200px; }
    .nav .button.small { padding: 8px 14px; }
  }

  /* People who've asked their device to reduce motion: no movement, just the final picture. */
  @media (prefers-reduced-motion: reduce) {
    html { scroll-behavior: auto; }
    .dawn, .sun, .stars i, .hero-content > * { animation: none; }
    .stars i { opacity: 0.2; }
    .js .reveal { opacity: 1; transform: none; transition: none; }
    .story, .button { transition: none; }
  }
</style>
</head>
<body id="top">

<header class="hero">
  <div class="sky" aria-hidden="true">
    <div class="stars">$stars</div>
    <div class="dawn"></div>
    <div class="sun"></div>
  </div>
  <svg class="horizon" aria-hidden="true" viewBox="0 0 1440 90" preserveAspectRatio="none"><path d="M0,90 L0,55 C320,8 1120,8 1440,55 L1440,90 Z" fill="#fbf5ea"/></svg>

  <nav class="nav wrap" aria-label="Main">
    <a class="brand" href="#top"><span class="mark">$sun_icon</span> TLDR Daily</a>
    <div class="nav-links">
      <a class="link" href="#news">This week</a>
      <a class="link" href="$repo" target="_blank" rel="noopener">$github_icon GitHub</a>
      $nav_button
    </div>
  </nav>

  <div class="hero-content wrap">
    <span class="pill">$sun_icon Every day at $brief_time · Singapore time</span>
    <h1>The news, <em>actually</em> understood.</h1>
    <p class="lead">Three Singapore stories and three from the world, in your Telegram in two minutes. Then a gentle nudge to make them stick.</p>
    <div>$hero_button</div>
    <p class="fine">Free · no sign-up · send /stop anytime</p>
  </div>
</header>

<main>
<section>
  <div class="wrap why">
    <div class="reveal">
      <p class="eyebrow">Why TLDR Daily</p>
      <h2>You read the headline. <em>A day later, it’s gone.</em></h2>
      <p class="lead">Skimming feels like keeping up, but it doesn’t stick. TLDR Daily keeps the news short, then helps you remember it.</p>
      <ul class="features">
        <li class="feature"><span class="ic peach-bg">$book_icon</span><div><h3>Tell me more</h3><p>Tap any story for its key paragraphs, right in the chat.</p></div></li>
        <li class="feature"><span class="ic lavender-bg">$bulb_icon</span><div><h3>Quick recall</h3><p>Put yesterday’s big story in your own words, then see what really happened.</p></div></li>
        <li class="feature"><span class="ic mint-bg">$bookmark_icon</span><div><h3>Save for later</h3><p>Build a reading list with one tap, and tick stories off.</p></div></li>
        <li class="feature"><span class="ic sky-bg">$bell_icon</span><div><h3>Follow topics</h3><p>Send /follow Nvidia and never miss a story about it.</p></div></li>
      </ul>
    </div>
    <div class="phone reveal" role="img" aria-label="Example of a TLDR Daily message in Telegram">
      $preview
    </div>
  </div>
</section>

<section class="dark">
  <div class="wrap">
    <div class="center reveal">
      <p class="eyebrow">How it works</p>
      <h2>Thirty seconds to set up.</h2>
      <p class="lead">Nothing to install, no account, no password.</p>
    </div>
    <ol class="steps reveal">
      <li class="step"><span class="ic">$send_icon</span><h3>Tap the button</h3><p>It opens TLDR Daily in Telegram.</p></li>
      <li class="step"><span class="ic">$play_icon</span><h3>Press Start</h3><p>That’s the whole setup.</p></li>
      <li class="step"><span class="ic">$big_sun_icon</span><h3>Read at $brief_time</h3><p>Your brief arrives every day at noon.</p></li>
    </ol>
  </div>
</section>

<section class="news" id="news">
  <div class="wrap">
    <div class="center reveal">
      <p class="eyebrow">Live from the bot</p>
      <h2>This week’s news</h2>
      <p class="lead">The same stories subscribers got, linking to the original articles.</p>
    </div>
    <div class="reveal">
    $news
    </div>
  </div>
</section>

<section>
  <div class="wrap">
    <div class="center reveal">
      <p class="eyebrow">Sources</p>
      <h2>Where the news comes from</h2>
      <p class="lead">Trusted outlets, read straight from their public feeds. 🔥 means several of them covered a story. 🔒 means it usually needs a subscription.</p>
    </div>
    <div class="sources reveal">$sources</div>
  </div>
</section>
</main>

<footer class="closing">
  <section>
    <div class="wrap">
      <h2>Two minutes a day. Actually informed.</h2>
      <p class="lead">Free, every day at $brief_time.</p>
      $footer_button
      <p class="made">
        Headlines and summaries belong to their publishers. Every story links to the original article.<br>
        Built with Python, GitHub Actions, Vercel and Upstash · <a href="$repo" target="_blank" rel="noopener">Source on GitHub</a>
      </p>
    </div>
  </section>
</footer>

<script>
  // Fade sections in as they scroll into view. Without JavaScript, everything simply shows.
  (function () {
    var items = document.querySelectorAll(".reveal");
    if (!("IntersectionObserver" in window)) { items.forEach(function (el) { el.classList.add("in"); }); return; }
    var observer = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (entry.isIntersecting) { entry.target.classList.add("in"); observer.unobserve(entry.target); }
      });
    }, { threshold: 0.12 });
    items.forEach(function (el) { observer.observe(el); });
  })();
</script>
</body>
</html>
""")
