"""
Tests for tldr/bot/commands.py: what the bot replies to messages and button taps.

These use a fake database and a fake Telegram (see fakes.py), so we can
check whole conversations without the internet or sending real messages.
Run them with:  pytest
"""

from datetime import date

import pytest

from tldr.bot import commands as bot
from tldr.services import storage
from tests.fakes import FakeRedis, FakeTelegram

OWNER = 111
STRANGER = 999
TODAY = date(2026, 12, 10)

STORY = {"title": "Budget 2027 announced", "blurb": "Ministers unveiled new grants.",
         "link": "https://example.com/budget", "covered_by": ["CNA", "Straits Times"]}


@pytest.fixture
def db():
    return FakeRedis()


@pytest.fixture
def telegram(monkeypatch):
    """Swap the real Telegram functions in the bot's code for the fake ones."""
    fake = FakeTelegram()
    monkeypatch.setattr(bot, "send_message", fake.send_message)
    monkeypatch.setattr(bot, "answer_button", fake.answer_button)
    monkeypatch.setattr(bot, "send_typing", fake.send_typing)
    monkeypatch.setattr(bot, "today_in_singapore", lambda: TODAY)
    # Pretend every article's opening paragraph is this, instead of downloading it.
    monkeypatch.setattr(bot, "fetch_paragraphs", lambda url, skip_text="": ["The article's first paragraph."])
    return fake


def message(text, chat_id=OWNER):
    """A pretend Telegram update for a text message."""
    return {"message": {"chat": {"id": chat_id}, "text": text}}


def button_tap(data, chat_id=OWNER):
    """A pretend Telegram update for a button tap."""
    return {"callback_query": {"id": "tap-1", "data": data, "message": {"chat": {"id": chat_id}}}}


def send(update, db):
    bot.handle_update(update, db, "fake-token", str(OWNER))


# --- Subscribing -------------------------------------------------------------------

def test_start_subscribes_a_new_person(db, telegram):
    send(message("/start", chat_id=STRANGER), db)
    assert storage.is_subscribed(db, STRANGER)
    assert "You're subscribed" in telegram.last_text


def test_start_when_already_subscribed(db, telegram):
    send(message("/start", chat_id=STRANGER), db)
    send(message("/start", chat_id=STRANGER), db)
    assert "already subscribed" in telegram.last_text


def test_start_when_the_bot_is_full(db, telegram):
    for n in range(bot.MAX_SUBSCRIBERS):
        storage.subscribe(db, n)
    send(message("/start", chat_id=STRANGER), db)
    assert not storage.is_subscribed(db, STRANGER)
    assert "full" in telegram.last_text


def test_stop_unsubscribes_and_deletes_their_data(db, telegram):
    send({"message": {"chat": {"id": STRANGER}, "from": {"first_name": "Sam"}, "text": "/start"}}, db)
    send(message("/follow Fed", chat_id=STRANGER), db)

    send(message("/stop", chat_id=STRANGER), db)

    assert not storage.is_subscribed(db, STRANGER)
    assert storage.load_name(db, STRANGER) is None
    assert storage.load_follows(db, STRANGER) == []


def test_owner_cannot_stop(db, telegram):
    send(message("/stop"), db)
    assert "owner" in telegram.last_text


def test_everyones_data_is_separate(db, telegram):
    send(message("/follow Fed"), db)
    send(message("/follow Nvidia", chat_id=STRANGER), db)
    assert storage.load_follows(db, OWNER) == ["Fed"]
    assert storage.load_follows(db, STRANGER) == ["Nvidia"]


def test_group_chats_are_ignored(db, telegram):
    send({"message": {"chat": {"id": -100, "type": "group"}, "text": "/today"}}, db)
    assert telegram.sent == []


# --- Commands -------------------------------------------------------------------

def test_help_lists_the_commands(db, telegram):
    send(message("/help"), db)
    for name, _ in bot.COMMANDS + bot.MORE_COMMANDS:
        assert name == "help" or f"/{name} - " in telegram.last_text


def test_unknown_commands_show_help(db, telegram):
    send(message("/banana"), db)
    assert telegram.last_text == bot.HELP_TEXT


