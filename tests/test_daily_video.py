"""
Tests for the daily video (jobs/daily_video.py): who gets it in place of the 10 AM
brief, what's sent at 9 PM, and what happens when the video can't be made.

Gemini, the video and Telegram are replaced with fakes. Run them with:  pytest
"""

import json
from datetime import date, datetime

import pytest

from jobs import daily, evening
from jobs import daily_video as job
from tldr.bot import commands, episodes
from tldr.news import podcast
from tldr.services import storage, telegram_api
from tests.fakes import FakeRedis

OWNER, OTHER = "111", "222"
TUESDAY, SUNDAY = date(2026, 12, 22), date(2026, 12, 27)
DAY = TUESDAY.isoformat()


def story(title, outlets=("CNA",)):
    return {"title": title, "blurb": f"About {title}.", "link": f"https://news.example/{title.replace(' ', '-')}",
            "source": outlets[0], "covered_by": list(outlets), "tags": []}


SHARED = {"singapore": [story("MRT fares rise"), story("HDB flats launch", ("CNA", "Straits Times")), story("Rain all week")],
          "world": [story("Fed holds rates", ("BBC", "Guardian")), story("Storm hits Manila", ("BBC",)), story("Chess final")],
          "failed": []}


def clock(day, hour):
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(day.year, day.month, day.day, hour, 5, tzinfo=tz)
    return Clock


