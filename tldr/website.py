"""
The website at dailytldr.vercel.app.

A landing page (what the bot does, how to get it) built around real data: the
phone preview shows the latest actual brief, and below it are today's stories
and the past week's, all read from the briefs the daily job saves in the database.

It shows only headlines, one-line summaries and links to the original articles -
never the articles' paragraphs, which belong to the outlets that wrote them.

build_page() returns the whole page as one string of HTML. The styling is
built in, so the only other thing the page loads is its font.
"""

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

# Where the news comes from, for the "sources" section.
SOURCES = [
    ("CNA", "Singapore"),
    ("The Straits Times", "Singapore"),
    ("BBC News", "World"),
    ("The Guardian", "World"),
]

# Each tag gets its own pastel colour (a CSS class, defined in the page's styles).
TAG_COLOURS = {"💰": "mint", "🌐": "lavender", "🇸🇬": "peach", "🎓": "sky"}

TELEGRAM_ICON = ('<svg aria-hidden="true" viewBox="0 0 24 24" width="18" height="18"><path fill="currentColor" '
                 'd="M21.4 3.6 2.9 10.7c-1.2.5-1.2 2.2.1 2.6l4.6 1.5 1.8 5.4c.3 1 1.6 1.2 2.3.4l2.5-2.8 '
                 '4.7 3.4c.9.6 2.1.2 2.3-.9l3-14.5c.3-1.4-1-2.5-2.3-2.2zM9.6 14.6l8.3-7.4-6.9 8.7-.3 3.3z"/></svg>')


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


# --- Pieces of the page ---------------------------------------------------------------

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

    fire = '<span title="Covered by multiple outlets">🔥</span> ' if len(headline["covered_by"]) > 1 else ""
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
    for key, (heading, _) in SECTIONS.items():
        cards = "\n".join(story_card(h) for h in brief_headlines.get(key, [])) or '<p class="muted">No stories.</p>'
        columns.append(f'<div class="column"><h3>{heading}</h3>{cards}</div>')
    return f'<div class="columns">{"".join(columns)}</div>'


def earlier_day(day, brief_headlines, today):
    """An earlier day, folded away: tap to see its headlines."""
    items = []
    for key, (heading, _) in SECTIONS.items():
        for h in brief_headlines.get(key, []):
            link = escape(h["link"], quote=True)
            items.append(f'<li><span class="flag">{heading.split()[0]}</span>'
                         f'<a href="{link}" target="_blank" rel="noopener">{escape(h["title"], quote=False)}</a>'
                         f'<span class="muted"> · {escape(h["covered_by"][0])}</span></li>')
    return (f'<details><summary><span>{day_label(day, today)}</span>'
            f'<span class="muted">{day:%d %b}</span></summary><ul>{"".join(items)}</ul></details>')


def phone_preview(brief_headlines, day):
    """A Telegram-style chat bubble showing the brief, so visitors see what they'd get."""
    if brief_headlines:
        sections = {key: [short(h["title"], PREVIEW_TITLE_LENGTH) for h in brief_headlines.get(key, [])[:PREVIEW_STORIES]]
                    for key in SECTIONS}
        when = f"{day:%A, %d %b}"
    else:  # nothing saved yet: show an example
        sections = {"singapore": ["MRT fares to stay unchanged next year", "New BTO launch draws strong demand"],
                    "world": ["Climate talks wrap up with a new funding deal", "Markets steady ahead of rate decision"]}
        when = "today"

    lines = ['<div class="bubble">',
             '<p class="hello">☀️ <b>Hi there!</b><br>Here’s your TLDR Daily for ' + escape(when) + ".</p>"]
    for key, (heading, _) in SECTIONS.items():
        lines.append(f"<p class=\"section\"><b>{heading}</b></p><ol>")
        lines += [f"<li>{escape(title, quote=False)}</li>" for title in sections[key]]
        lines.append("</ol>")
    lines.append('<span class="time">12:00</span></div>')
    lines.append('<div class="tg-buttons"><span>🇸🇬 1</span><span>🇸🇬 2</span><span>🇸🇬 3</span></div>')
    lines.append('<div class="tg-buttons"><span>📖 Pick one to read</span><span>🔖 Save for later</span></div>')
    return "\n".join(lines)


