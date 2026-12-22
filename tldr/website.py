"""
The website at dailytldr.vercel.app.

A landing page (what the bot does, how to get it) built around real data: the
phone preview shows the latest actual brief, and below it are today's stories
and the past week's, all read from the briefs the daily job saves in the database.

It shows only headlines, one-line summaries and links to the original articles -
never the articles' paragraphs, which belong to the outlets that wrote them.

It also plays the latest Sunday podcast and video (see put_on_website() in
jobs/podcast.py). Last week's stays until the new one is ready.

build_page() returns the whole page as one string of HTML. The styling is
built in, so the only other thing the page loads is its font.

The animations are plain CSS, plus a short script at the bottom of the page for
the parts CSS can't do (noticing scrolling and the mouse). Without JavaScript, or
for people who've asked their device to reduce motion, the page simply stays still.
"""

from datetime import date, timedelta
from html import escape
from string import Template

from tldr.bot import episodes
from tldr.news.brief import PAYWALLED, SECTIONS
from tldr.news.threads import thread_intro
from tldr.services import storage

DAYS_SHOWN = 7
REPO_URL = "https://github.com/akshayawr/dailyTLDR"
BRIEF_TIME = "10 AM"  # when the brief appears here (on Telegram it's the evening video: see VIDEO_TIME)
VIDEO_TIME = "9 PM"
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

    fire = '<span class="flame" title="Covered by multiple outlets">🔥</span> ' if len(headline["covered_by"]) > 1 else ""
    parts.append(f'<h4>{fire}<a href="{link}" target="_blank" rel="noopener">{title}</a></h4>')

    if headline.get("blurb"):
        parts.append(f'<p>{escape(headline["blurb"], quote=False)}</p>')

    outlets = [f"{escape(name)} 🔒" if name in PAYWALLED else escape(name) for name in headline["covered_by"]]
    parts.append(f'<div class="outlets">{" · ".join(outlets)}</div>')

    thread = headline.get("thread")
    if thread:
        parts.append(f'<div class="thread">🧵 {thread_intro(thread, "’")}: {escape(thread["title"], quote=False)}</div>')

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
             '<span class="typing" aria-hidden="true"><i></i><i></i><i></i></span>',
             '<p class="hello">☀️ <b>Hi there!</b><br>Here’s your TLDR Daily for ' + escape(when) + ".</p>"]
    for key, (heading, _) in SECTIONS.items():
        lines.append(f"<p class=\"section\"><b>{heading}</b></p><ol>")
        lines += [f"<li>{escape(title, quote=False)}</li>" for title in sections[key]]
        lines.append("</ol>")
    lines.append('<span class="time">10:00</span></div>')
    lines.append('<div class="tg-buttons"><span>🇸🇬 1</span><span>🇸🇬 2</span><span>🇸🇬 3</span></div>')
    lines.append('<div class="tg-buttons"><span>📖 Pick one to read</span><span>🔖 Save for later</span></div>')
    return "\n".join(lines)


def news_section(briefs, today):
    """Today's brief (or the latest one), then the rest of the week folded away."""
    if not briefs:
        return f'<p class="muted center">No briefs yet. Check back after {BRIEF_TIME}.</p>'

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


