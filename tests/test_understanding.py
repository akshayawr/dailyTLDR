"""
Tests for the "make the news make sense" features: the jargon buster,
tags, developing stories and followed topics. Run them with:  pytest
"""

from datetime import date

from tldr.news.brief import (find_followed_extras, format_brief, format_headline, personalise,
                             tell_me_more_message, topics_mentioned)
from tldr.news.glossary import find_terms, jargon_section
from tldr.news.fetch import mentions
from tldr.news.tags import tags_for
from tldr.news.threads import (MAX_STORIES, find_thread, follows_story, related, start_following,
                               stop_following, thread_intro, update_stories)


def headline(title, blurb="", source="CNA", **extra):
    return {"title": title, "blurb": blurb, "link": "https://example.com",
            "source": source, "covered_by": [source], **extra}


# --- mentions: the word matching everything else relies on ----------------------

def test_lowercase_words_match_any_capitalisation_and_plurals():
    assert mentions("New Tariffs on steel", "tariff")


def test_capitalised_words_must_match_exactly():
    assert mentions("MAS holds policy", "MAS")
    assert not mentions("Christmas sales rise", "MAS")
    assert not mentions("budget airline expands", "Budget")


def test_only_whole_words_match():
    assert not mentions("Paris rentals soar", "rent")


# --- 📘 Jargon buster ---------------------------------------------------------------

def test_terms_are_found_in_the_order_they_appear():
    assert find_terms("MAS keeps monetary policy unchanged as GDP grows") == ["MAS", "monetary policy", "GDP"]


def test_aliases_count_as_the_same_term():
    assert find_terms("The Federal Reserve and the Fed") == ["Fed"]


def test_jargon_section_explains_at_most_three_terms():
    section = jargon_section([headline("GDP, inflation, CPF, GST and COE all in one headline")])
    assert section.count("•") == 3


def test_no_jargon_section_when_no_terms_appear():
    assert jargon_section([headline("Hawker centre opens in Punggol")]) == ""


# --- 🏷️ Tags ------------------------------------------------------------------------

def test_tags_come_from_keywords():
    assert tags_for(headline("MRT fares to rise next year")) == ["💰 Your wallet", "🇸🇬 SG life"]


def test_untagged_story():
    assert tags_for(headline("Storm hits coast")) == []


# --- 🧵 Developing stories ----------------------------------------------------------

def test_follow_up_headlines_are_related():
    assert related("Eisenkot's plan could make him Israel's next PM - but it's a gamble",
                   "Eisenkot in talks to broaden coalition ahead of vote that would unseat Netanyahu as Israel PM")


def test_sharing_only_common_names_is_not_related():
    assert not related("Singapore GDP growth slows in China slowdown",
                       "China and Singapore sign education deal")


def test_find_thread_returns_the_latest_earlier_headline():
    history = {
        "2026-12-07": [{"title": "Eisenkot in talks to broaden coalition to unseat Netanyahu as Israel PM"}],
        "2026-12-08": ["Eisenkot coalition talks with Israel opposition parties continue"],  # old-style entry
        "2026-12-09": [{"title": "Hawker centre opens in Punggol"}],
    }
    today_story = headline("Eisenkot's plan could make him Israel's next PM")

    thread = find_thread(today_story, history, date(2026, 12, 10))

    assert thread == {"title": "Eisenkot coalition talks with Israel opposition parties continue",
                      "date": "2026-12-08", "days": 2}


def test_no_thread_for_a_new_story():
    assert find_thread(headline("Hawker centre opens in Punggol"), {}, date(2026, 12, 10)) is None


# --- 📌 Followed topics -------------------------------------------------------------

def test_topics_are_found_in_title_or_blurb():
    story = headline("Chip stocks rally", blurb="Nvidia led the gains.")
    assert topics_mentioned(story, ["Nvidia", "Fed"]) == ["Nvidia"]


def test_followed_extras_skip_stories_already_in_the_brief():
    in_brief = headline("Nvidia chips pile up in Hong Kong")
    extra = headline("Nvidia lawyer testifies on China chip sales")
    unrelated = headline("Hawker centre opens in Punggol")

    extras = find_followed_extras([in_brief, extra, unrelated], [in_brief], ["Nvidia"], skip_titles=())

    assert [e["title"] for e in extras] == ["Nvidia lawyer testifies on China chip sales"]
    assert extras[0]["followed"] == ["Nvidia"]


# --- How it all looks in the brief --------------------------------------------------

