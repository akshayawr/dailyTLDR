"""Tests for history.py. Run them with:  pytest"""

from datetime import date

from history import add_today, load_history, recently_sent_titles, save_history


def test_missing_history_file_means_empty_history(tmp_path):
    # tmp_path is a throwaway folder pytest gives us, so tests don't touch real files.
    assert load_history(tmp_path / "does_not_exist.json") == {}


def test_history_can_be_saved_and_loaded(tmp_path):
    path = str(tmp_path / "data" / "history.json")
    save_history(path, {"2026-12-08": ["Headline"]})
    assert load_history(path) == {"2026-12-08": ["Headline"]}


def test_old_days_are_forgotten():
    history = {"2026-11-20": ["Very old"], "2026-12-07": ["Yesterday"]}

    history = add_today(history, date(2026, 12, 8), ["Today"])

    assert recently_sent_titles(history) == {"Yesterday", "Today"}
