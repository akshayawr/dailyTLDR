"""Tests for the reading list, /stats and /light. Run them with:  pytest"""

from datetime import date

from tldr.news import brief
from tldr.bot.reading_list import MAX_SAVED, add_story, reading_list_message, reminder_section, remove_story
from tldr.bot.stats import longest_streak, stats_message, top_tags

TODAY = date(2026, 12, 10)


def story(title, link=None, tags=()):
    return {"title": title, "blurb": "", "link": link or f"https://example.com/{title}",
            "source": "CNA", "covered_by": ["CNA"], "tags": list(tags)}


def takeaway(day, kind="recall", tags=()):
    return {"date": day, "kind": kind, "title": "A story", "link": "https://example.com",
            "text": "Something", "tags": list(tags)}


# --- 🔖 Reading list --------------------------------------------------------------

def test_saving_adds_to_the_front_with_a_new_id():
    saved, _ = add_story([], story("First"), TODAY)
    saved, message = add_story(saved, story("Second"), TODAY)
    assert [item["title"] for item in saved] == ["Second", "First"]
    assert [item["id"] for item in saved] == [2, 1]
    assert "Saved" in message


def test_saving_the_same_story_twice():
    saved, _ = add_story([], story("First"), TODAY)
    saved, message = add_story(saved, story("First"), TODAY)
    assert len(saved) == 1
    assert "already" in message


def test_reading_list_has_a_limit():
    saved = []
    for n in range(MAX_SAVED):
        saved, _ = add_story(saved, story(f"Story {n}"), TODAY)
    saved, message = add_story(saved, story("One too many"), TODAY)
    assert len(saved) == MAX_SAVED
    assert "full" in message


def test_ticking_off_a_story():
    saved, _ = add_story([], story("First"), TODAY)
    saved, _ = add_story(saved, story("Second"), TODAY)
    assert [item["title"] for item in remove_story(saved, 1)] == ["Second"]


def test_reading_list_message_has_a_tick_button_per_story():
    saved = []
    for n in range(7):
        saved, _ = add_story(saved, story(f"Story {n}"), TODAY)
    text, rows = reading_list_message(saved)
    assert "Story 6" in text
    assert [len(row) for row in rows] == [5, 2]  # 5 buttons per row
    assert rows[0][0]["callback_data"] == "done:7"


def test_empty_reading_list():
    text, rows = reading_list_message([])
    assert "empty" in text and rows is None


def test_sunday_reminder_shows_up_to_five():
    saved = []
    for n in range(7):
        saved, _ = add_story(saved, story(f"Story {n}"), TODAY)
    section = reminder_section(saved)
    assert section.count("•") == 5
    assert "2 more" in section
    assert reminder_section([]) == ""


# --- 📊 Stats ---------------------------------------------------------------------

def test_longest_streak_finds_the_best_run():
    days = ["2026-12-01", "2026-12-02", "2026-12-03", "2026-12-07", "2026-12-08"]
    assert longest_streak([takeaway(d) for d in days]) == 3


def test_top_tags_count_takeaways_and_saved_stories():
    takeaways = [takeaway("2026-12-09", tags=["💰 Your wallet"]), takeaway("2026-12-10", tags=["💰 Your wallet"])]
    saved = [story("Saved", tags=["🇸🇬 SG life"])]
    assert top_tags(takeaways, saved) == [("💰 Your wallet", 2), ("🇸🇬 SG life", 1)]


def test_stats_message():
    takeaways = [takeaway("2026-12-10", "deep_read"), takeaway("2026-12-09"), takeaway("2026-11-01")]
    text = stats_message(takeaways, [story("Saved")], ["Fed"], TODAY)
    assert "Streak: <b>2 days</b> (best: 2)" in text
    assert "<b>3</b> total · 2 this week" in text
    assert "🧠 2 recalls · 📖 1 deep reads" in text
    assert "Reading list: 1 saved" in text
    assert "Following: Fed" in text


def test_stats_with_nothing_yet():
    text = stats_message([], [], [], TODAY)
    assert "Streak: <b>0 days</b> (best: 0)" in text


# --- 🌤️ Light -------------------------------------------------------------------

def test_light_skips_heavy_stories(monkeypatch):
    feeds = [[story("Teen killed in crash"), story("New bubble tea shop opens")],
             [story("Dog rescues kitten"), story("Man arrested at mall")]]
    monkeypatch.setattr(brief, "fetch_all", lambda _feeds: (feeds, []))

    titles = [h["title"] for h in brief.fetch_light_headlines(5)]

    assert titles == ["New bubble tea shop opens", "Dog rescues kitten"]
