"""Tests for the Sunday video (tldr/video/). Run them with:  pytest"""

import json
from datetime import date

import pytest

from tldr.video import render, scenes, timing

STORY = {"title": "Data of 340,000 diners leaked", "link": "https://x", "covered_by": ["CNA"], "sent_on": date(2026, 12, 10)}
TEXT = "Nine firms were hit, and about 340,000 diners had their data leaked."
PLAN = {"story": 1, "topic": "Cybersecurity", "headline": "Diners' Data Leaked", "icon": "bus", "serious": False,
        "facts": [{"figure": "about 340,000", "label": "diners affected", "cue": "340,000 diners"},
                  {"figure": "", "label": "Nine firms hit", "cue": "nine firms"}]}


def hear(text, start=0.0):
    return [(word, start + n, start + n + 0.8) for n, word in enumerate(text.split())]


# --- Timing -----------------------------------------------------------------------------

def test_misheard_words_share_the_gap():
    times = timing.match_words("Komala’s Foods is closed.".split(), [("Kamala", 0, 1), ("foods", 2, 3), ("is", 3, 4), ("closed", 4, 5)], 6)
    assert times == [(0.0, 2.0), (2, 3), (3, 4), (4, 5)]


def test_every_word_gets_a_time_even_if_nothing_was_heard():
    times = timing.match_words("one two three".split(), [], 6)
    assert times[0][0] == 0 and times[-1][1] == pytest.approx(6)


def test_captions_are_short_and_never_overlap():
    words = "Closer to home, the Transboundary Haze Pollution Act is back in the news. Goodbye!".split()
    captions = timing.make_captions(words, [(n, n + 0.9) for n in range(len(words))])
    assert [w for c in captions for w, _ in c["words"]] == words  # nothing is lost
    assert all(len(c["words"]) <= timing.WORDS_PER_CAPTION for c in captions)
    assert all(a["end"] <= b["start"] for a, b in zip(captions, captions[1:]))
    assert captions[0]["words"][-1][0] == "home,"  # breaks at punctuation


# --- Scenes -----------------------------------------------------------------------------

def test_a_good_plan_is_used():
    scene = scenes.checked_scene(PLAN, STORY, TEXT)
    assert scene["headline"] == "Diners' Data Leaked" and scene["icon"] == "bus" and scene["serious"] is False
    assert [fact["figure"] for fact in scene["facts"]] == ["340,000", ""]  # "about" is dropped


@pytest.mark.parametrize("change", [{"headline": ""}, {"headline": "Data of 500,000 leaked"}, {"headline": "x" * 80},
                                    {"headline": None, "topic": "y" * 40}])
def test_a_bad_headline_falls_back_to_the_storys_own(change):
    assert scenes.checked_scene({**PLAN, **change}, STORY, TEXT) == scenes.plain_scene(STORY)


def test_serious_news_never_gets_the_cheerful_rocket():
    plan = {**PLAN, "icon": "rocket"}
    assert scenes.checked_scene(plan, STORY, TEXT)["icon"] == "rocket"
    assert scenes.checked_scene({**plan, "serious": True}, STORY, TEXT)["icon"] == "newspaper"


def test_invented_numbers_and_unknown_icons_are_dropped():
    plan = {**PLAN, "icon": "<script>", "facts": [{"figure": "1 million", "label": "diners", "cue": ""}]}
    scene = scenes.checked_scene(plan, STORY, TEXT)
    assert scene["icon"] == "newspaper" and scene["facts"] == []


@pytest.mark.parametrize("reply", ["Sorry, no.", "[not json]", "[1, 2]", "", '[{"headline": "no number"}]'])
def test_an_unreadable_plan_means_plain_headlines(monkeypatch, reply):
    replies = [reply, "OK"]
    monkeypatch.setattr(scenes, "ask_ai", lambda *args: replies.pop(0))
    assert scenes.plan_scenes([STORY], f"[1] {TEXT}", "") == {1: scenes.plain_scene(STORY)}


def test_text_the_fact_checker_rejects_isnt_shown(monkeypatch):
    replies = [json.dumps([PLAN, {**PLAN, "story": 2}]), "[2] Diners' Data Leaked: that's another story"]
    monkeypatch.setattr(scenes, "ask_ai", lambda *args: replies.pop(0))
    result = scenes.plan_scenes([STORY, STORY], f"[1] {TEXT}\n\n[2] {TEXT}", "")
    assert result[1]["headline"] == "Diners' Data Leaked"
    assert result[2] == scenes.plain_scene(STORY)


def test_timeline_matches_the_voice():
    script = f"Welcome back!\n\n[1] {TEXT}\n\nGoodbye!"
    episode = {"script": script, "seconds": 16.0, "stories": [STORY]}
    heard = hear(f"Welcome back! {TEXT} Goodbye!")
    timeline = scenes.build_timeline(episode, {1: scenes.checked_scene(PLAN, STORY, TEXT)}, heard)

    intro, story, outro = timeline["scenes"]
    assert (intro["kind"], story["kind"], outro["kind"]) == ("intro", "story", "outro")
    assert intro["start"] == 0 and intro["end"] == story["start"] == pytest.approx(2 - scenes.SCENE_LEADS_BY)
    assert story["sources"] == ["Channel NewsAsia"]
    assert [fact["at"] for fact in story["facts"]] == [8, 2]  # when "340,000 diners" and "Nine firms" are said
    json.dumps(timeline)  # can be put in the page


# --- Drawing ----------------------------------------------------------------------------

def test_headlines_cannot_break_out_of_the_page():
    page = render.fill_page({"scenes": [], "headline": "</script><script>alert(1)"})
    assert "</script><script>alert(1)" not in page and "\\u003c/script>" in page


def test_every_frame_is_drawn_once():
    assert render.split_frames(10, 3) == [(0, 4), (4, 8), (8, 10)]
    for total, workers in [(3161, 4), (2, 8), (1, 1)]:
        frames = [n for first, last in render.split_frames(total, workers) for n in range(first, last)]
        assert frames == list(range(total))
