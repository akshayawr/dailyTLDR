"""
Tests for the "make the news make sense" features: the jargon buster,
tags, developing stories and followed topics. Run them with:  pytest
"""

from datetime import date

from tldr.news.brief import find_followed_extras, format_brief, format_headline, topics_mentioned
from tldr.news.glossary import find_terms, jargon_section
from tldr.news.fetch import mentions
from tldr.news.tags import tags_for
from tldr.news.threads import find_thread, related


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

def test_headline_shows_tags_topics_and_thread():
    story = headline("MRT fares to rise next year", tags=["💰 Your wallet"], followed=["MRT"],
                     thread={"title": "Fare review panel meets", "date": "2026-12-08", "days": 1})

    text = format_headline(1, story)

    assert "— CNA · 💰 Your wallet · 📌 MRT" in text
    assert "🧵 Follow-up to Tue's: <i>Fare review panel meets</i>" in text


def test_long_running_story_shows_which_day_it_is():
    story = headline("MRT fares to rise next year",
                     thread={"title": "Fare review panel meets", "date": "2026-12-08", "days": 2})

    assert "🧵 Day 3 of this story · follow-up to Tue's: <i>Fare review panel meets</i>" in format_headline(1, story)


def test_thread_saved_before_the_day_count_still_shows():
    story = headline("MRT fares to rise next year", thread={"title": "Fare review panel meets", "date": "2026-12-08"})

    assert "🧵 Follow-up to Tue's: <i>Fare review panel meets</i>" in format_headline(1, story)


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