def episode_section(episode):
    """The latest Sunday podcast and video, with links to its stories. Nothing if there isn't one yet."""
    if not episode:
        return ""
    link = lambda url, text: f'<a href="{escape(url, quote=True)}" target="_blank" rel="noopener">{escape(text, quote=False)}</a>'
    stories = "".join(f'<li>{link(story["link"], story["title"])} <span class="muted">· '
                      f'{escape(", ".join(story["covered_by"]), quote=False)}</span></li>' for story in episode["stories"])
    photos = ", ".join(link(photo["page"], photo["credit"]) for photo in episode.get("photos", []))
    also = " Subscribers can ask for it on Telegram too." if episodes.OFFER_TO_EVERYONE else ""
    return f"""<section class="recap" id="sunday">
  <div class="wrap">
    <h2>The Sunday recap</h2>
    <p class="sub">The week’s biggest stories in about {max(1, round(episode["seconds"] / 60))} minutes. Listen or watch, new every Sunday.{also}</p>
    <div class="episode">
      <video controls playsinline preload="none" poster="{escape(episode["cover"], quote=True)}" src="{escape(episode["video"], quote=True)}" aria-label="The Sunday recap, as a video with captions"></video>
      <div class="listen">
        <p class="latest">Latest episode · {date.fromisoformat(episode["day"]):%d %B %Y}</p>
        <h3>🎧 Prefer to listen?</h3>
        <audio controls preload="none" src="{escape(episode["audio"], quote=True)}" aria-label="The Sunday recap, as a podcast"></audio>
        <h3>In this episode</h3>
        <ul>{stories}</ul>
        <p class="note">Written and read by AI from these articles, so check the links if something matters to you.{" Photos: " + photos + " (Wikimedia Commons)." if photos else ""}</p>
      </div>
    </div>
  </div>
</section>"""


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
        episode=episode_section(storage.load_website_episode(db) if db else None),
        news=news_section(briefs, today),
        sources=sources,
        repo=REPO_URL,
        brief_time=BRIEF_TIME,
        video_time=VIDEO_TIME,
    )


