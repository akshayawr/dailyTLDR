"""
The website at dailytldr.vercel.app: today's brief and the past week, with a
button to get the brief on Telegram.

It reads the briefs the daily job saves in the database, so it updates itself
at 12 PM every day. It shows only headlines, one-line summaries and links to
the original articles - never the articles' paragraphs, which belong to the
outlets that wrote them.

build_page() returns the whole page as one string of HTML, with its styling
built in, so there's nothing else to load.
"""

from datetime import date, timedelta
from html import escape

from tldr.services import storage
from tldr.news.brief import PAYWALLED, SECTIONS

DAYS_SHOWN = 7
REPO_URL = "https://github.com/akshayawr/dailyTLDR"
BRIEF_TIME = "12 PM"


def story_html(headline):
    """One story: tags, headline (linking to the article), summary, outlets."""
    title = escape(headline["title"], quote=False)
    link = escape(headline["link"], quote=True)
    parts = ['<article class="story">']

    tags = headline.get("tags", [])
    if tags:
        parts.append('<div class="tags">' + "".join(f'<span>{escape(t)}</span>' for t in tags) + "</div>")

    fire = '<span class="fire" title="Covered by multiple outlets">🔥</span> ' if len(headline["covered_by"]) > 1 else ""
    parts.append(f'<h3>{fire}<a href="{link}" target="_blank" rel="noopener">{title}</a></h3>')

    if headline.get("blurb"):
        parts.append(f'<p>{escape(headline["blurb"], quote=False)}</p>')

    outlets = [f"{escape(name)} 🔒" if name in PAYWALLED else escape(name) for name in headline["covered_by"]]
    parts.append(f'<div class="meta">{" · ".join(outlets)}</div>')

    thread = headline.get("thread")
    if thread:
        day = date.fromisoformat(thread["date"])
        parts.append(f'<div class="thread">🧵 Follow-up to {day:%a}’s: {escape(thread["title"], quote=False)}</div>')

    parts.append("</article>")
    return "\n".join(parts)


def day_html(day, brief_headlines, today):
    """One day's brief: a heading, then the Singapore and world stories side by side."""
    label = "Today" if day == today else ("Yesterday" if day == today - timedelta(days=1) else f"{day:%A}")
    columns = []
    for key, (heading, _) in SECTIONS.items():
        stories = "\n".join(story_html(h) for h in brief_headlines.get(key, []))
        columns.append(f'<div class="column"><h4>{heading}</h4>{stories or "<p class=muted>No stories.</p>"}</div>')
    return (f'<section class="day"><h2>{label} <span class="date">{day:%d %B %Y}</span></h2>'
            f'<div class="columns">{"".join(columns)}</div></section>')


def build_page(db, today, bot_username=None):
    """The whole page, as HTML."""
    days = []
    if db:
        for offset in range(DAYS_SHOWN):
            day = today - timedelta(days=offset)
            brief_headlines = storage.load_brief(db, day.isoformat())
            if brief_headlines:
                days.append(day_html(day, brief_headlines, today))

    waiting = ""
    if not db or not storage.load_brief(db, today.isoformat()):
        waiting = (f'<p class="notice">☀️ Today’s brief arrives at {BRIEF_TIME} Singapore time. '
                   "Here’s the past week in the meantime.</p>")

    if bot_username:
        cta = (f'<a class="button" href="https://t.me/{escape(bot_username, quote=True)}?start=web">'
               "Get it on Telegram</a>")
    else:
        cta = ""

    return PAGE.format(
        cta=cta,
        repo=REPO_URL,
        brief_time=BRIEF_TIME,
        waiting=waiting,
        days="\n".join(days) or '<p class="muted">No briefs yet. Check back after 12 PM.</p>',
    )