def test_today_resends_todays_brief(db, telegram):
    storage.save_brief(db, TODAY.isoformat(), {"singapore": [STORY], "world": [], "failed": []})
    send(message("/today"), db)
    assert "Budget 2027 announced" in telegram.last_text


def test_streak_with_no_takeaways(db, telegram):
    send(message("/streak"), db)
    assert "No streak yet" in telegram.last_text


# --- Recall: answering a question ------------------------------------------------

def test_answering_a_recall_question_saves_it_and_shows_the_summary(db, telegram):
    storage.set_waiting(db, OWNER, {"kind": "recall", "headline": STORY})

    send(message("The government gave out more grants"), db)

    saved = storage.load_takeaways(db, OWNER)
    assert saved[0]["text"] == "The government gave out more grants"
    assert saved[0]["date"] == "2026-12-10"
    assert "The article's first paragraph." in telegram.last_text
    assert "1-day streak" in telegram.last_text
    assert storage.get_waiting(db, OWNER) is None  # the question is answered


def test_text_when_nothing_was_asked_gets_a_hint(db, telegram):
    send(message("hello"), db)
    assert storage.load_takeaways(db, OWNER) == []
    assert "/help" in telegram.last_text


def test_skip_button_clears_the_question(db, telegram):
    storage.set_waiting(db, OWNER, {"kind": "recall", "headline": STORY})

    send(button_tap("skip"), db)

    assert storage.get_waiting(db, OWNER) is None
    assert telegram.button_answers == ["No worries, skipped 👍"]


# --- Picking a story to read properly -------------------------------------------

def test_pick_button_offers_todays_stories(db, telegram):
    storage.save_brief(db, TODAY.isoformat(), {"singapore": [STORY], "world": [STORY, STORY], "failed": []})

    send(button_tap("pick"), db)

    labels = [[b["text"] for b in row] for row in telegram.last_buttons]
    assert labels == [["🇸🇬 1"], ["🌍 1", "🌍 2"]]


def test_choosing_a_story_saves_the_pick(db, telegram):
    storage.save_brief(db, TODAY.isoformat(), {"singapore": [STORY], "world": [], "failed": []})

    send(button_tap("pick:singapore:0"), db)

    assert storage.load_pick(db, OWNER, TODAY.isoformat())["title"] == "Budget 2027 announced"
    assert bot.CHECKIN_TIME in telegram.last_text


def test_choosing_a_story_from_an_expired_brief(db, telegram):
    send(button_tap("pick:world:2"), db)
    assert "expired" in telegram.last_text


# --- The evening check-in is only sent once a day -------------------------------

def test_checkin_is_remembered_per_day(db):
    assert not storage.checkin_sent(db, OWNER, "2026-12-10")
    storage.mark_checkin_sent(db, OWNER, "2026-12-10")
    assert storage.checkin_sent(db, OWNER, "2026-12-10")
    assert not storage.checkin_sent(db, OWNER, "2026-12-11")


# --- Following topics ------------------------------------------------------------

def test_follow_a_topic(db, telegram):
    send(message("/follow Fed"), db)
    assert storage.load_follows(db, OWNER) == ["Fed"]
    assert "Following <b>Fed</b>" in telegram.last_text


def test_follow_the_same_topic_twice(db, telegram):
    send(message("/follow Fed"), db)
    send(message("/follow fed"), db)
    assert storage.load_follows(db, OWNER) == ["Fed"]
    assert "already following" in telegram.last_text


def test_follow_with_no_topic_lists_your_topics(db, telegram):
    storage.save_follows(db, OWNER, ["Fed", "Nvidia"])
    send(message("/follow"), db)
    assert "<b>Fed</b>, <b>Nvidia</b>" in telegram.last_text


def test_follow_limit(db, telegram):
    storage.save_follows(db, OWNER, [f"topic {n}" for n in range(bot.MAX_FOLLOWS)])
    send(message("/follow one more"), db)
    assert len(storage.load_follows(db, OWNER)) == bot.MAX_FOLLOWS
    assert "/unfollow" in telegram.last_text


