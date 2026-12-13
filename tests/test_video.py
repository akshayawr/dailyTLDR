"""Tests for the Sunday video (tldr/video/). Run them with:  pytest"""

import json
from datetime import date

import pytest

from tldr.services import gemini
from tldr.video import photos, render, scenes, timing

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


# --- Photos -----------------------------------------------------------------------------

def commons_page(index, title, licence="CC BY 4.0", width=2000, height=1300, mime="image/jpeg"):
    return {"index": index, "title": f"File:{title}.jpg", "imageinfo": [{
        "width": width, "height": height, "mime": mime, "thumburl": f"https://c/{title}/500px-{title}.jpg",
        "descriptionurl": f"https://c/{title}",
        "extmetadata": {"LicenseShortName": {"value": licence}, "Artist": {"value": "<a href='x'>Ann</a>"}}}]}


@pytest.fixture
def commons(monkeypatch):
    """A pretend Wikimedia Commons and AI. Set ["pages"] and ["choice"]; records what was downloaded."""
    commons = {"pages": [commons_page(2, "Spider"), commons_page(1, "Flats")], "choice": "1", "downloads": []}

    class Reply:
        def __init__(self, url):
            self.content = url.encode()
        def json(self):
            return {"query": {"pages": dict(enumerate(commons["pages"]))}}
    monkeypatch.setattr(photos, "get", lambda url, **options: commons["downloads"].append(url) or Reply(url))
    monkeypatch.setattr(photos.gemini, "generate", lambda *args, images: commons["choice"])
    return commons


def test_the_chosen_photo_is_credited(commons):
    photo = photos.find_photo("HDB flats", "More flats")
    assert photo["credit"] == "Ann, CC BY 4.0" and photo["page"] == "https://c/Flats"
    assert commons["downloads"][-1] == "https://c/Flats/1280px-Flats.jpg"  # the larger size


@pytest.mark.parametrize("choice", ["0", "9", "-1", "None of them", ""])
def test_no_photo_if_none_is_good(commons, choice):
    commons["choice"] = choice
    assert photos.find_photo("Ang Mo Kio", "News") is None


def test_only_free_photos_that_fit_are_considered(commons):
    commons["pages"] = [commons_page(1, "a", licence="Fair use"), commons_page(2, "b", width=900, height=600),
                        commons_page(3, "c", height=3000), commons_page(4, "d", mime="image/png"),
                        commons_page(5, "e", licence="CC BY-SA 4.0"), commons_page(6, "f", licence="CC BY-NC 4.0")]
    assert [photo["title"] for photo in photos.search("x", 500)] == ["e"]


@pytest.mark.parametrize("error", [gemini.GeminiError(429, "busy"), photos.requests.ConnectionError()])
def test_a_problem_just_means_no_photo(monkeypatch, commons, error):
    def broken(*args, **options):
        raise error
    monkeypatch.setattr(photos.gemini, "generate", broken)
    assert photos.find_photo("HDB flats", "News") is None


def test_sad_stories_never_get_a_photo():
    plan = {**PLAN, "photo": "Komala's"}
    assert scenes.checked_scene(plan, STORY, TEXT)["photo_search"] == "Komala's"
    assert scenes.checked_scene({**plan, "serious": True}, STORY, TEXT)["photo_search"] == ""
    plain = {1: scenes.plain_scene(STORY)}
    photos.add_photos(plain)
    assert "photo" not in plain[1]


# --- Drawing ----------------------------------------------------------------------------

def test_headlines_cannot_break_out_of_the_page():
    page = render.fill_page({"scenes": [], "headline": "</script><script>alert(1)"})
    assert "</script><script>alert(1)" not in page and "\\u003c/script>" in page


def test_every_frame_is_drawn_once():
    assert render.split_frames(10, 3) == [(0, 4), (4, 8), (8, 10)]
    for total, workers in [(3161, 4), (2, 8), (1, 1)]:
        frames = [n for first, last in render.split_frames(total, workers) for n in range(first, last)]
        assert frames == list(range(total))
