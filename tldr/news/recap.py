"""
The Sunday "week in review": the biggest stories of the past week.

It doesn't fetch anything new. It looks back through the history of headlines
the bot already sent (see tldr/services/history.py) and picks the ones that the most
outlets covered, since those were probably the week's biggest stories.
"""

from datetime import date, timedelta
from html import escape

from tldr.news.fetch import same_story

STORIES_IN_RECAP = 5


def stories_of_the_week(history, today, how_many=STORIES_IN_RECAP):
    """
    The week's biggest stories (not counting today's), biggest first. Each is a
    story from the history, plus the day it was sent ("sent_on").
    """
    week_ago = today - timedelta(days=7)

    # Gather every headline sent in the last 7 days, noting the day it was sent.
    stories = []
    for day, sent in history.items():
        sent_on = date.fromisoformat(day)
        if not (week_ago < sent_on < today):
            continue
        for item in sent:
            # Old history files stored only the title (no link), so we skip those.
            if isinstance(item, dict):
                stories.append({**item, "sent_on": sent_on})

    # Most-covered first. For stories with equal coverage, the newest comes first.
    stories.sort(key=lambda story: (len(story["covered_by"]), story["sent_on"]), reverse=True)

    picked = []
    for story in stories:
        if len(picked) == how_many:
            break
        # A big story can appear on several days with different headlines - show it once.
        if any(same_story(story["title"], chosen["title"]) for chosen in picked):
            continue
        picked.append(story)
    return picked


def week_in_review_section(history, today):
    """
    Build the recap section, or return "" if there's nothing to show yet.
    `today` is a date object.
    """
    picked = stories_of_the_week(history, today)
    if not picked:
        return ""

    lines = ["<b>📅 Week in review</b>"]
    for story in picked:
        title = escape(story["title"], quote=False)
        link = escape(story["link"], quote=True)
        fire = "🔥 " if len(story["covered_by"]) > 1 else ""
        lines.append(f'• {fire}<a href="{link}">{title}</a> <i>({story["sent_on"]:%a})</i>')
    return "\n".join(lines)
