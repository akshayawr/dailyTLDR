"""Tests for the Sunday recap in tldr/news/recap.py. Run them with:  pytest"""

from datetime import date

from tldr.news.recap import week_in_review_section

SUNDAY = date(2026, 12, 13)


def story(title, *outlets):
    """Make a fake history entry for testing."""
    return {"title": title, "link": "https://example.com", "covered_by": list(outlets)}


def test_most_covered_stories_come_first():
    history = {
        "2026-12-08": [story("Small local story", "CNA")],
        "2026-12-09": [story("Budget 2027 announced in Parliament", "CNA", "Straits Times")],
    }

    recap = week_in_review_section(history, SUNDAY)

    assert recap.index("Budget 2027") < recap.index("Small local story")
    assert "🔥" in recap


def test_stories_older_than_a_week_are_left_out():
    history = {
        "2026-12-01": [story("Two weeks ago", "CNA")],
        "2026-12-10": [story("This week", "CNA")],
    }

    recap = week_in_review_section(history, SUNDAY)

    assert "This week" in recap
    assert "Two weeks ago" not in recap


def test_same_story_on_different_days_is_shown_once():
    history = {
        "2026-12-08": [story("Singapore GDP growth beats forecasts in third quarter", "CNA")],
        "2026-12-09": [story("Singapore third quarter GDP growth beats forecasts", "BBC")],
    }

    recap = week_in_review_section(history, SUNDAY)

    assert recap.count("GDP") == 1


def test_recap_shows_at_most_five_stories():
    titles = ["MRT fares to rise", "Haze returns this weekend", "Changi sees record travel",
              "Parliament debates housing grants", "Hawker centre opens in Punggol",
              "Rainy December forecast", "Bus routes changing in Tampines", "New library opens in Jurong"]
    history = {"2026-12-10": [story(title, "CNA") for title in titles]}

    recap = week_in_review_section(history, SUNDAY)

    assert recap.count("•") == 5


def test_no_recap_when_history_is_empty():
    assert week_in_review_section({}, SUNDAY) == ""