# The page template. {cta}, {days} etc. are filled in by build_page().
# Double braces {{ }} are real braces in the CSS (single braces are placeholders).
PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>TLDR Daily</title>
<meta name="description" content="Singapore and world news in two minutes, every day at {brief_time}, on Telegram.">
<meta property="og:title" content="TLDR Daily">
<meta property="og:description" content="Singapore and world news in two minutes, every day at {brief_time}, on Telegram.">
<link rel="icon" href="data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'><text y='.9em' font-size='90'>☀️</text></svg>">
<style>
  :root {{
    --bg: #fbf8f3; --card: #ffffff; --text: #1f1d1a; --muted: #6b665e;
    --line: #e8e2d8; --accent: #e8590c; --accent-text: #ffffff; --chip: #fff1e6;
  }}
  @media (prefers-color-scheme: dark) {{
    :root {{
      --bg: #161513; --card: #1f1e1b; --text: #f1ede6; --muted: #a39d93;
      --line: #33312c; --accent: #ff8a3d; --accent-text: #161513; --chip: #33271e;
    }}
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0; background: var(--bg); color: var(--text);
    font: 16px/1.55 -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
  }}
  main {{ max-width: 960px; margin: 0 auto; padding: 0 16px 48px; }}
  header {{ padding: 48px 0 24px; }}
  header h1 {{ font-size: 2.4rem; margin: 0 0 8px; letter-spacing: -0.02em; }}
  .tagline {{ font-size: 1.15rem; color: var(--muted); margin: 0 0 20px; max-width: 36em; }}
  .button {{
    display: inline-block; background: var(--accent); color: var(--accent-text);
    padding: 12px 22px; border-radius: 999px; font-weight: 600; text-decoration: none;
  }}
  .button:hover {{ opacity: 0.9; }}
  .secondary {{ margin-left: 16px; color: var(--muted); }}
  .features {{ display: flex; flex-wrap: wrap; gap: 8px 24px; padding: 0; margin: 28px 0 0; list-style: none; color: var(--muted); }}
  .notice {{ background: var(--chip); border-radius: 12px; padding: 12px 16px; }}
  .day {{ border-top: 1px solid var(--line); padding-top: 24px; margin-top: 32px; }}
  .day h2 {{ font-size: 1.4rem; margin: 0 0 16px; }}
  .date {{ color: var(--muted); font-weight: 400; font-size: 1rem; margin-left: 8px; }}
  .columns {{ display: grid; grid-template-columns: 1fr 1fr; gap: 24px; }}
  @media (max-width: 700px) {{ .columns {{ grid-template-columns: 1fr; }} header h1 {{ font-size: 2rem; }} }}
  .column {{ min-width: 0; }}  /* lets grid columns shrink on narrow phones */
  .story h3, .story p, .thread {{ overflow-wrap: anywhere; }}  /* long words wrap instead of overflowing */
  .column h4 {{ margin: 0 0 12px; font-size: 0.95rem; color: var(--muted); text-transform: uppercase; letter-spacing: 0.05em; }}
  .story {{ background: var(--card); border: 1px solid var(--line); border-radius: 14px; padding: 16px; margin-bottom: 12px; }}
  .story h3 {{ font-size: 1.05rem; margin: 0 0 6px; line-height: 1.35; }}
  .story h3 a {{ color: inherit; text-decoration: none; }}
  .story h3 a:hover {{ text-decoration: underline; }}
  .story p {{ margin: 0 0 8px; color: var(--muted); }}
  .meta, .thread {{ font-size: 0.85rem; color: var(--muted); }}
  .thread {{ margin-top: 6px; }}
  .tags {{ margin-bottom: 8px; }}
  .tags span {{ display: inline-block; background: var(--chip); border-radius: 999px; padding: 2px 10px; font-size: 0.8rem; margin: 0 6px 4px 0; }}
  .muted {{ color: var(--muted); }}
  footer {{ border-top: 1px solid var(--line); margin-top: 48px; padding-top: 20px; font-size: 0.9rem; color: var(--muted); }}
  footer a {{ color: inherit; }}
</style>
</head>
<body>
<main>
  <header>
    <h1>☀️ TLDR Daily</h1>
    <p class="tagline">Singapore and world news in two minutes, sent to you on Telegram every day at {brief_time}. No social media, no algorithms.</p>
    {cta}<a class="secondary" href="{repo}" target="_blank" rel="noopener">How it's built →</a>
    <ul class="features">
      <li>📰 Tap any story for the key paragraphs</li>
      <li>🧠 A quick recall of yesterday's big story</li>
      <li>🔖 Save stories for later</li>
    </ul>
  </header>
  {waiting}
  {days}
  <footer>
    Headlines and summaries belong to their publishers. Every story links to the original article.
    🔥 = covered by multiple outlets · 🔒 = usually needs a subscription.<br>
    Built with Python, GitHub Actions, Vercel and Upstash. <a href="{repo}" target="_blank" rel="noopener">Source on GitHub</a>.
  </footer>
</main>
</body>
</html>
"""
