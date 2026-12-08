"""Tests for tldr/services/history.py. Run them with:  pytest"""

from datetime import date

from tldr.services.history import add_today, load_history, recently_sent_titles, save_history


def headline(title):
    """Make a fake headline for testing."""
    return {"title": title, "blurb": "", "link": "https://example.com", "source": "CNA", "covered_by": ["CNA"]}


def test_missing_history_file_means_empty_history(tmp_path):
    # tmp_path is a throwaway folder pytest gives us, so tests don't touch real files.
    assert load_history(tmp_path / "does_not_exist.json") == {}


def test_history_can_be_saved_and_loaded(tmp_path):
    path = str(tmp_path / "data" / "history.json")
    history = add_today({}, date(2026, 12, 8), [headline("Headline")])

    save_history(path, history)

    assert load_history(path) == history


def test_old_days_are_forgotten():
    history = add_today({}, date(2026, 11, 20), [headline("Very old")])
    history = add_today(history, date(2026, 12, 7), [headline("Yesterday")])

    history = add_today(history, date(2026, 12, 8), [headline("Today")])

    assert recently_sent_titles(history) == {"Yesterday", "Today"}


def test_running_twice_in_one_day_keeps_both_runs():
    history = add_today({}, date(2026, 12, 8), [headline("Morning run")])
    history = add_today(history, date(2026, 12, 8), [headline("Manual test run")])

    assert recently_sent_titles(history) == {"Morning run", "Manual test run"}


def test_old_style_history_with_plain_titles_still_works():
    # History files from before the Sunday recap stored just the title text.
    history = {"2026-12-07": ["Old-style headline"]}
    history = add_today(history, date(2026, 12, 8), [headline("New-style headline")])

    assert recently_sent_titles(history) == {"Old-style headline", "New-style headline"}