@pytest.fixture
def db(monkeypatch):
    db = FakeRedis()
    monkeypatch.setattr(storage, "connect", lambda: db)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "t")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", OWNER)
    for name in ("DRY_RUN", "FORCE", "RECAP", "GITHUB_OUTPUT", "DAILY_RUN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(daily, "PAUSE_BETWEEN_SUBSCRIBERS", 0)
    return db


# --- Who gets it ---------------------------------------------------------------------------

def test_everyone_gets_it_except_on_sundays(monkeypatch):
    assert episodes.gets_daily_video(OWNER, OWNER, TUESDAY)
    assert episodes.gets_daily_video(OTHER, OWNER, TUESDAY)
    assert not episodes.gets_daily_video(OTHER, OWNER, SUNDAY)
    monkeypatch.setattr(episodes, "DAILY_VIDEO_TO_EVERYONE", False)  # just you
    assert episodes.gets_daily_video(int(OWNER), OWNER, TUESDAY)  # chat IDs can come as numbers
    assert not episodes.gets_daily_video(OTHER, OWNER, TUESDAY)
    assert not episodes.gets_daily_video(OWNER, OWNER, SUNDAY)


# --- 10 AM: your brief is kept for the video -------------------------------------------------

@pytest.fixture
def morning(monkeypatch, db):
    """Runs the 10 AM brief on a given day. Returns what it sent, as (chat, text)."""
    sent = []
    monkeypatch.setattr(daily, "send_message", lambda token, chat, text, buttons=None: sent.append((chat, text)))
    monkeypatch.setattr(daily, "load_history", lambda path: {})
    monkeypatch.setattr(daily, "save_history", lambda path, history: None)
    monkeypatch.setattr(daily, "fetch_shared_brief", lambda *args: (json.loads(json.dumps(SHARED)), []))
    monkeypatch.setattr(daily, "save_articles_for_ask", lambda *args: None)
    storage.subscribe(db, OTHER)

    def run(day):
        monkeypatch.setattr(daily, "datetime", clock(day, 10))
        daily.main()
        return sent
    return run


def test_the_brief_waits_for_the_video(db, morning):
    assert morning(TUESDAY) == []
    for chat_id in (OWNER, OTHER):
        held = storage.load_held_brief(db, chat_id, DAY)
        assert "MRT fares rise" in held["text"] and held["buttons"]
    assert storage.load_brief(db, DAY)  # the website and /today still have today's brief
    assert storage.get_waiting(db, OTHER) is None  # the recall question comes with the video


def test_if_its_just_you_everyone_else_gets_the_brief_at_10(monkeypatch, db, morning):
    monkeypatch.setattr(episodes, "DAILY_VIDEO_TO_EVERYONE", False)
    assert [chat for chat, _ in morning(TUESDAY)] == [OTHER]
    assert storage.load_held_brief(db, OTHER, DAY) is None


def test_on_sundays_you_get_the_brief_as_usual(db, morning):
    sent = morning(SUNDAY)
    assert sorted(chat for chat, _ in sent) == [OWNER, OTHER]
    assert storage.load_held_brief(db, OWNER, SUNDAY.isoformat()) is None


# --- 9 PM: the evening job starts it ---------------------------------------------------------

@pytest.mark.parametrize("day, asked", [(TUESDAY, True), (SUNDAY, False)])
def test_the_evening_job_asks_for_the_video_except_on_sundays(monkeypatch, db, tmp_path, day, asked):
    output = tmp_path / "output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    monkeypatch.setattr(evening, "datetime", clock(day, 21))
    monkeypatch.setattr(storage, "load_subscribers", lambda db: [OWNER])
    evening.main()
    assert (output.exists() and "video=yes" in output.read_text()) == asked


# --- Making and sending it -------------------------------------------------------------------

@pytest.fixture
def evening_run(monkeypatch, db):
    """Runs the video job as the evening job would. Returns everything sent, as (what, chat, details)."""
    sent = []
    storage.subscribe(db, OWNER)
    storage.subscribe(db, OTHER)
    storage.save_brief(db, DAY, SHARED)
    storage.hold_brief(db, OWNER, DAY, "Your brief", [[{"text": "🇸🇬 1", "callback_data": "x"}]])

    def send_video(token, chat, video, caption, seconds, width, height, silent=False, buttons=None):
        sent.append(("video", chat, {"file": video, "caption": caption, "buttons": buttons}))
        return {"video": {"file_id": "video-id"}}
    monkeypatch.setattr(job, "send_video", send_video)
    monkeypatch.setattr(job, "send_message", lambda token, chat, text: sent.append(("alert", chat, text)))
    monkeypatch.setattr(episodes, "send_message", lambda token, chat, text, buttons=None: sent.append(("brief", chat, text)))
    monkeypatch.setattr(job, "load_history", lambda path: {})
    monkeypatch.setattr(job, "datetime", clock(TUESDAY, 21))
    monkeypatch.setattr(job, "make_daily_video", lambda history, today, stories: (b"mp4", 70.0, []))
    monkeypatch.setenv("DAILY_RUN", "1")

    def run():
        job.main()
        return sent
    return run


def test_todays_top_two_singapore_and_world_stories(db):
    stories = job.todays_stories(db, {}, TUESDAY)
    assert stories == []  # no brief today, no video
    storage.save_brief(db, DAY, SHARED)
    stories = job.todays_stories(db, {}, TUESDAY)
    assert [s["title"] for s in stories] == ["MRT fares rise", "HDB flats launch", "Fed holds rates", "Storm hits Manila"]
    assert all(s["sent_on"] == TUESDAY for s in stories)


def test_the_video_comes_with_a_recall_question_and_the_brief_button(db, evening_run):
    sent = evening_run()
    assert [(what, chat) for what, chat, _ in sent] == [("video", OWNER), ("video", OTHER)]
    video = sent[0][2]
    assert video["file"] == b"mp4"
    assert video["buttons"] == [[{"text": "📰 Read today's brief", "callback_data": f"brief:{DAY}"}]]
    # The most widely covered of the 4 stories in the video (the first, if there's a tie)
    assert "Quick recall" in video["caption"] and "HDB flats launch" in video["caption"]
    question = storage.get_waiting(db, OWNER)
    assert question["kind"] == "recall" and question["headline"]["title"] == "HDB flats launch"
    assert storage.load_daily_video(db, DAY) == "sent"


def test_a_second_trigger_doesnt_send_it_again(db, evening_run):
    evening_run()
    assert len(evening_run()) == 2


def test_the_file_is_uploaded_once(db, evening_run):
    sent = evening_run()
    assert [details["file"] for _, _, details in sent] == [b"mp4", "video-id"]


def test_one_question_at_a_time(db, evening_run):
    question = {"kind": "deep_read", "headline": {"title": "Picked story"}}
    storage.set_waiting(db, OTHER, question)  # tonight's check-in got there first
    sent = evening_run()
    captions = {chat: details["caption"] for _, chat, details in sent}
    assert "Quick recall" in captions[OWNER] and "Quick recall" not in captions[OTHER]
    assert storage.get_waiting(db, OTHER) == question


def test_no_video_means_you_get_the_brief_instead(monkeypatch, db, evening_run):
    def broken(*args):
        raise RuntimeError("secret details")
    monkeypatch.setattr(job, "make_daily_video", broken)
    sent = []
    monkeypatch.setattr(job, "send_message", lambda token, chat, text: sent.append(("alert", chat, text)))
    monkeypatch.setattr(episodes, "send_message", lambda token, chat, text, buttons=None: sent.append(("brief", chat, text)))
    with pytest.raises(RuntimeError):
        job.main()
    # Only you had a brief kept in these tests, so only you get one
    assert [(what, chat) for what, chat, _ in sent] == [("alert", OWNER), ("brief", OWNER)]
    assert "No daily video today" in sent[0][2] and "secret" not in sent[0][2]
    assert sent[1][2] == job.FALLBACK_NOTE + "Your brief"
    assert storage.load_daily_video(db, DAY) == "failed"


def test_no_brief_today_means_no_video(db, evening_run):
    db.delete(f"brief:{DAY}")
    sent = evening_run()
    assert [(what, chat) for what, chat, _ in sent] == [("alert", OWNER)]
    assert "no brief" in sent[0][2]


def test_not_on_sundays(monkeypatch, db, evening_run):
    monkeypatch.setattr(job, "datetime", clock(SUNDAY, 21))
    assert evening_run() == []


def test_running_it_by_hand_is_only_a_test(monkeypatch, db, evening_run):
    monkeypatch.delenv("DAILY_RUN")
    assert [chat for _, chat, _ in evening_run()] == [OWNER]
    assert storage.load_daily_video(db, DAY) is None  # so the evening's real run still happens


def test_the_daily_show_uses_its_own_models_and_length():
    daily_instructions = podcast.writer_instructions("daily")
    assert "150 to 200 words" in daily_instructions and "See you tomorrow!" in daily_instructions
    assert "330 to 420 words" in podcast.WRITER_INSTRUCTIONS and "{" not in podcast.WRITER_INSTRUCTIONS
    assert podcast.SHOWS["daily"]["writing_models"][0] != podcast.SHOWS["sunday"]["writing_models"][0]
    assert podcast.SHOWS["daily"]["voice_models"][0] != podcast.SHOWS["sunday"]["voice_models"][0]


# --- The 📰 button ------------------------------------------------------------------------------

@pytest.fixture
def tap(monkeypatch, db):
    """Taps the 📰 button for a day. Returns (the popup, what was sent)."""
    sent, popups = [], []
    monkeypatch.setattr(episodes, "send_message", lambda token, chat, text, buttons=None: sent.append(text))
    monkeypatch.setattr(commands, "send_message", lambda token, chat, text, buttons=None: sent.append(text))
    monkeypatch.setattr(commands, "answer_button", lambda token, callback_id, text=None: popups.append(text))
    monkeypatch.setattr(commands, "today_in_singapore", lambda: TUESDAY)

    def tap(day):
        sent.clear(), popups.clear()
        callback = {"id": "1", "data": episodes.read_brief_buttons(day)[0][0]["callback_data"],
                    "message": {"chat": {"id": int(OWNER)}}}
        commands.handle_button(callback, db, "t")
        return popups[0], list(sent)
    return tap


def test_the_button_sends_the_brief(db, tap):
    storage.hold_brief(db, int(OWNER), DAY, "Your brief", [])
    assert tap(DAY) == (None, ["Your brief"])


def test_the_button_sends_todays_brief_even_if_none_was_kept(db, tap):
    storage.save_brief(db, DAY, SHARED)
    popup, sent = tap(DAY)
    assert popup is None and "MRT fares rise" in sent[0]


def test_the_button_on_an_old_video(db, tap):
    assert tap("2026-12-01") == ("That brief is too old now (I keep them for 8 days).", [])


# --- Telegram -------------------------------------------------------------------------------------

def test_buttons_under_an_uploaded_video_are_sent_as_json(monkeypatch):
    calls = []
    monkeypatch.setattr(telegram_api, "call", lambda token, method, data, files=None: calls.append((data, files)))
    buttons = [[{"text": "📰", "callback_data": "brief:x"}]]
    telegram_api.send_video("t", 1, b"mp4", "c", 70, 1080, 1920, buttons=buttons)
    telegram_api.send_video("t", 1, "file-id", "c", 70, 1080, 1920, buttons=buttons)
    assert json.loads(calls[0][0]["reply_markup"]) == {"inline_keyboard": buttons}
    assert calls[1][0]["reply_markup"] == {"inline_keyboard": buttons}


# --- Picking a story from the evening brief --------------------------------------------------

def test_a_story_picked_after_the_check_in_is_asked_about_the_next_evening(monkeypatch, db):
    sent = []
    monkeypatch.setattr(evening, "send_message", lambda token, chat, text, buttons=None: sent.append(text))
    monkeypatch.setattr(storage, "load_subscribers", lambda db: [OWNER])
    picked = story("MRT fares rise")
    storage.save_pick(db, OWNER, DAY, picked)  # picked at 9:30 PM, after the check-in
    monkeypatch.setattr(evening, "datetime", clock(date(2026, 12, 23), 21))
    evening.main()
    assert len(sent) == 1 and "Last night you picked" in sent[0] and "MRT fares rise" in sent[0]
    assert storage.get_waiting(db, OWNER)["kind"] == "deep_read"


def test_a_story_already_asked_about_isnt_asked_again(monkeypatch, db):
    sent = []
    monkeypatch.setattr(evening, "send_message", lambda token, chat, text, buttons=None: sent.append(text))
    monkeypatch.setattr(storage, "load_subscribers", lambda db: [OWNER])
    storage.save_pick(db, OWNER, DAY, story("MRT fares rise"))
    storage.mark_checkin_sent(db, OWNER, DAY)  # picked in the morning, and asked about that evening
    monkeypatch.setattr(evening, "datetime", clock(date(2026, 12, 23), 21))
    evening.main()
    assert sent == []


@pytest.mark.parametrize("hour, when", [(11, "9 PM to"), (21, "9 PM tomorrow")])
def test_picking_says_when_the_check_in_comes(monkeypatch, db, hour, when):
    sent = []
    storage.save_brief(db, DAY, SHARED)
    monkeypatch.setattr(commands, "send_message", lambda token, chat, text, buttons=None: sent.append(text))
    monkeypatch.setattr(commands, "today_in_singapore", lambda: TUESDAY)
    monkeypatch.setattr(commands, "datetime", clock(TUESDAY, hour))
    commands.save_pick(OWNER, db, "t", "singapore", 0)
    assert f"I'll check in at {when}" in sent[0]


def test_the_bot_describes_the_video():
    assert "one-minute video" in commands.HELP_TEXT and "On Sundays" in commands.HELP_TEXT
