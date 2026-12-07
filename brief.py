"""
Builds the brief: fetching the headlines and turning them into a Telegram message.

Both the morning job (morning.py) and the bot's /today command (bot.py) use this,
so the brief looks the same wherever it comes from.
"""

from html import escape

from feeds import HEADLINES_PER_SECTION, SINGAPORE_FEEDS, WORLD_FEEDS
from news import get_headlines

SECTIONS = {
    # key in the data: (heading, flag for the buttons)
    "singapore": ("🇸🇬 Singapore", "🇸🇬"),
    "world": ("🌍 World", "🌍"),
}


def format_headline(number, headline):
    """Format one headline as a few lines of Telegram-friendly HTML."""
    # escape() turns characters like < and & into safe codes, so a headline
    # containing them can't break Telegram's HTML formatting.
    title = escape(headline["title"], quote=False)

    # 🔥 marks a story that more than one outlet is covering.
    if len(headline["covered_by"]) > 1:
        title = "🔥 " + title

    lines = [f"{number}. <b>{title}</b>"]
    if headline["blurb"]:
        lines.append(f"<i>{escape(headline['blurb'], quote=False)}</i>")
    lines.append(f"— {' · '.join(headline['covered_by'])}")
    return "\n".join(lines)


def format_section(heading, headlines):
    """Build one section of the brief, e.g. the Singapore headlines."""
    if not headlines:
        return f"<b>{heading}</b>\nCouldn't load headlines today."

    lines = [format_headline(i, h) for i, h in enumerate(headlines, start=1)]
    return f"<b>{heading}</b>\n\n" + "\n\n".join(lines)


def link_buttons(flag, headlines):
    """One row of "read more" buttons for a section: [🇸🇬 1] [🇸🇬 2] [🇸🇬 3]"""
    return [{"text": f"{flag} {i}", "url": h["link"]} for i, h in enumerate(headlines, start=1)]


def fetch_brief_headlines(skip_titles=()):
    """
    Fetch today's headlines for every section.

    Returns a dictionary like:
        {"singapore": [...], "world": [...], "failed": ["Reuters"]}
    where "failed" lists any news sources that couldn't be reached.
    """
    singapore, singapore_failed = get_headlines(SINGAPORE_FEEDS, HEADLINES_PER_SECTION, skip_titles)
    world, world_failed = get_headlines(WORLD_FEEDS, HEADLINES_PER_SECTION, skip_titles)
    return {"singapore": singapore, "world": world, "failed": singapore_failed + world_failed}


def all_headlines(brief_headlines):
    """Every headline in the brief, as one list: Singapore first, then world."""
    return [h for key in SECTIONS for h in brief_headlines[key]]


def format_brief(today, brief_headlines, extra_sections=()):
    """
    Put the whole message together.

    `extra_sections` are optional extra bits of text (like the Sunday recap or
    your streak) that go after the headlines. To add a new feature, write a
    function that returns its text and pass it in here.

    Returns two things: the message text and its buttons.
    """
    sections = [f"☀️ <b>TLDR Daily</b> · {today:%A, %d %B %Y}"]
    for key, (heading, _) in SECTIONS.items():
        sections.append(format_section(heading, brief_headlines[key]))
    sections.extend(section for section in extra_sections if section)

    footer = []
    if any(len(h["covered_by"]) > 1 for h in all_headlines(brief_headlines)):
        footer.append("🔥 = covered by multiple outlets")
    if brief_headlines["failed"]:
        footer.append(f"⚠️ Couldn't reach: {', '.join(brief_headlines['failed'])}")
    if footer:
        sections.append("<i>" + "\n".join(footer) + "</i>")

    buttons = [link_buttons(flag, brief_headlines[key]) for key, (_, flag) in SECTIONS.items()]
    buttons = [row for row in buttons if row]  # drop empty rows

    return "\n\n".join(sections), buttons
