"""Tests for jobs/evening.py: when the evening check-ins are sent."""

from datetime import datetime

import pytest

from jobs import evening
from tldr.services import storage
from tests.fakes import FakeRedis

OWNER = 111
STORY = {"title": "Budget 2027 announced", "link": "https://example.com/budget"}


@pytest.fixture
def run(monkeypatch):
    """Returns run(hour), which runs the job at that hour and returns everything sent so far."""
    db, sent = FakeRedis(), []
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "token")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", str(OWNER))
    monkeypatch.delenv("FORCE", raising=False)
    monkeypatch.setattr(storage, "connect", lambda: db)
    monkeypatch.setattr(storage, "load_subscribers", lambda db: [OWNER])
    monkeypatch.setattr(evening, "send_message", lambda token, chat_id, *rest: sent.append(chat_id))

    def run(hour, picked=True):
        class Clock:
            @staticmethod
            def now(tz):
                return datetime(2026, 12, 13, hour, 5, tzinfo=tz)
        monkeypatch.setattr(evening, "datetime", Clock)
        if picked:
            storage.save_pick(db, OWNER, "2026-12-13", STORY)
        evening.main()
        return sent
    return run


def test_late_backup_runs_dont_check_in_during_the_afternoon(run):
    assert run(14) == []


def test_first_run_from_9pm_sends_and_later_ones_skip(run):
    assert run(21) == [OWNER]
    assert run(22) == [OWNER]


def test_picking_a_story_after_the_check_in_isnt_asked_about_straight_away(run):
    assert run(21, picked=False) == []
    assert run(22) == []


def test_force_sends_at_any_time(run, monkeypatch):
    monkeypatch.setenv("FORCE", "1")
    assert run(14) == [OWNER]