def test_unfollow_a_topic(db, telegram):
    storage.save_follows(db, OWNER, ["Fed", "Nvidia"])
    send(message("/unfollow fed"), db)
    assert storage.load_follows(db, OWNER) == ["Nvidia"]


# --- Saving for later, /saved, /stats, /light -----------------------------------------

def test_save_button_offers_todays_stories(db, telegram):
    storage.save_brief(db, TODAY.isoformat(), {"singapore": [STORY], "world": [], "failed": []})
    send(button_tap("save"), db)
    assert telegram.last_buttons == [[{"text": "🇸🇬 1", "callback_data": "save:singapore:0"}]]


def test_saving_a_story_from_the_brief(db, telegram):
    story = {**STORY, "source": "CNA"}
    storage.save_brief(db, TODAY.isoformat(), {"singapore": [story], "world": [], "failed": []})

    send(button_tap("save:singapore:0"), db)

    assert storage.load_saved(db, OWNER)[0]["title"] == "Budget 2027 announced"
    assert "Saved for later" in telegram.button_answers[-1]


def test_saved_list_and_ticking_off(db, telegram):
    storage.save_light(db, OWNER, [{**STORY, "source": "Good News Network"}])
    send(button_tap("save:light:0"), db)
    send(message("/saved"), db)
    assert "Budget 2027 announced" in telegram.last_text

    send(button_tap("done:1"), db)

    assert storage.load_saved(db, OWNER) == []


def test_light_command_shows_open_and_save_buttons(db, telegram, monkeypatch):
    monkeypatch.setattr(bot, "fetch_light_headlines", lambda n: [{**STORY, "source": "ST Life"}])

    send(message("/light"), db)

    assert "Lighter reads" in telegram.last_text
    assert telegram.last_buttons[1] == [{"text": "🔖 1", "callback_data": "save:light:0"}]
    assert storage.load_light(db, OWNER)[0]["title"] == "Budget 2027 announced"


def test_stats_command(db, telegram):
    send(message("/stats"), db)
    assert "📊 Your stats" in telegram.last_text


def test_today_shows_pick_and_save_buttons_when_brief_is_stored(db, telegram):
    storage.save_brief(db, TODAY.isoformat(), {"singapore": [STORY], "world": [], "failed": []})
    send(message("/today"), db)
    assert telegram.last_buttons[-1][1]["callback_data"] == "save"


# --- Tell me more ----------------------------------------------------------------

def test_tell_me_more_shows_the_article_opening(db, telegram):
    storage.save_brief(db, TODAY.isoformat(), {"singapore": [{**STORY, "source": "CNA"}], "world": [], "failed": []})

    send(button_tap(f"more:{TODAY.isoformat()}:singapore:0"), db)

    assert "Budget 2027 announced" in telegram.last_text
    assert "The article's first paragraph." in telegram.last_text
    open_button, save_button = telegram.last_buttons[0]
    assert open_button["url"] == "https://example.com/budget"
    assert save_button["callback_data"] == "save:singapore:0"


def test_tell_me_more_on_an_older_brief_has_no_save_button(db, telegram):
    storage.save_brief(db, "2026-12-09", {"singapore": [{**STORY, "source": "CNA"}], "world": [], "failed": []})
    send(button_tap("more:2026-12-09:singapore:0"), db)
    assert len(telegram.last_buttons[0]) == 1


def test_tell_me_more_on_an_expired_brief(db, telegram):
    send(button_tap("more:2026-12-01:world:0"), db)
    assert "too old" in telegram.last_text


def test_today_uses_tell_me_more_buttons_when_brief_is_stored(db, telegram):
    storage.save_brief(db, TODAY.isoformat(), {"singapore": [STORY], "world": [], "failed": []})
    send(message("/today"), db)
    assert telegram.last_buttons[0][0]["callback_data"] == f"more:{TODAY.isoformat()}:singapore:0"


# --- Your name ---------------------------------------------------------------------

def test_first_name_is_remembered_from_telegram(db, telegram):
    send({"message": {"chat": {"id": OWNER}, "from": {"first_name": "Akshaya"}, "text": "/help"}}, db)
    assert storage.load_name(db, OWNER) == "Akshaya"


