"""
Tests for the Sunday podcast (tldr/news/podcast.py and jobs/podcast.py).

Gemini and Telegram are replaced with fakes. Run them with:  pytest
"""

import io
import math
import struct
import wave
from datetime import date

import pytest

from jobs import daily
from jobs import podcast as job
from tldr.news import podcast
from tldr.services import gemini, telegram_api
from tldr.services.gemini import GeminiError
from tests.fakes import FakeTelegram

SUNDAY = date(2026, 12, 13)
HISTORY = {"2026-12-10": [
    {"title": "Data of 340,000 diners leaked", "blurb": "Nine firms hit.", "link": "https://cna.example/a?b=1&c=2",
     "covered_by": ["CNA", "Straits Times"]},
    {"title": "Free shuttle <buses> for BTS fans", "blurb": "", "link": "https://cna.example/bts", "covered_by": ["CNA"]}]}
NOTES = "[1] From Channel NewsAsia, Thursday:\nData of 340,000 diners leaked\nNine firms hit."


def no_paragraphs(url, **limits):
    return []


def wav(seconds):
    """A steady beep, as the bytes of a .wav file."""
    beep = [int(8000 * math.sin(n / 3)) for n in range(int(8000 * seconds))]
    sound = io.BytesIO()
    with wave.open(sound, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(8000)
        file.writeframes(struct.pack(f"<{len(beep)}h", *beep))
    return sound.getvalue()


@pytest.fixture
def ai(monkeypatch):
    """Fake Gemini: give it the scripts to write and the fact-checker's verdicts, in order."""
    fake = {"scripts": [], "verdicts": [], "requests": [], "broken": set(), "used": []}
    def generate(instructions, prompt, max_tokens, model, timeout):
        if model in fake["broken"]:
            raise GeminiError(503, "busy")
        fake["used"].append(model)
        if instructions == podcast.CHECKER_INSTRUCTIONS:
            return fake["verdicts"].pop(0)
        fake["requests"].append(prompt)
        return fake["scripts"].pop(0)
    monkeypatch.setattr(gemini, "generate", generate)
    return fake


# --- The script ---------------------------------------------------------------------------

def test_notes_use_spoken_names_and_the_articles_text():
    stories = [{**HISTORY["2026-12-10"][0], "sent_on": date(2026, 12, 10)}]
    notes = podcast.story_notes(stories, lambda url, **limits: ["The opening paragraph."])
    assert notes.startswith("[1] From Channel NewsAsia and The Straits Times, Thursday:\nData of 340,000")
    assert notes.endswith("The opening paragraph.")


def test_invented_numbers_are_caught_without_asking_the_ai(ai):
    assert "500000" in podcast.find_problems("About 500,000 diners", NOTES)
    assert ai["used"] == []


def test_numbers_can_be_written_differently(ai):
    ai["verdicts"] = ["OK."]
    assert podcast.find_problems("9 firms, and 340000 diners", NOTES) == ""


def test_script_is_rewritten_until_the_checker_is_happy(ai):
    ai["scripts"] = ["Rescuers cleared the rubble.", "**Rescuers** are clearing it, says CNA."]
    ai["verdicts"] = ["'cleared': it's still under way", "OK"]
    assert podcast.write_script(NOTES) == "Rescuers are clearing it, says Channel NewsAsia."
    assert "'cleared': it's still under way" in ai["requests"][1]


def test_no_podcast_if_the_script_stays_wrong(ai):
    ai["scripts"] = ["Wrong."] * podcast.WRITING_TRIES
    ai["verdicts"] = ["Wrong!"] * podcast.WRITING_TRIES
    with pytest.raises(podcast.PodcastError):
        podcast.write_script(NOTES)


def test_a_busy_model_is_replaced_by_the_next_one(ai):
    ai["broken"] = {podcast.WRITING_MODELS[0]}
    ai["scripts"], ai["verdicts"] = ["Hello."], ["OK"]
    assert podcast.write_script(NOTES) == "Hello."
    assert set(ai["used"]) == {podcast.WRITING_MODELS[1]}

    ai["broken"] = set(podcast.WRITING_MODELS)
    with pytest.raises(podcast.PodcastError):
        podcast.write_script(NOTES)


# --- The sound ------------------------------------------------------------------------------

def test_a_recording_that_stops_early_is_redone(monkeypatch):
    recordings = [wav(2), wav(20)]
    monkeypatch.setattr(gemini, "speak", lambda *args: recordings.pop(0))
    _, seconds = podcast.record("word " * 60)
    assert seconds == 20


def test_mp3_is_made():
    mp3 = podcast.to_mp3(wav(1))
    assert mp3[:3] == b"ID3" and len(mp3) < 20_000


def test_caption_links_every_story_and_fits_telegrams_limit():
    stories = podcast.stories_of_the_week(HISTORY, SUNDAY)
    caption = podcast.format_caption(stories, SUNDAY, 130)
    assert "Your week in 2 min" in caption
    assert 'href="https://cna.example/a?b=1&amp;c=2"' in caption and "&lt;buses&gt;" in caption

    longest = [{"title": "word " * 60, "link": "https://x", "covered_by": ["CNA", "Straits Times"]}] * podcast.STORIES_IN_PODCAST
    visible = telegram_api.re.sub(r"<[^>]+>", "", podcast.format_caption(longest, SUNDAY, 130))
    assert len(visible) <= 1024  # Telegram's limit for the text under a sound


# --- Sending --------------------------------------------------------------------------------

@pytest.fixture
def sent(monkeypatch):
    sent = []
    def send_audio(token, chat_id, audio, caption, title):
        sent.append((chat_id, audio))
        return "file-id"
    monkeypatch.setattr(job, "send_audio", send_audio)
    monkeypatch.setattr(job, "PAUSE_BETWEEN_SUBSCRIBERS", 0)
    monkeypatch.setattr(job, "make_episode", lambda *args: {"mp3": b"mp3", "caption": "c", "script": "s", "seconds": 120})
    return sent


def test_only_the_owner_gets_it_at_first(sent):
    assert job.SEND_TO_EVERYONE is False
    job.send_podcast("t", "111", ["111", "222"], HISTORY, SUNDAY)
    assert sent == [("111", b"mp3")]


def test_sending_to_everyone_uploads_once(monkeypatch, sent):
    monkeypatch.setattr(job, "SEND_TO_EVERYONE", True)
    job.send_podcast("t", "111", ["111", "222", "333"], HISTORY, SUNDAY)
    assert sent == [("111", b"mp3"), ("222", "file-id"), ("333", "file-id")]


def test_no_stories_means_no_podcast():
    assert podcast.make_episode({}, SUNDAY, no_paragraphs) is None


def test_a_failed_podcast_only_alerts_the_owner(monkeypatch):
    telegram = FakeTelegram()
    monkeypatch.setattr(daily, "send_message", telegram.send_message)
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    def broken(*args):
        raise podcast.PodcastError("nope")
    monkeypatch.setattr(daily, "send_podcast", broken)
    daily.make_podcast("t", "111", ["111", "222"], HISTORY, SUNDAY)  # doesn't raise
    assert [chat_id for chat_id, _, _ in telegram.sent] == ["111"]
    assert "No podcast this week" in telegram.last_text


def test_audio_is_uploaded_to_telegram_as_a_file(monkeypatch):
    uploads = []
    class Reply:
        ok = True
        def json(self):
            return {"result": {"audio": {"file_id": "abc"}}}
    def post(url, data=None, files=None, json=None, timeout=None):
        uploads.append((url.rsplit("/", 1)[1], data, files, json))
        return Reply()
    monkeypatch.setattr(telegram_api.requests, "post", post)

    assert telegram_api.send_audio("t", "1", b"mp3", "hi", "Sunday recap") == "abc"
    telegram_api.send_audio("t", "2", "abc", "hi", "Sunday recap")

    method, _, files, _ = uploads[0]
    assert method == "sendAudio" and files["audio"] == ("Sunday recap.mp3", b"mp3", "audio/mpeg")
    assert uploads[1][2] is None and uploads[1][3]["audio"] == "abc"  # the second time, just the id
