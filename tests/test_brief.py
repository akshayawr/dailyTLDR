"""Tests for the message formatting in tldr/news/brief.py and jobs/daily.py. Run them with:  pytest"""

from datetime import date

from tldr.news.brief import format_brief, format_headline
from jobs.daily import failure_alert


def headline(title, *outlets, blurb=""):
    return {"title": title, "blurb": blurb, "link": "https://example.com", "covered_by": list(outlets)}


def test_headline_html_characters_are_escaped():
    text = format_headline(1, headline("Profits <up> & rising", "CNA"))
    assert "Profits &lt;up&gt; &amp; rising" in text


def test_multi_outlet_story_gets_fire_emoji():
    text = format_headline(1, headline("Big story", "CNA", "Straits Times", blurb="Something happened."))
    assert "🔥 Big story" in text


def test_outlets_are_only_listed_under_each_story_when_asked():
    story = headline("Big story", "CNA", "Straits Times", blurb="Something happened.")
    assert format_headline(1, story) == "1. <b>🔥 Big story</b>\n<i>Something happened.</i>"
    assert "— CNA · Straits Times 🔒" in format_headline(1, story, show_outlets=True)


def test_brief_credits_each_outlet_once_at_the_bottom():
    headlines = {"singapore": [headline("A", "CNA", "Straits Times"), headline("B", "CNA")],
                 "world": [headline("C", "BBC")], "failed": []}
    text, _ = format_brief(date(2026, 12, 8), headlines)
    assert text.count("CNA") == 1
    assert "From CNA, Straits Times, BBC" in text


def test_brief_has_both_sections_and_a_button_row_for_each():
    headlines = {
        "singapore": [headline("MRT fares to rise", "CNA")],
        "world": [headline("Storm hits coast", "BBC"), headline("Talks resume", "Reuters")],
        "failed": [],
    }

    text, buttons = format_brief(date(2026, 12, 8), headlines)

    assert "Tuesday, 08 December 2026" in text
    assert "MRT fares to rise" in text and "Storm hits coast" in text
    assert [[b["text"] for b in row] for row in buttons] == [["🇸🇬 1"], ["🌍 1", "🌍 2"]]


def test_extra_sections_and_unreachable_sources_are_shown():
    headlines = {"singapore": [], "world": [], "failed": ["Reuters"]}

    text, _ = format_brief(date(2026, 12, 8), headlines, ["✍️ 3-day streak", ""])

    assert "✍️ 3-day streak" in text
    assert "Couldn't reach: Reuters" in text


def test_failure_alert_never_includes_error_details():
    # Error messages can contain the request URL, which includes the bot token.
    error = RuntimeError("https://api.telegram.org/botSECRET-TOKEN/sendMessage")
    assert "SECRET-TOKEN" not in failure_alert(error)


def test_greeting_with_and_without_a_name():
    from tldr.news.brief import greeting
    assert greeting(date(2026, 12, 9), "Akshaya") == "☀️ <b>Hi Akshaya!</b>\nHere's your TLDR Daily for Wednesday, 09 December 2026."
    assert greeting(date(2026, 12, 9)) == "☀️ <b>TLDR Daily</b> · Wednesday, 09 December 2026"
    assert "&lt;b&gt;" in greeting(date(2026, 12, 9), "<b>")  # names can't break the formatting
