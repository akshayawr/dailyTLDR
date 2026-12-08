"""Tests for tldr/bot/reflection.py (recall, streak and journal logic). Run them with:  pytest"""

from datetime import date

from tldr.bot.reflection import choose_recall_story, journal_section, reply_to_takeaway, streak

TODAY = date(2026, 12, 10)


def takeaway(day, text="Something I learned"):
    return {"date": day, "kind": "recall", "title": "A story", "link": "https://example.com", "text": text}


def headline(title, *outlets, blurb="A summary."):
    return {"title": title, "blurb": blurb, "link": "https://example.com", "covered_by": list(outlets)}


# --- streak -------------------------------------------------------------------

def test_streak_counts_consecutive_days():
    takeaways = [takeaway("2026-12-10"), takeaway("2026-12-09"), takeaway("2026-12-08")]
    assert streak(takeaways, TODAY) == 3


def test_streak_is_not_broken_before_you_write_today():
    takeaways = [takeaway("2026-12-09"), takeaway("2026-12-08")]
    assert streak(takeaways, TODAY) == 2


def test_missed_day_resets_streak():
    takeaways = [takeaway("2026-12-10"), takeaway("2026-12-08")]
    assert streak(takeaways, TODAY) == 1


def test_two_takeaways_on_one_day_count_once():
    takeaways = [takeaway("2026-12-10"), takeaway("2026-12-10")]
    assert streak(takeaways, TODAY) == 1


def test_no_takeaways_means_no_streak():
    assert streak([], TODAY) == 0


# --- choose_recall_story ------------------------------------------------------

def test_recall_asks_about_most_covered_story():
    stories = [headline("Local story", "CNA"), headline("Big story", "CNA", "Straits Times")]
    assert choose_recall_story(stories)["title"] == "Big story"


def test_recall_skips_stories_without_a_blurb():
    stories = [headline("No summary", "Reuters", "BBC", blurb=""), headline("Has summary", "CNA")]
    assert choose_recall_story(stories)["title"] == "Has summary"


def test_recall_skips_the_story_you_picked_to_read():
    stories = [headline("Picked", "CNA", "BBC"), headline("Other", "CNA")]
    assert choose_recall_story(stories, picked_title="Picked")["title"] == "Other"


def test_recall_ignores_old_style_history_entries():
    assert choose_recall_story(["just a title string"]) is None


# --- replies and journal ------------------------------------------------------

def test_recall_reply_shows_the_real_summary():
    question = {"kind": "recall", "headline": headline("Story", "CNA", blurb="What really happened.")}
    reply = reply_to_takeaway(question, streak_days=4)
    assert "What really happened." in reply
    assert "4-day streak" in reply


def test_deep_read_reply_does_not_repeat_the_summary():
    question = {"kind": "deep_read", "headline": headline("Story", "CNA", blurb="What really happened.")}
    assert "What really happened." not in reply_to_takeaway(question, streak_days=1)


def test_journal_section_only_includes_this_week():
    takeaways = [takeaway("2026-12-09", "Recent thought"), takeaway("2026-11-20", "Old thought")]
    section = journal_section(takeaways, TODAY)
    assert "Recent thought" in section
    assert "Old thought" not in section


def test_journal_text_is_escaped():
    section = journal_section([takeaway("2026-12-09", "Prices <up> & rising")], TODAY)
    assert "Prices &lt;up&gt; &amp; rising" in section
