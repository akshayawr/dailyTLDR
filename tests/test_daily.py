"""Tests for sending the daily brief to every subscriber (jobs/daily.py). Run them with:  pytest"""

import pytest

from jobs import daily
from tldr.services import storage
from tldr.news.brief import personalise
from tldr.services.telegram_api import TelegramError
from tests.fakes import FakeRedis, FakeTelegram

OWNER = "111"


@pytest.fixture
def telegram(monkeypatch):
    fake = FakeTelegram()
    monkeypatch.setattr(daily, "send_message", fake.send_message)
    monkeypatch.setattr(daily, "PAUSE_BETWEEN_SUBSCRIBERS", 0)  # no need to wait in tests
    return fake


def test_everyone_gets_their_brief(telegram):
    reached = []
    sent = daily.send_to_everyone(FakeRedis(), "t", OWNER, ["111", "222", "333"], reached.append)
    assert sent == 3 and reached == ["111", "222", "333"]


def test_someone_who_blocked_the_bot_is_unsubscribed(telegram):
    db = FakeRedis()
    for chat_id in ("111", "222"):
        storage.subscribe(db, chat_id)

    def send_one(chat_id):
        if chat_id == "222":
            raise TelegramError(403, "Forbidden: bot was blocked by the user")

    daily.send_to_everyone(db, "t", OWNER, ["111", "222"], send_one)

    assert storage.load_subscribers(db) == ["111"]
    assert telegram.sent == []  # not an error worth alerting you about


def test_other_errors_are_reported_to_the_owner_and_dont_stop_the_rest(telegram):
    reached = []

    def send_one(chat_id):
        if chat_id == "222":
            raise TelegramError(400, "Bad Request")
        reached.append(chat_id)

    daily.send_to_everyone(FakeRedis(), "t", OWNER, ["111", "222", "333"], send_one)

    assert reached == ["111", "333"]
    assert telegram.sent[0][0] == OWNER
    assert "couldn't reach 1 of 3" in telegram.sent[0][1]


def test_run_fails_if_the_owner_didnt_get_it(telegram):
    def send_one(chat_id):
        raise TelegramError(400, "Bad Request")

    with pytest.raises(TelegramError):
        daily.send_to_everyone(FakeRedis(), "t", OWNER, [OWNER], send_one)


def test_personalising_does_not_change_the_shared_brief():
    shared = {"singapore": [{"title": "Fed holds rates", "blurb": "", "link": "x", "covered_by": ["CNA"]}],
              "world": [], "failed": []}

    mine = personalise(shared, [], ["Fed"])
    theirs = personalise(shared, [], [])

    assert mine["singapore"][0]["followed"] == ["Fed"]
    assert theirs["singapore"][0]["followed"] == []
    assert "followed" not in shared["singapore"][0]


def test_story_news_is_remembered_after_the_brief(monkeypatch):
    from datetime import date
    db = FakeRedis()
    storage.save_stories(db, OWNER, [{"title": "Eisenkot in talks to broaden coalition",
                                      "latest": "Eisenkot in talks to broaden coalition",
                                      "since": "2026-12-08", "last_seen": "2026-12-08"}])
    news = {"title": "Eisenkot coalition deal with Lapid collapses", "blurb": "", "link": "x",
            "source": "BBC", "covered_by": ["BBC"]}
    headlines = {"singapore": [], "world": [], "stories": [news]}

    daily.remember_story_news(db, OWNER, headlines, date(2026, 12, 9))

    story = storage.load_stories(db, OWNER)[0]
    assert story["latest"] == news["title"] and story["last_seen"] == "2026-12-09"


# --- When the brief is sent -----------------------------------------------------------

def at(hour, minute=0):
    from datetime import datetime
    return datetime(2026, 12, 13, hour, minute, tzinfo=daily.SINGAPORE_TIME)


def test_late_backup_runs_dont_send_the_brief_in_the_middle_of_the_night():
    assert daily.reason_to_skip(at(5, 10), {}, force=None)
    assert daily.reason_to_skip(at(9, 59), {}, force=None)


def test_first_run_from_10am_sends_and_later_ones_skip():
    assert daily.reason_to_skip(at(10), {"2026-12-12": []}, force=None) is None
    assert daily.reason_to_skip(at(10, 37), {"2026-12-13": []}, force=None)


def test_force_always_sends():
    assert daily.reason_to_skip(at(3), {"2026-12-13": []}, force="1") is None