def test_name_command_changes_it_and_it_sticks(db, telegram):
    send(message("/name Aks"), db)
    send({"message": {"chat": {"id": OWNER}, "from": {"first_name": "Akshaya"}, "text": "/help"}}, db)
    assert storage.load_name(db, OWNER) == "Aks"


def test_today_greets_you_by_name(db, telegram):
    storage.save_name(db, OWNER, "Akshaya")
    storage.save_brief(db, TODAY.isoformat(), {"singapore": [STORY], "world": [], "failed": []})
    send(message("/today"), db)
    assert telegram.last_text.startswith("☀️ <b>Hi Akshaya!</b>")


# --- Typing indicator and /admin --------------------------------------------------------

def test_slow_commands_show_typing_first(db, telegram, monkeypatch):
    monkeypatch.setattr(bot, "fetch_light_headlines", lambda n: [])
    send(message("/light"), db)
    assert telegram.typing == [OWNER]


def test_quick_commands_dont_show_typing(db, telegram):
    send(message("/help"), db)
    assert telegram.typing == []


def test_admin_shows_subscribers_and_activity(db, telegram):
    send(message("/start", chat_id=STRANGER), db)   # joins, and is active
    send(message("/start", chat_id=333), db)
    send(message("/stop", chat_id=333), db)         # joins and leaves
    storage.subscribe(db, OWNER)

    send(message("/admin"), db)

    text = telegram.last_text
    assert "Subscribers: <b>2</b>" in text
    assert "+2 joined · −1 left" in text
    assert "Active in the past 7 days: <b>2</b> (100% of subscribers)" in text  # 333 left, so isn't counted


def test_admin_is_owner_only(db, telegram):
    send(message("/admin", chat_id=STRANGER), db)
    assert telegram.last_text == bot.HELP_TEXT


def test_admin_is_only_in_the_owners_menu():
    assert "admin" not in [name for name, _ in bot.COMMANDS]
    assert "admin" in [name for name, _ in bot.OWNER_COMMANDS]


# --- 🧵 Follow this story ------------------------------------------------------------

def test_tell_me_more_offers_to_follow_the_story(db, telegram):
    storage.save_brief(db, TODAY.isoformat(), {"singapore": [{**STORY, "source": "CNA"}], "world": [], "failed": []})

    send(button_tap(f"more:{TODAY.isoformat()}:singapore:0"), db)

    assert telegram.last_buttons[1] == [{"text": "🧵 Follow this story",
                                         "callback_data": f"story:{TODAY.isoformat()}:singapore:0"}]


def test_following_a_story_then_stopping(db, telegram):
    storage.save_brief(db, TODAY.isoformat(), {"singapore": [{**STORY, "source": "CNA"}], "world": [], "failed": []})

    send(button_tap(f"story:{TODAY.isoformat()}:singapore:0"), db)
    assert storage.load_stories(db, OWNER)[0]["title"] == "Budget 2027 announced"
    assert "Following" in telegram.button_answers[-1]

    send(button_tap(f"more:{TODAY.isoformat()}:singapore:0"), db)
    assert telegram.last_buttons[1][0]["text"] == "🧵 Stop following this story"

    send(button_tap(f"story:{TODAY.isoformat()}:singapore:0"), db)
    assert storage.load_stories(db, OWNER) == []


def test_follow_lists_your_stories_with_stop_buttons(db, telegram):
    storage.save_stories(db, OWNER, [{"title": "A", "latest": "Budget 2027 announced",
                                      "since": "2026-12-09", "last_seen": "2026-12-10"}])

    send(message("/follow"), db)
    assert "Budget 2027 announced" in telegram.last_text
    assert telegram.last_buttons == [[{"text": "Stop following 1", "callback_data": "unstory:0"}]]

    send(button_tap("unstory:0"), db)
    assert storage.load_stories(db, OWNER) == []


def test_stop_deletes_followed_stories(db, telegram):
    storage.save_stories(db, STRANGER, [{"title": "A", "latest": "A", "since": "x", "last_seen": "x"}])
    send(message("/stop", chat_id=STRANGER), db)
    assert storage.load_stories(db, STRANGER) == []
