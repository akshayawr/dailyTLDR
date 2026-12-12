"""
Tests for the Sunday podcast (tldr/news/podcast.py and jobs/podcast.py). The video's are in test_video.py.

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
from tldr.services import gemini, storage, telegram_api
from tldr.services.gemini import GeminiError
from tests.fakes import FakeRedis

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
    assert "500000" in podcast.find_problems("[1] About 500,000 diners", NOTES)
    assert ai["used"] == []


def test_numbers_can_be_written_differently(ai):
    ai["verdicts"] = ["OK."]
    assert podcast.find_problems("[1] 9 firms, and 340000 diners", NOTES) == ""


def test_script_is_rewritten_until_the_checker_is_happy(ai):
    ai["scripts"] = ["[1] Rescuers cleared the rubble.", "Hi!\n\n[1] **Rescuers** are clearing it, says CNA."]
    ai["verdicts"] = ["'cleared': it's still under way", "OK"]
    assert podcast.write_script(NOTES) == "Hi!\n\n[1] Rescuers are clearing it, says Channel NewsAsia."
    assert "'cleared': it's still under way" in ai["requests"][1]


def test_no_podcast_if_the_script_stays_wrong(ai):
    ai["scripts"] = ["[1] Wrong."] * podcast.WRITING_TRIES
    ai["verdicts"] = ["Wrong!"] * podcast.WRITING_TRIES
    with pytest.raises(podcast.PodcastError):
        podcast.write_script(NOTES)


def test_a_busy_model_is_replaced_by_the_next_one(ai):
    ai["broken"] = {podcast.WRITING_MODELS[0]}
    ai["scripts"], ai["verdicts"] = ["[1] Hello."], ["OK"]
    assert podcast.write_script(NOTES) == "[1] Hello."
    assert set(ai["used"]) == {podcast.WRITING_MODELS[1]}

    ai["broken"] = set(podcast.WRITING_MODELS)
    with pytest.raises(podcast.PodcastError):
        podcast.write_script(NOTES)


def test_a_story_without_its_number_is_caught(ai):
    assert "found []" in podcast.find_problems("Nine firms were hit.", NOTES)


def test_story_numbers_are_never_read_aloud():
    script = "Welcome!\n\n[2] First story.\n\n[1] Second story.\n\nBye!"
    assert podcast.split_script(script) == [(None, "Welcome!"), (2, "First story."), (1, "Second story."), (None, "Bye!")]
    assert podcast.spoken_words(script) == "Welcome!\n\nFirst story.\n\nSecond story.\n\nBye!"


# --- The sound ------------------------------------------------------------------------------

SCRIPT = "Welcome to the TLDR Daily Sunday recap. Here is what happened this past week in the news."


def hear(text):
    return [(word, n * 0.3, n * 0.3 + 0.2) for n, word in enumerate(text.split())]


@pytest.mark.parametrize("bad", [
    "Read this in an upbeat lively way. " + SCRIPT,  # the voice read our instructions out loud (this really happened)
    "Welcome to the TLDR Daily Sunday recap.",       # it stopped early
    SCRIPT + " Thanks for listening and goodbye everyone",
    "",
])
def test_a_bad_recording_is_redone(monkeypatch, bad):
    heard = [hear(bad), hear(SCRIPT.replace("TLDR", "T.L.D.R."))]
    monkeypatch.setattr(gemini, "speak", lambda *args: wav(20))
    monkeypatch.setattr(podcast, "listen", lambda sound: heard.pop(0))
    _, seconds, words = podcast.record(SCRIPT)
    assert seconds == 20 and heard == [] and len(words) == len(SCRIPT.split())


def test_no_podcast_if_every_recording_is_bad(monkeypatch):
    monkeypatch.setattr(gemini, "speak", lambda *args: wav(20))
    monkeypatch.setattr(podcast, "listen", lambda sound: hear("Read this nicely please: " + SCRIPT))
    with pytest.raises(podcast.PodcastError):
        podcast.record(SCRIPT)


def test_style_is_sent_separately_from_the_words(monkeypatch):
    sent = []
    def post(path, body, timeout):
        sent.append(body)
        return {"candidates": [{"content": {"parts": [{"inlineData": {"data": "aGk="}}]}}]}
    monkeypatch.setattr(gemini, "_post", post)
    assert gemini.speak("Hello.", "Upbeat", "Puck", "model") == b"hi"
    assert sent[0]["contents"][0]["parts"] == [{"text": "Hello.", "speechMetadata": {"style": "Upbeat"}}]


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

EPISODE = {"mp3": b"mp3", "caption": "c", "script": "s", "seconds": 120}


@pytest.fixture
def sent(monkeypatch):
    """Runs jobs/podcast.py with fakes. Records (what, chat, file) for everything sent."""
    sent = []
    db = FakeRedis()
    for chat_id in ("111", "222", "333"):
        storage.subscribe(db, chat_id)
    monkeypatch.setattr(storage, "connect", lambda: db)
    monkeypatch.setattr(job, "send_audio", lambda token, chat, file, *rest: sent.append(("audio", chat, file)) or "audio-id")
    monkeypatch.setattr(job, "send_video", lambda token, chat, file, *rest: sent.append(("video", chat, file)) or "video-id")
    monkeypatch.setattr(job, "send_message", lambda token, chat, text: sent.append(("alert", chat, text)))
    monkeypatch.setattr(job, "PAUSE_BETWEEN_SUBSCRIBERS", 0)
    monkeypatch.setattr(job, "make_episode", lambda *args: EPISODE)
    monkeypatch.setattr(job, "make_video", lambda episode, today, file: file.write_bytes(b"mp4") and 121.0)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "t")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "111")
    monkeypatch.delenv("DRY_RUN", raising=False)
    monkeypatch.delenv("SUNDAY_RUN", raising=False)
    return sent


def test_only_the_owner_gets_it_at_first(monkeypatch, sent):
    assert job.SEND_TO_EVERYONE is False
    monkeypatch.setenv("SUNDAY_RUN", "1")
    job.main()
    assert sent == [("audio", "111", b"mp3"), ("video", "111", b"mp4")]


def test_sending_to_everyone_uploads_each_file_once(monkeypatch, sent):
    monkeypatch.setattr(job, "SEND_TO_EVERYONE", True)
    monkeypatch.setenv("SUNDAY_RUN", "1")
    job.main()
    assert sent == [("audio", "111", b"mp3"), ("audio", "222", "audio-id"), ("audio", "333", "audio-id"),
                    ("video", "111", b"mp4"), ("video", "222", "video-id"), ("video", "333", "video-id")]


def test_running_it_by_hand_never_sends_to_everyone(monkeypatch, sent):
    monkeypatch.setattr(job, "SEND_TO_EVERYONE", True)
    job.main()
    assert {chat for _, chat, _ in sent} == {"111"}


def test_if_the_video_fails_the_audio_was_already_sent(monkeypatch, sent):
    def broken(*args):
        raise RuntimeError("secret details")
    monkeypatch.setattr(job, "make_video", broken)
    with pytest.raises(RuntimeError):
        job.main()
    assert [what for what, _, _ in sent] == ["audio", "alert"]
    assert "No video this week" in sent[1][2] and "secret" not in sent[1][2]


def test_sunday_brief_asks_github_for_the_podcast(monkeypatch, tmp_path):
    output = tmp_path / "output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    daily.ask_for_podcast()
    assert output.read_text() == "podcast=yes\n"
    monkeypatch.delenv("GITHUB_OUTPUT")
    daily.ask_for_podcast()  # on your own computer: does nothing


def test_no_stories_means_no_podcast():
    assert podcast.make_episode({}, SUNDAY, no_paragraphs) is None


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