# The page template. $name placeholders are filled in by build_page().
PAGE = Template("""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>TLDR Daily</title>
<meta name="description" content="Singapore and world news in a one-minute video, every evening at $video_time, on Telegram.">
<meta property="og:title" content="TLDR Daily">
<meta property="og:description" content="Singapore and world news in a one-minute video, every evening at $video_time, on Telegram.">
<meta name="theme-color" content="#161d3b">
<link rel="icon" href="data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'><circle cx='50' cy='50' r='25' fill='%23f6b93b'/><g stroke='%23f6b93b' stroke-width='9' stroke-linecap='round'><path d='M50 3v13' transform='rotate(0 50 50)'/><path d='M50 3v13' transform='rotate(45 50 50)'/><path d='M50 3v13' transform='rotate(90 50 50)'/><path d='M50 3v13' transform='rotate(135 50 50)'/><path d='M50 3v13' transform='rotate(180 50 50)'/><path d='M50 3v13' transform='rotate(225 50 50)'/><path d='M50 3v13' transform='rotate(270 50 50)'/><path d='M50 3v13' transform='rotate(315 50 50)'/></g></svg>">
<script>
  // Only hide things to animate them in if they can be shown again (see the script at the bottom).
  if ("IntersectionObserver" in window && matchMedia("(prefers-reduced-motion: no-preference)").matches)
    document.documentElement.classList.add("motion");
</script>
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
  }
  .button:hover { box-shadow: 0 16px 38px -10px rgba(246, 185, 59, 0.95); }

  /* Hero: navy night sky with a sunrise glow at the bottom */
  .hero {
    position: relative; overflow: hidden; isolation: isolate; text-align: center; color: var(--on-navy);
    background: linear-gradient(180deg, var(--navy) 0%, var(--navy-2) 100%);
    padding: 72px 0 200px;
  }
  .hero .wrap { position: relative; z-index: 1; }

  /* The sunrise. Each layer does one job, so their movements add up:
       .sun-path   climbs as you scroll, and drifts a little with the mouse
       .sun-rise   rises once, when the page opens
       .sun        the sun itself, gently "breathing"
       .rays       turn slowly behind it
     They all sit behind the hero's content and don't block anything. */
  .horizon, .night, .sun-path { position: absolute; pointer-events: none; z-index: 0; }
  .horizon {
    left: 50%; bottom: -30%; width: 140%; height: 90%; transform: translateX(-50%);
    background: radial-gradient(ellipse 50% 50% at 50% 50%, rgba(246, 185, 59, 0.38), transparent 70%);
  }
  .sun-path {
    left: 50%; bottom: -100px; width: 300px; height: 300px; margin-left: -150px;
    transform: translate(calc(var(--mouse-x, 0) * 14px), calc(var(--scrolled, 0) * -70px));
  }
  .sun-rise, .sun, .rays { position: absolute; inset: 0; }
  .sun {
    border-radius: 50%; opacity: 0.9;
    background: radial-gradient(circle, #ffd975 0%, #f8b545 38%, rgba(246, 169, 59, 0.35) 52%, rgba(246, 169, 59, 0) 70%);
  }
  .rays {
    inset: -190px; border-radius: 50%; opacity: 0.3;
    background: repeating-conic-gradient(rgba(255, 207, 92, 0.55) 0deg 7deg, transparent 13deg 24deg, rgba(255, 207, 92, 0.55) 30deg);
    -webkit-mask: radial-gradient(circle, #000 18%, transparent 66%); mask: radial-gradient(circle, #000 18%, transparent 66%);
  }

  /* Stars: each layer is a handful of dots, and the layers twinkle out of step. */
  .night { inset: 0; -webkit-mask: linear-gradient(#000 35%, transparent 72%); mask: linear-gradient(#000 35%, transparent 72%); }
  .stars {
    position: absolute; inset: -12px; opacity: 0.75;
    transform: translate(calc(var(--mouse-x, 0) * var(--depth)), calc(var(--mouse-y, 0) * var(--depth)));
  }
  .stars::before {
    content: ""; position: absolute; inset: 0; background-repeat: no-repeat;
    --dot: rgba(255, 255, 255, 0.9) 0 1px, transparent 1.8px;
  }
  .stars:nth-child(1) { --depth: -6px; }
  .stars:nth-child(1)::before { background-image:
    radial-gradient(circle at 6% 22%, var(--dot)), radial-gradient(circle at 19% 9%, var(--dot)),
    radial-gradient(circle at 31% 31%, var(--dot)), radial-gradient(circle at 68% 12%, var(--dot)),
    radial-gradient(circle at 82% 34%, var(--dot)), radial-gradient(circle at 94% 15%, var(--dot)); }
  .stars:nth-child(2) { --depth: -12px; }
  .stars:nth-child(2)::before { background-image:
    radial-gradient(circle at 12% 44%, var(--dot)), radial-gradient(circle at 25% 18%, var(--dot)),
    radial-gradient(circle at 40% 7%, var(--dot)), radial-gradient(circle at 61% 24%, var(--dot)),
    radial-gradient(circle at 76% 46%, var(--dot)), radial-gradient(circle at 89% 27%, var(--dot)); }
  .stars:nth-child(3) { --depth: -20px; }
  .stars:nth-child(3)::before { --dot: rgba(255, 226, 160, 0.95) 0 1.5px, transparent 2.6px; background-image:
    radial-gradient(circle at 15% 30%, var(--dot)), radial-gradient(circle at 34% 14%, var(--dot)),
    radial-gradient(circle at 73% 21%, var(--dot)), radial-gradient(circle at 87% 8%, var(--dot)); }
  .shooting-star {
    position: absolute; top: 12%; left: 72%; width: 110px; height: 2px; border-radius: 2px; opacity: 0;
    background: linear-gradient(90deg, #fff, transparent); transform: rotate(-28deg);
  }

  .logo {
    display: inline-flex; flex-direction: column; align-items: center; justify-content: center;
    width: 88px; height: 88px; border-radius: 24px; margin-bottom: 24px;
    background: rgba(255, 255, 255, 0.06); border: 1px solid rgba(255, 255, 255, 0.12);
    line-height: 1; font-weight: 800;
  }
  .logo small { font-size: 0.75rem; color: var(--amber); font-weight: 600; }
  .logo b { font-size: 1.35rem; letter-spacing: 0.02em; }
  .logo svg { margin-top: 2px; }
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
  .typing { display: none; }  /* the "typing..." dots, only used by the animation */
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

  /* The Sunday podcast and video */
  .recap { background: var(--sand); }
  .episode { display: grid; grid-template-columns: 300px minmax(0, 520px); gap: 48px; align-items: center; justify-content: center; }
  .episode video { display: block; width: 100%; aspect-ratio: 9 / 16; border-radius: 28px; border: 6px solid #fff; background: var(--navy); box-shadow: 0 30px 60px -30px rgba(29, 33, 54, 0.55); }
  .episode audio { display: block; width: 100%; }
  .listen h3 { margin: 0 0 10px; font-size: 1.1rem; }
  .listen audio + h3 { margin-top: 28px; }
  .listen ul { margin: 0; padding-left: 20px; }
  .listen li { margin-bottom: 8px; line-height: 1.45; }
  .listen li a { font-weight: 600; text-decoration: none; }
  .listen li a:hover { text-decoration: underline; }
  .listen .latest { margin: 0 0 18px; font-size: 0.9rem; font-weight: 600; color: var(--muted); }
  .listen .note { margin: 18px 0 0; font-size: 0.82rem; color: var(--muted); }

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
  }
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
    .episode { grid-template-columns: minmax(0, 1fr); gap: 32px; }
    .episode video { max-width: 300px; margin: 0 auto; }
    .phone-float { max-width: 380px; margin: 0 auto; width: 100%; }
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

  /* ---------- Animations ----------
     Everything that moves is in this block, so people who've asked their device
     to reduce motion get the still version. */
  @media (prefers-reduced-motion: no-preference) {
    :root { --spring: cubic-bezier(0.34, 1.56, 0.64, 1); --smooth: cubic-bezier(0.2, 0.7, 0.2, 1); }

    /* Opening: the sky warms up, the sun rises, the words fade up one by one. */
    .horizon { animation: fade-in 2.4s ease-out both; }
    .sun-rise { animation: sunrise 2.6s var(--smooth) both; }
    .sun { animation: breathe 6s ease-in-out infinite; }
    .rays { animation: turn 90s linear infinite; }
    .stars::before { animation: twinkle 4s ease-in-out infinite; }
    .stars:nth-child(2)::before { animation-duration: 5.5s; animation-delay: -2s; }
    .stars:nth-child(3)::before { animation-duration: 3.2s; animation-delay: -1s; }
    .shooting-star { animation: shoot 11s ease-in 3s infinite; }
    .hero .wrap > * { animation: fade-up 0.8s var(--smooth) both; }
    .hero .wrap > :nth-child(1) { animation-delay: 0.1s; }
    .hero .wrap > :nth-child(2) { animation-delay: 0.25s; }
    .hero .wrap > :nth-child(3) { animation-delay: 0.4s; }
    .hero .wrap > :nth-child(4) { animation-delay: 0.55s; }
    .hero .wrap > :nth-child(5) { animation-delay: 0.7s; }

    /* The logo: its own little sunrise. Hover to spin the rays. */
    .logo { transition: transform 0.4s var(--spring), border-color 0.3s, box-shadow 0.4s; }
    .logo:hover { transform: scale(1.08) rotate(-3deg); border-color: rgba(246, 185, 59, 0.6); box-shadow: 0 12px 40px -8px rgba(246, 185, 59, 0.45); }
    .logo-sun { animation: logo-rise 1.2s var(--spring) 0.7s both; }
    .logo-rays { transform-origin: 22px 22px; animation: turn 24s linear infinite; }
    .logo:hover .logo-rays { animation-duration: 4s; }

    /* A glint of light passes over "Daily". */
    .hero h1 span {
      background: linear-gradient(100deg, var(--amber) 42%, #fff3cf 50%, var(--amber) 58%) 100% 0 / 300% 100%;
      -webkit-background-clip: text; background-clip: text; -webkit-text-fill-color: transparent;
      animation: glint 7s ease-in-out 1.6s infinite;
    }

    /* Buttons: lift, a sweep of light, and the paper plane takes off. */
    .button { position: relative; overflow: hidden; transition: transform 0.3s var(--spring), box-shadow 0.3s; }
    .button::before {
      content: ""; position: absolute; top: 0; bottom: 0; left: -60%; width: 40%; transform: skewX(-20deg);
      background: linear-gradient(90deg, transparent, rgba(255, 255, 255, 0.55), transparent);
    }
    .button:hover { transform: translateY(-3px) scale(1.04); }
    .button:hover::before { left: 120%; transition: left 0.7s ease; }
    .button:hover svg { animation: take-off 0.7s ease; }
    .button:active { transform: scale(0.97); transition-duration: 0.1s; }

    /* Things appear as you scroll to them. The script adds "in", and sets --wait so
       neighbours follow one another. */
    .motion .reveal { opacity: 0; }
    .motion .reveal.in { opacity: 1; animation: fade-up 0.7s var(--smooth) var(--wait, 0s) backwards; }

    /* The phone floats, tilts towards the mouse, and "types" the brief. */
    .phone-float { animation: float 7s ease-in-out infinite; }
    .phone {
      transform: perspective(900px) rotateX(calc(var(--tilt-y, 0) * -7deg)) rotateY(calc(var(--tilt-x, 0) * 9deg));
      transition: transform 0.25s ease-out;
    }
    .motion .phone .typing { display: flex; gap: 5px; position: absolute; top: 18px; left: 16px; opacity: 0; }
    .motion .phone .typing i { width: 8px; height: 8px; border-radius: 50%; background: #9aa09a; animation: typing 0.9s ease-in-out infinite; }
    .motion .phone .typing i:nth-child(2) { animation-delay: 0.15s; }
    .motion .phone .typing i:nth-child(3) { animation-delay: 0.3s; }
    .motion .phone.in .typing { animation: typing-shown 1.5s linear 0.2s backwards; }
    .motion .phone.in .bubble > :not(.typing) { animation: fade-up 0.5s var(--smooth) 1.7s backwards; }
    .motion .phone.in .bubble > :nth-child(3) { animation-delay: 1.9s; }
    .motion .phone.in .bubble > :nth-child(4) { animation-delay: 2s; }
    .motion .phone.in .bubble > :nth-child(5) { animation-delay: 2.25s; }
    .motion .phone.in .bubble > :nth-child(6) { animation-delay: 2.35s; }
    .motion .phone.in .bubble > .time { animation-delay: 2.6s; }
    .motion .phone.in .tg-buttons span { animation: pop 0.45s var(--spring) 2.8s backwards; }
    .motion .phone.in .tg-buttons span:nth-child(2) { animation-delay: 2.9s; }
    .motion .phone.in .tg-buttons span:nth-child(3) { animation-delay: 3s; }
    .motion .phone.in .tg-buttons + .tg-buttons span { animation-delay: 3.1s; }
    .tg-buttons span { transition: background 0.2s, transform 0.2s; }
    .tg-buttons span:hover { background: rgba(70, 105, 60, 0.7); transform: scale(1.03); }

    /* Cards: lift, with a soft light that follows the mouse. */
    .feature, .story, .source, .step { position: relative; transition: transform 0.35s var(--spring), box-shadow 0.3s, border-color 0.3s; }
    .feature::after, .story::after, .source::after, .step::after {
      content: ""; position: absolute; inset: 0; border-radius: inherit; pointer-events: none; opacity: 0; transition: opacity 0.3s;
      background: radial-gradient(240px circle at var(--x, 50%) var(--y, 50%), var(--light, rgba(246, 185, 59, 0.16)), transparent 70%);
    }
    .feature { --light: rgba(255, 255, 255, 0.75); }
    .feature > * { position: relative; z-index: 1; }
    .feature:hover, .source:hover, .step:hover { transform: translateY(-6px); }
    .feature:hover, .story:hover, .source:hover { box-shadow: 0 18px 34px -18px rgba(29, 33, 54, 0.35); }
    .story:hover { transform: translateY(-4px); }
    .story:hover, .source:hover { border-color: rgba(246, 185, 59, 0.6); }
    .step:hover { box-shadow: 0 18px 40px -18px rgba(246, 185, 59, 0.4); }
    .feature:hover::after, .story:hover::after, .source:hover::after, .step:hover::after { opacity: 1; }

    /* Each feature's icon does something that fits it. */
    .feature .icon { width: max-content; transform-origin: 50% 80%; }
    .feature:nth-child(1):hover .icon { animation: unfold 0.7s var(--spring); }
    .feature:nth-child(2):hover .icon { animation: think 0.8s ease-in-out; }
    .feature:nth-child(3):hover .icon { animation: hop 0.7s ease; }
    .feature:nth-child(4):hover .icon { animation: pin 0.6s ease; }

    /* The steps light up 1, 2, 3. */
    .motion .step.in .num { animation: pop 0.6s var(--spring) calc(var(--wait, 0s) + 0.25s) backwards, next-step 4.5s ease-out 1.5s infinite; }
    .motion .step.in:nth-child(2) .num { animation-delay: calc(var(--wait, 0s) + 0.25s), 2.1s; }
    .motion .step.in:nth-child(3) .num { animation-delay: calc(var(--wait, 0s) + 0.25s), 2.7s; }

    /* News: the underline draws itself, tags pop, and earlier days slide open. */
    .story h4 a {
      background: linear-gradient(var(--amber), var(--amber)) 0 100% / 0 2px no-repeat; transition: background-size 0.4s var(--smooth);
    }
    .story h4 a:hover, .story h4 a:focus-visible { text-decoration: none; background-size: 100% 2px; }
    .chip { transition: transform 0.25s var(--spring); }
    .story:hover .chip { transform: scale(1.06) rotate(-1.5deg); }
    .flame { display: inline-block; transform-origin: 50% 90%; animation: flicker 1.8s ease-in-out infinite; }
    details { transition: border-color 0.3s, box-shadow 0.3s; }
    details:hover { border-color: rgba(246, 185, 59, 0.6); box-shadow: 0 10px 24px -16px rgba(29, 33, 54, 0.3); }
    summary::after { transition: transform 0.3s var(--spring); }
    details:hover summary::after { transform: scale(1.4); color: var(--amber); }
    details[open] li { animation: slide-in 0.4s var(--smooth) backwards; }
    details[open] li:nth-child(2) { animation-delay: 0.05s; } details[open] li:nth-child(3) { animation-delay: 0.1s; }
    details[open] li:nth-child(4) { animation-delay: 0.15s; } details[open] li:nth-child(5) { animation-delay: 0.2s; }
    details[open] li:nth-child(n+6) { animation-delay: 0.25s; }
    @supports (interpolate-size: allow-keywords) {
      details { interpolate-size: allow-keywords; }
      details::details-content { height: 0; overflow: clip; transition: height 0.35s var(--smooth), content-visibility 0.35s allow-discrete; }
      details[open]::details-content { height: auto; }
    }
  }
  @keyframes fade-in { from { opacity: 0; } }
  @keyframes fade-up { from { opacity: 0; transform: translateY(26px); } }
  @keyframes slide-in { from { opacity: 0; transform: translateX(-12px); } }
  @keyframes pop { from { opacity: 0; transform: scale(0.5); } }
  @keyframes turn { to { transform: rotate(360deg); } }
  @keyframes sunrise { from { opacity: 0; transform: translateY(230px) scale(0.75); } }
  @keyframes breathe { 50% { transform: scale(1.05); opacity: 1; } }
  @keyframes twinkle { 50% { opacity: 0.25; } }
  @keyframes shoot {
    0% { opacity: 0; transform: rotate(-28deg) translateX(0); } 1% { opacity: 0.9; }
    7% { opacity: 0; transform: rotate(-28deg) translateX(-420px); } 100% { opacity: 0; transform: rotate(-28deg) translateX(-420px); }
  }
  @keyframes logo-rise { from { transform: translateY(24px); } }
  @keyframes glint { 0%, 55% { background-position: 100% 0; } 100% { background-position: 0 0; } }
  @keyframes take-off {
    45% { transform: translate(26px, -26px); opacity: 0; } 46% { transform: translate(-22px, 20px); opacity: 0; }
    100% { transform: none; opacity: 1; }
  }
  @keyframes float { 50% { transform: translateY(-10px); } }
  @keyframes typing { 0%, 60%, 100% { transform: none; opacity: 0.5; } 30% { transform: translateY(-5px); opacity: 1; } }
  @keyframes typing-shown { 0% { opacity: 0; } 10%, 90% { opacity: 1; } 100% { opacity: 0; } }
  @keyframes unfold { 40% { transform: rotateY(180deg) scale(1.2); } }
  @keyframes think { 25% { transform: rotate(-10deg) scale(1.15); } 75% { transform: rotate(10deg) scale(1.15); } }
  @keyframes hop { 30% { transform: translateY(-10px) scaleY(1.1); } 60% { transform: scaleY(0.88); } }
  @keyframes pin { 35% { transform: translateY(-12px) rotate(14deg); } 70% { transform: translateY(2px) scaleY(0.9); } }
  @keyframes next-step { 0% { box-shadow: 0 0 0 0 rgba(246, 185, 59, 0.6); } 22%, 100% { box-shadow: 0 0 0 18px rgba(246, 185, 59, 0); } }
  @keyframes flicker { 25% { transform: rotate(-5deg) scale(1.08); } 60% { transform: rotate(4deg) scale(0.96); } }
</style>
</head>
<body>

<header class="hero">
  <div class="night" aria-hidden="true">
    <div class="stars"></div><div class="stars"></div><div class="stars"></div><div class="shooting-star"></div>
  </div>
  <div class="horizon" aria-hidden="true"></div>
  <div class="sun-path" aria-hidden="true">
    <div class="sun-rise"><div class="rays"></div><div class="sun"></div></div>
  </div>
  <div class="wrap">
    <div class="logo" aria-hidden="true">
      <small>daily</small><b>TLDR</b>
      <svg width="44" height="22" viewBox="0 0 44 22">
        <g class="logo-sun">
          <g class="logo-rays" stroke="#f6b93b" stroke-width="2.4" stroke-linecap="round"><path d="M22 4.5v3.5" transform="rotate(0 22 22)"/><path d="M22 4.5v3.5" transform="rotate(30 22 22)"/><path d="M22 4.5v3.5" transform="rotate(60 22 22)"/><path d="M22 4.5v3.5" transform="rotate(90 22 22)"/><path d="M22 4.5v3.5" transform="rotate(120 22 22)"/><path d="M22 4.5v3.5" transform="rotate(150 22 22)"/><path d="M22 4.5v3.5" transform="rotate(180 22 22)"/><path d="M22 4.5v3.5" transform="rotate(210 22 22)"/><path d="M22 4.5v3.5" transform="rotate(240 22 22)"/><path d="M22 4.5v3.5" transform="rotate(270 22 22)"/><path d="M22 4.5v3.5" transform="rotate(300 22 22)"/><path d="M22 4.5v3.5" transform="rotate(330 22 22)"/></g>
          <circle cx="22" cy="22" r="10" fill="#f6b93b"/>
        </g>
      </svg>
    </div>
    <h1>TLDR <span>Daily</span></h1>
    <p class="lede">Singapore + world news in a one-minute video. Lands in your Telegram every evening at $video_time. No doomscrolling.</p>
    <div class="cta">$hero_button</div>
    <p class="fine">Free · no sign-up · unsubscribe anytime with /stop</p>
  </div>
</header>

<section>
  <div class="wrap">
    <h2>What you get</h2>
    <p class="sub">Six stories a day, and help actually remembering them.</p>
    <div class="get">
      <div class="phone-float">
        <div class="phone">
          $preview
        </div>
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

$episode

<section class="dark">
  <div class="wrap">
    <h2>How it works</h2>
    <p class="sub">Thirty seconds to set up. Nothing to install.</p>
    <div class="steps">
      <div class="step"><div class="num">1</div><h3>Tap the button</h3><p>Opens TLDR Daily in Telegram.</p></div>
      <div class="step"><div class="num">2</div><h3>Press Start</h3><p>That's the whole setup.</p></div>
      <div class="step"><div class="num">3</div><h3>Watch at $video_time</h3><p>Your video arrives every evening, with the full brief a tap away.</p></div>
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
    <p class="sub">Free, every evening at $video_time.</p>
    $footer_button
    <p class="made">
      Headlines and summaries belong to their publishers. Every story links to the original article.<br>
      Built with Python, GitHub Actions, Vercel and Upstash · <a href="$repo" target="_blank" rel="noopener">Source on GitHub</a>
    </p>
  </div>
</footer>

<script>
// Starting the video pauses the podcast, and the other way round.
document.querySelectorAll(".episode video, .episode audio").forEach((player, _, players) =>
  player.addEventListener("play", () => players.forEach(other => other !== player && other.pause())));

(() => {
  if (!document.documentElement.classList.contains("motion")) return;  // reduced motion: stay still

  // Show things as you scroll to them, neighbours one after another.
  const shown = new IntersectionObserver(entries => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue;
      entry.target.classList.add("in");
      shown.unobserve(entry.target);
    }
  }, { threshold: 0.12, rootMargin: "0px 0px -40px" });
  const pieces = "section h2, .sub, .phone, .feature, .episode video, .listen, .step, .day-heading, .notice, .story, details, .source, footer h2, footer .button, .made";
  document.querySelectorAll(pieces).forEach(piece => {
    const place = [...piece.parentElement.children].indexOf(piece);
    if (piece.matches(".feature, .step, .story, .source")) piece.style.setProperty("--wait", Math.min(place, 4) * 0.09 + "s");
    piece.classList.add("reveal");
    shown.observe(piece);
  });

  // The sun climbs as you scroll down the hero. (At most once per screen refresh.)
  const hero = document.querySelector(".hero");
  let waiting = false;
  const climb = () => {
    waiting = false;
    hero.style.setProperty("--scrolled", Math.min(scrollY / hero.offsetHeight, 1).toFixed(3));
  };
  addEventListener("scroll", () => {
    if (!waiting) { waiting = true; requestAnimationFrame(climb); }
  }, { passive: true });
  climb();

  // Mouse effects, only for devices that have one.
  if (!matchMedia("(hover: hover) and (pointer: fine)").matches) return;

  // Where the mouse is inside an element, from 0 to 1.
  const inside = (event, element) => {
    const box = element.getBoundingClientRect();
    return [(event.clientX - box.left) / box.width, (event.clientY - box.top) / box.height];
  };
  hero.addEventListener("pointermove", event => {
    const [x, y] = inside(event, hero);
    hero.style.setProperty("--mouse-x", (x * 2 - 1).toFixed(3));
    hero.style.setProperty("--mouse-y", (y * 2 - 1).toFixed(3));
  });
  const stand = document.querySelector(".phone-float"), phone = document.querySelector(".phone");
  stand.addEventListener("pointermove", event => {
    const [x, y] = inside(event, stand);
    phone.style.setProperty("--tilt-x", (x * 2 - 1).toFixed(3));
    phone.style.setProperty("--tilt-y", (y * 2 - 1).toFixed(3));
  });
  stand.addEventListener("pointerleave", () => {
    phone.style.setProperty("--tilt-x", 0);
    phone.style.setProperty("--tilt-y", 0);
  });
  document.addEventListener("pointermove", event => {
    const card = event.target.closest?.(".feature, .story, .source, .step");
    if (!card) return;
    const [x, y] = inside(event, card);
    card.style.setProperty("--x", x * 100 + "%");
    card.style.setProperty("--y", y * 100 + "%");
  });
})();
</script>
</body>
</html>
""")
