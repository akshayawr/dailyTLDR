"""Tests for the message formatting in main.py. Run them with:  pytest"""

from main import failure_alert, format_headline


def test_headline_html_characters_are_escaped():
    text = format_headline(1, {
        "title": "Profits <up> & rising",
        "blurb": "",
        "link": "https://example.com",
        "covered_by": ["CNA"],
    })
    assert "Profits &lt;up&gt; &amp; rising" in text


def test_multi_outlet_story_gets_fire_emoji():
    text = format_headline(1, {
        "title": "Big story",
        "blurb": "Something happened.",
        "link": "https://example.com",
        "covered_by": ["CNA", "Straits Times"],
    })
    assert "🔥 Big story" in text
    assert "CNA · Straits Times" in text


def test_failure_alert_never_includes_error_details():
    # Error messages can contain the request URL, which includes the bot token.
    error = RuntimeError("https://api.telegram.org/botSECRET-TOKEN/sendMessage")
    assert "SECRET-TOKEN" not in failure_alert(error)