def test_brief_keeps_stories_short_but_marks_followed_topics():
    story = headline("MRT fares to rise next year", tags=["💰 Your wallet"], followed=["MRT"],
                     thread={"title": "Fare review panel meets", "date": "2026-12-08", "days": 1})

    assert format_headline(1, story) == "1. <b>MRT fares to rise next year</b>\n— 📌 MRT"


def test_tell_me_more_shows_tags_and_the_earlier_headline():
    story = headline("MRT fares to rise next year", tags=["💰 Your wallet"],
                     thread={"title": "Fare review panel meets", "date": "2026-12-08", "days": 1})

    text, _ = tell_me_more_message(story, ["Fares go up."], "save")

    assert "— CNA · 💰 Your wallet" in text
    assert "🧵 Follow-up to Tue's: <i>Fare review panel meets</i>" in text


def test_long_running_story_shows_which_day_it_is():
    assert thread_intro({"date": "2026-12-08", "days": 2}) == "Day 3 of this story · follow-up to Tue's"


def test_thread_saved_before_the_day_count_still_shows():
    assert thread_intro({"date": "2026-12-08"}) == "Follow-up to Tue's"


def test_brief_includes_followed_and_jargon_sections():
    brief_headlines = {
        "singapore": [headline("MAS keeps monetary policy unchanged")],
        "world": [],
        "following": [headline("Nvidia lawyer testifies", followed=["Nvidia"])],
        "failed": [],
    }

    text, _ = format_brief(date(2026, 12, 10), brief_headlines)

    assert "📌 Topics you follow" in text and "Nvidia lawyer testifies" in text
    assert "📘 Jargon buster" in text and "<b>MAS</b>" in text


def test_briefs_saved_before_these_features_still_format():
    old_story = {"title": "Old story", "blurb": "", "link": "https://example.com", "covered_by": ["CNA"]}
    text, _ = format_brief(date(2026, 12, 10), {"singapore": [old_story], "world": [], "failed": []})
    assert "Old story" in text


# --- 🧵 Stories you follow -------------------------------------------------------------

FIRST = "Eisenkot in talks to broaden coalition"
SECOND = "Eisenkot coalition deal with Lapid collapses"
THIRD = "Lapid deal collapse sparks snap election in Israel"


def followed(title=FIRST, latest=None, last_seen="2026-12-08"):
    return {"title": title, "latest": latest or title, "since": "2026-12-08", "last_seen": last_seen}


def test_following_a_story_and_stopping():
    stories = start_following([], headline(FIRST), date(2026, 12, 8))
    assert stories == [followed()]
    assert start_following(stories, headline(FIRST), date(2026, 12, 8)) == stories  # no duplicates
    assert stop_following(stories, FIRST) == []


def test_you_can_follow_only_so_many_stories():
    stories = [followed(f"Story {i}") for i in range(MAX_STORIES)]
    assert start_following(stories, headline(FIRST), date(2026, 12, 8)) == stories


def test_a_followed_story_can_drift_from_its_first_headline():
    story = followed()
    assert follows_story(SECOND, story)
    assert not follows_story(THIRD, story)  # shares nothing with day 1's headline...

    story = update_stories([story], [SECOND, "Hawker centre opens in Punggol"], date(2026, 12, 9))[0]
    assert story["latest"] == SECOND and story["last_seen"] == "2026-12-09"
    assert follows_story(THIRD, story)  # ...but it does with day 2's


def test_quiet_stories_drop_off_after_two_weeks():
    assert update_stories([followed(last_seen="2026-12-01")], [], date(2026, 12, 14)) != []
    assert update_stories([followed(last_seen="2026-12-01")], [], date(2026, 12, 15)) == []


def test_brief_marks_and_adds_news_on_followed_stories():
    shared = {"singapore": [headline("Hawker centre opens in Punggol")], "world": [headline(SECOND)], "failed": []}
    candidates = [headline(SECOND, source="BBC")]

    mine = personalise(shared, candidates, [], stories=[followed()])
    text, _ = format_brief(date(2026, 12, 9), mine)

    assert mine["world"][0]["following_story"] and not mine["singapore"][0]["following_story"]
    assert "🧵 Story you follow" in text
    assert mine["stories"] == []  # it's already in the brief, so no extra section
    assert "following_story" not in shared["world"][0]


def test_news_outside_the_top_3s_gets_its_own_section():
    shared = {"singapore": [headline("Hawker centre opens in Punggol")], "world": [], "failed": []}
    candidates = [headline(SECOND, source="BBC")]

    mine = personalise(shared, candidates, [], stories=[followed()])
    text, _ = format_brief(date(2026, 12, 9), mine)

    assert [h["title"] for h in mine["stories"]] == [SECOND]
    assert "<b>🧵 Stories you follow</b>" in text and SECOND in text