def news_section(briefs, today):
    """Today's brief (or the latest one), then the rest of the week folded away."""
    if not briefs:
        return '<p class="muted center">No briefs yet. Check back after 12 PM.</p>'

    parts = []
    latest_day, latest = briefs[0]
    if latest_day != today:
        parts.append(f'<p class="notice">☀️ Today’s brief arrives at {BRIEF_TIME} Singapore time. '
                     "Here’s the latest one in the meantime.</p>")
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
        hero_button = f'<a class="button" href="{telegram_link(bot_username)}">{TELEGRAM_ICON} Open in Telegram</a>'
        footer_button = f'<a class="button" href="{telegram_link(bot_username)}">{TELEGRAM_ICON} Get TLDR Daily on Telegram</a>'
    else:
        hero_button = footer_button = ""

    sources = "".join(f'<div class="source"><b>{name}</b><span>{region}</span></div>' for name, region in SOURCES)

    return PAGE.substitute(
        hero_button=hero_button,
        footer_button=footer_button,
        preview=phone_preview(latest, latest_day),
        news=news_section(briefs, today),
        sources=sources,
        repo=REPO_URL,
        brief_time=BRIEF_TIME,
    )


# The page template. $name placeholders are filled in by build_page().
PAGE = Template("""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>TLDR Daily</title>
<meta name="description" content="Singapore and world news in two minutes, every day at $brief_time, on Telegram.">
<meta property="og:title" content="TLDR Daily">
<meta property="og:description" content="Singapore and world news in two minutes, every day at $brief_time, on Telegram.">
<meta name="theme-color" content="#161d3b">
<link rel="icon" href="data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'><circle cx='50' cy='62' r='26' fill='%23f6b93b'/><rect x='10' y='62' width='80' height='30' fill='%23161d3b'/></svg>">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap" rel="stylesheet">
<style>
  :root {
    --navy: #161d3b; --navy-2: #232c5c; --navy-card: #252f62; --on-navy: #f4f1ea; --on-navy-muted: #b8bdd6;
    --cream: #fbf5ea; --paper: #fffdf9; --sand: #f1e7d6; --line: #ece2d0;
    --ink: #1d2136; --muted: #6a6f82;
    --amber: #f6b93b; --amber-ink: #2b2006;
    --mint: #dcf2e3; --lavender: #e8e4fb; --peach: #ffe3d3; --sky: #dcebfa;
    --chat: #d5e3c5;
  }
  * { box-sizing: border-box; }
  html { scroll-behavior: smooth; }
  body {
    margin: 0; background: var(--cream); color: var(--ink);
    font: 16px/1.6 "Plus Jakarta Sans", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    -webkit-font-smoothing: antialiased;
  }
  a { color: inherit; }
  .wrap { max-width: 1040px; margin: 0 auto; padding: 0 16px; }
  section { padding: 72px 0; }
  h2 { font-size: clamp(1.6rem, 4vw, 2.1rem); letter-spacing: -0.02em; margin: 0 0 8px; text-align: center; }
  .sub { text-align: center; color: var(--muted); margin: 0 auto 40px; max-width: 34em; }
  .muted { color: var(--muted); }
  .center { text-align: center; }

  /* Buttons */
  .button {
    display: inline-flex; align-items: center; gap: 10px;
    background: var(--amber); color: var(--amber-ink); text-decoration: none; font-weight: 700;
    padding: 14px 26px; border-radius: 999px;
    box-shadow: 0 10px 30px -10px rgba(246, 185, 59, 0.7);
    transition: transform 0.15s ease, box-shadow 0.15s ease;
  }
  .button:hover { transform: translateY(-2px); box-shadow: 0 14px 34px -10px rgba(246, 185, 59, 0.85); }

  /* Hero: navy night sky with a sunrise glow at the bottom */
  .hero {
    position: relative; overflow: hidden; isolation: isolate; text-align: center; color: var(--on-navy);
    background: linear-gradient(180deg, var(--navy) 0%, var(--navy-2) 100%);
    padding: 72px 0 96px;
  }
  .hero .wrap { position: relative; z-index: 1; }

  /* The sunrise: a sun that rises from below the bottom edge, and a glow that warms up.
     Both sit behind the hero's content and don't block anything. */
  .horizon, .sun { position: absolute; left: 50%; pointer-events: none; z-index: 0; }
  .horizon {
    bottom: -30%; width: 140%; height: 90%; transform: translateX(-50%);
    background: radial-gradient(ellipse 50% 50% at 50% 50%, rgba(246, 185, 59, 0.38), transparent 70%);
    animation: warm-up 2s ease-out both;
  }
  .sun {
    bottom: -150px; width: 300px; height: 300px; margin-left: -150px; border-radius: 50%;
    background: radial-gradient(circle, #ffcf5c 0%, #f6a93b 40%, rgba(246, 169, 59, 0) 70%);
    opacity: 0.8;
    animation: rise 1.6s cubic-bezier(0.2, 0.7, 0.2, 1) both;
  }
  @keyframes rise { from { transform: translateY(140px) scale(0.8); opacity: 0; } to { transform: none; opacity: 0.8; } }
  @keyframes warm-up { from { opacity: 0; } to { opacity: 1; } }

  /* The hero's content fades up, one piece after another. */
  .hero .wrap > * { animation: fade-up 0.7s ease-out both; }
  .hero .wrap > :nth-child(1) { animation-delay: 0.15s; }
  .hero .wrap > :nth-child(2) { animation-delay: 0.3s; }
  .hero .wrap > :nth-child(3) { animation-delay: 0.45s; }
  .hero .wrap > :nth-child(4) { animation-delay: 0.6s; }
  .hero .wrap > :nth-child(5) { animation-delay: 0.75s; }
  @keyframes fade-up { from { opacity: 0; transform: translateY(14px); } to { opacity: 1; transform: none; } }

  /* People who've asked their device to reduce motion get the still version. */
  @media (prefers-reduced-motion: reduce) {
    .horizon, .sun, .hero .wrap > * { animation: none; }
  }
  .logo {
    display: inline-flex; flex-direction: column; align-items: center; justify-content: center;
    width: 88px; height: 88px; border-radius: 24px; margin-bottom: 24px;
    background: rgba(255, 255, 255, 0.06); border: 1px solid rgba(255, 255, 255, 0.12);
    line-height: 1; font-weight: 800;
  }
  .logo small { font-size: 0.75rem; color: var(--amber); font-weight: 600; }
  .logo b { font-size: 1.35rem; letter-spacing: 0.02em; }
  .logo svg { margin-top: 4px; }
  .hero h1 { font-size: clamp(2.6rem, 8vw, 4rem); line-height: 1.05; margin: 0 0 16px; letter-spacing: -0.03em; }
  .hero h1 span { color: var(--amber); }
  .lede { font-size: 1.15rem; color: var(--on-navy-muted); max-width: 30em; margin: 0 auto 32px; }
  .fine { font-size: 0.85rem; color: var(--on-navy-muted); margin: 16px 0 0; opacity: 0.85; }

  /* What you get: the phone preview and the feature cards */
  .get { display: grid; grid-template-columns: minmax(0, 380px) minmax(0, 1fr); gap: 48px; align-items: center; }
  .phone {
    background: var(--chat); border-radius: 32px; padding: 20px 16px;
    border: 8px solid #fff; box-shadow: 0 30px 60px -30px rgba(29, 33, 54, 0.45);
  }
  .bubble {
    position: relative; background: #fff; border-radius: 16px 16px 16px 4px;
    padding: 14px 16px 22px; font-size: 0.9rem; line-height: 1.45;
    box-shadow: 0 1px 2px rgba(0, 0, 0, 0.08);
  }
  .bubble p { margin: 0 0 8px; }
  .bubble .section { margin: 12px 0 4px; }
  .bubble ol { margin: 0; padding-left: 20px; }
  .bubble li { margin-bottom: 4px; }
  .bubble .time { position: absolute; right: 12px; bottom: 6px; font-size: 0.7rem; color: #9aa09a; }
  .tg-buttons { display: flex; gap: 4px; margin-top: 4px; }
  .tg-buttons span {
    flex: 1; text-align: center; font-size: 0.78rem; font-weight: 600; color: #fff;
    background: rgba(70, 105, 60, 0.45); border-radius: 8px; padding: 7px 4px;
  }
  .features { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
  .feature { border-radius: 20px; padding: 22px; }
  .feature .icon { font-size: 1.6rem; }
  .feature h3 { margin: 8px 0 4px; font-size: 1.05rem; }
  .feature p { margin: 0; color: #4d5266; font-size: 0.95rem; }
  .peach-bg { background: var(--peach); } .lavender-bg { background: var(--lavender); }
  .mint-bg { background: var(--mint); } .sky-bg { background: var(--sky); }

  /* How it works */
  .dark { background: var(--navy); color: var(--on-navy); }
  .dark .sub { color: var(--on-navy-muted); }
  .steps { display: grid; grid-template-columns: repeat(3, 1fr); gap: 16px; }
  .step { background: var(--navy-card); border-radius: 20px; padding: 28px 20px; text-align: center; }
  .step .num {
    display: inline-flex; align-items: center; justify-content: center; width: 40px; height: 40px;
    border-radius: 50%; background: var(--amber); color: var(--amber-ink); font-weight: 800; margin-bottom: 12px;
  }
  .step h3 { margin: 0 0 4px; font-size: 1.05rem; }
  .step p { margin: 0; color: var(--on-navy-muted); font-size: 0.92rem; }

  /* Today's news */
  .news { background: var(--paper); }
  .notice { background: var(--sand); border-radius: 14px; padding: 12px 16px; text-align: center; }
  .day-heading { font-size: 1.3rem; margin: 32px 0 16px; }
  .day-heading span { color: var(--muted); font-weight: 500; font-size: 1rem; margin-left: 8px; }
  .day-heading.earlier { margin-top: 48px; }
  .columns { display: grid; grid-template-columns: 1fr 1fr; gap: 24px; }
  .column { min-width: 0; }
  .column h3 { font-size: 0.85rem; text-transform: uppercase; letter-spacing: 0.08em; color: var(--muted); margin: 0 0 12px; }
  .story {
    background: #fff; border: 1px solid var(--line); border-radius: 18px; padding: 18px; margin-bottom: 12px;
    box-shadow: 0 1px 2px rgba(29, 33, 54, 0.04);
    transition: transform 0.15s ease, box-shadow 0.15s ease;
  }
  .story:hover { transform: translateY(-2px); box-shadow: 0 12px 28px -16px rgba(29, 33, 54, 0.3); }
  .story h4 { margin: 0 0 6px; font-size: 1.02rem; line-height: 1.4; overflow-wrap: anywhere; }
  .story h4 a { text-decoration: none; }
  .story h4 a:hover { text-decoration: underline; text-decoration-color: var(--amber); text-decoration-thickness: 2px; }
  .story p { margin: 0 0 10px; color: var(--muted); font-size: 0.94rem; overflow-wrap: anywhere; }
  .outlets, .thread { font-size: 0.82rem; color: var(--muted); }
  .outlets { font-weight: 600; }
  .thread { margin-top: 8px; padding-top: 8px; border-top: 1px dashed var(--line); overflow-wrap: anywhere; }
  .chips { margin-bottom: 10px; }
  .chip { display: inline-block; border-radius: 999px; padding: 3px 10px; font-size: 0.76rem; font-weight: 600; margin: 0 6px 4px 0; }
  .chip.mint { background: var(--mint); } .chip.lavender { background: var(--lavender); }
  .chip.peach { background: var(--peach); } .chip.sky { background: var(--sky); } .chip.sand { background: var(--sand); }
  details { background: #fff; border: 1px solid var(--line); border-radius: 16px; margin-bottom: 10px; }
  summary {
    display: flex; justify-content: space-between; padding: 16px 18px; cursor: pointer;
    font-weight: 700; list-style: none;
  }
  summary::-webkit-details-marker { display: none; }
  summary::after { content: "+"; color: var(--muted); font-weight: 500; margin-left: 12px; }
  details[open] summary::after { content: "−"; }
  summary span.muted { font-weight: 500; margin-left: auto; }
  details ul { margin: 0; padding: 0 18px 16px; list-style: none; }
  details li { padding: 8px 0; border-top: 1px solid var(--line); font-size: 0.94rem; }
  details li a { text-decoration: none; font-weight: 600; }
  details li a:hover { text-decoration: underline; }
  .flag { margin-right: 8px; }

  /* Sources */
  .sources { display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; }
  .source { background: #fff; border: 1px solid var(--line); border-radius: 16px; padding: 20px; text-align: center; }
  .source b { display: block; }
  .source span { font-size: 0.85rem; color: var(--muted); }

  /* Footer */
  footer { text-align: center; padding: 72px 0 40px; }
  footer h2 { color: var(--on-navy); }
  footer .made { margin-top: 48px; font-size: 0.85rem; color: var(--on-navy-muted); line-height: 1.7; }
  footer .made a { color: var(--amber); }

  /* Phones and small tablets */
  @media (max-width: 820px) {
    section { padding: 56px 0; }
    .get { grid-template-columns: 1fr; gap: 32px; }
    .phone { max-width: 380px; margin: 0 auto; width: 100%; }
    .steps { grid-template-columns: 1fr; gap: 10px; }
    /* On phones, put each step's number beside its text so the list stays short. */
    .step { display: grid; grid-template-columns: auto 1fr; column-gap: 16px; align-items: center; text-align: left; padding: 18px; }
    .step .num { grid-row: span 2; margin: 0; }
    .sources { grid-template-columns: 1fr 1fr; }
    .columns { grid-template-columns: 1fr; }
  }
  @media (max-width: 480px) {
    .features { grid-template-columns: 1fr; gap: 10px; }
    /* Icon beside the text, so the four cards don't take a whole screen each. */
    .feature { display: grid; grid-template-columns: auto 1fr; column-gap: 14px; padding: 16px 18px; }
    .feature .icon { grid-row: span 2; font-size: 1.5rem; }
    .feature h3 { margin: 0 0 2px; }
  }
</style>
</head>
<body>

<header class="hero">
  <div class="horizon" aria-hidden="true"></div>
  <div class="sun" aria-hidden="true"></div>
  <div class="wrap">
    <div class="logo" aria-hidden="true">
      <small>daily</small><b>TLDR</b>
      <svg width="34" height="12" viewBox="0 0 34 12"><path d="M3 12a14 14 0 0 1 28 0" fill="#f6b93b"/></svg>
    </div>
    <h1>TLDR <span>Daily</span></h1>
    <p class="lede">Singapore + world news in 2 minutes. Lands in your Telegram every day at $brief_time. No doomscrolling.</p>
    <div class="cta">$hero_button</div>
    <p class="fine">Free · no sign-up · unsubscribe anytime with /stop</p>
  </div>
</header>

<section>
  <div class="wrap">
    <h2>What you get</h2>
    <p class="sub">Six stories a day, and help actually remembering them.</p>
    <div class="get">
      <div class="phone">
        $preview
      </div>
      <div class="features">
        <div class="feature peach-bg"><div class="icon">📰</div><h3>Tell me more</h3><p>Tap any story for the key paragraphs, right in the chat.</p></div>
        <div class="feature lavender-bg"><div class="icon">🧠</div><h3>Quick recall</h3><p>Put yesterday's big story in your own words. It sticks better.</p></div>
        <div class="feature mint-bg"><div class="icon">🔖</div><h3>Save for later</h3><p>Build a reading list with one tap, and tick stories off.</p></div>
        <div class="feature sky-bg"><div class="icon">📌</div><h3>Follow topics</h3><p>Send /follow Nvidia and never miss a story about it.</p></div>
      </div>
    </div>
  </div>
</section>

<section class="dark">
  <div class="wrap">
    <h2>How it works</h2>
    <p class="sub">Thirty seconds to set up. Nothing to install.</p>
    <div class="steps">
      <div class="step"><div class="num">1</div><h3>Tap the button</h3><p>Opens TLDR Daily in Telegram.</p></div>
      <div class="step"><div class="num">2</div><h3>Press Start</h3><p>That's the whole setup.</p></div>
      <div class="step"><div class="num">3</div><h3>Read at $brief_time</h3><p>Your brief arrives every day at noon.</p></div>
    </div>
  </div>
</section>

<section class="news" id="news">
  <div class="wrap">
    <h2>This week’s news</h2>
    <p class="sub">The same stories subscribers got, linking to the original articles.</p>
    $news
  </div>
</section>

<section>
  <div class="wrap">
    <h2>Where the news comes from</h2>
    <p class="sub">Trusted outlets, read straight from their public feeds. 🔥 = covered by several of them.</p>
    <div class="sources">$sources</div>
  </div>
</section>

<footer class="dark">
  <div class="wrap">
    <h2>Stay informed without the scroll</h2>
    <p class="sub">Free, every day at $brief_time.</p>
    $footer_button
    <p class="made">
      Headlines and summaries belong to their publishers. Every story links to the original article.<br>
      Built with Python, GitHub Actions, Vercel and Upstash · <a href="$repo" target="_blank" rel="noopener">Source on GitHub</a>
    </p>
  </div>
</footer>

</body>
</html>
""")
