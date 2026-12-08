"""Tests for tldr/services/telegram_api.py. Run them with:  pytest"""

import pytest
import requests

from tldr.services import telegram_api
from tldr.services.telegram_api import TelegramError, call


class FakeResponse:
    def __init__(self, status=200, result=None):
        self.status_code = status
        self.ok = status == 200
        self.text = "error details"
        self._result = result

    def json(self):
        return {"ok": self.ok, "result": self._result}


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    monkeypatch.setattr(telegram_api.time, "sleep", lambda seconds: None)


def fake_post(monkeypatch, outcomes):
    """Make requests.post return (or raise) each of `outcomes` in turn. Returns the call counter."""
    calls = []

    def post(url, json, timeout):
        outcome = outcomes[len(calls)]
        calls.append(url)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(telegram_api.requests, "post", post)
    return calls


def test_dropped_connection_is_retried(monkeypatch):
    calls = fake_post(monkeypatch, [requests.ConnectionError("reset"), FakeResponse(result={"ok": 1})])
    assert call("token", "setMyCommands", {}) == {"ok": 1}
    assert len(calls) == 2


def test_gives_up_after_three_tries(monkeypatch):
    calls = fake_post(monkeypatch, [requests.ConnectionError("reset")] * 3)
    with pytest.raises(requests.ConnectionError):
        call("token", "setMyCommands", {})
    assert len(calls) == 3


def test_telegram_errors_are_not_retried(monkeypatch):
    calls = fake_post(monkeypatch, [FakeResponse(status=403)])
    with pytest.raises(TelegramError) as error:
        call("token", "sendMessage", {})
    assert error.value.status == 403
    assert len(calls) == 1
