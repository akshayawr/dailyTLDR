"""
Tests for the Sunday podcast (tldr/news/podcast.py and jobs/podcast.py). The video's are in test_video.py.

Gemini and Telegram are replaced with fakes. Run them with:  pytest
"""

import io
import math
import struct
import wave
from datetime import date, datetime

import pytest

from jobs import daily
from jobs import podcast as job
from tldr.bot import commands, episodes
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


def test_photo_credits_are_linked_if_they_fit():
    photo = {"credit": "Ann <b>, CC BY 4.0", "page": "https://commons.example/a"}
    assert podcast.with_credits("hi", []) == "hi"
    assert '<a href="https://commons.example/a">Ann &lt;b&gt;, CC BY 4.0</a>' in podcast.with_credits("hi", [photo])
    full = podcast.with_credits("x" * 900, [photo] * 6)
    assert 0 < full.count("<a ") < 6 and len(telegram_api.re.sub(r"<[^>]+>", "", full)) <= 1024 + 6 * 6
    assert podcast.with_credits("x" * 1020, [photo]) == "x" * 1020


# --- Sending --------------------------------------------------------------------------------

EPISODE = {"mp3": b"mp3", "caption": "🎧 c", "script": "s", "seconds": 120}
DAY = SUNDAY.isoformat()


class FixedTime(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(2026, 12, 13, 10, 5, tzinfo=tz)


@pytest.fixture
def db(monkeypatch):
    db = FakeRedis()
    monkeypatch.setattr(storage, "connect", lambda: db)
    return db


@pytest.fixture
def sent(monkeypatch, db):
    """Runs the job and the buttons with fakes. Records (what, chat, file) for everything sent."""
    sent = []

    def fake_send(kind):
        def send(token, chat, file, *rest):
            sent.append((kind, str(chat), file))
            return {"message_id": len(sent), kind: {"file_id": f"{kind}-id"}}
        return send
    monkeypatch.setattr(episodes, "send_audio", fake_send("audio"))
    monkeypatch.setattr(episodes, "send_video", fake_send("video"))
    monkeypatch.setattr(job, "delete_message", lambda token, chat, message_id: sent.append(("delete", chat, message_id)))
    monkeypatch.setattr(job, "send_message", lambda token, chat, text: sent.append(("message", str(chat), text)))
    monkeypatch.setattr(job, "PAUSE_BETWEEN_SUBSCRIBERS", 0)
    monkeypatch.setattr(job, "datetime", FixedTime)
    monkeypatch.setattr(job, "make_episode", lambda *args: EPISODE)
    monkeypatch.setattr(job, "make_video", lambda episode, today, file: (file.write_bytes(b"mp4") and 121.0, []))
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "t")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "111")
    monkeypatch.setattr(job, "put_on_website", lambda *args: None)
    monkeypatch.setenv("SUNDAY_RUN", "1")
    monkeypatch.delenv("WEBSITE", raising=False)
    monkeypatch.delenv("DRY_RUN", raising=False)
    return sent


UPLOADS = [("audio", "111", b"mp3"), ("delete", "111", 1), ("video", "111", b"mp4"), ("delete", "111", 3)]


def tap(db, chat_id, kind, today=SUNDAY):
    return episodes.tapped(db, "t", chat_id, kind, DAY, today)


def test_nobody_gets_an_episode_they_didnt_ask_for(sent):
    job.main()
    assert sent == UPLOADS  # uploaded, then deleted from the chat


def test_a_tap_after_its_ready_sends_it_right_away(db, sent):
    job.main()
    sent.clear()
    assert tap(db, 222, "video") is None
    assert tap(db, 222, "video") is None  # asking again sends it again
    assert sent == [("video", "222", "video-id")] * 2


def test_a_tap_before_its_ready_is_remembered(db, sent):
    assert "still being made" in tap(db, 222, "audio")
    tap(db, 222, "audio")  # an impatient second tap doesn't send it twice
    assert sent == []
    job.main()
    assert [item for item in sent if item[1] == "222"] == [("audio", "222", "audio-id")]


def test_the_video_has_its_own_links(db, sent):
    job.main()
    assert storage.load_episode(db, DAY, "video")["caption"] == "🎬 c"


def test_one_person_who_cant_be_reached_doesnt_stop_the_rest(monkeypatch, db, sent):
    for chat_id in (222, 333):
        tap(db, chat_id, "audio")
    working = episodes.send_audio
    def send(token, chat, *rest):
        if chat == "222":
            raise RuntimeError("blocked")
        return working(token, chat, *rest)
    monkeypatch.setattr(episodes, "send_audio", send)
    job.main()
    assert ("audio", "333", "audio-id") in sent


def test_running_it_by_hand_only_sends_it_to_the_owner(monkeypatch, db, sent):
    monkeypatch.delenv("SUNDAY_RUN")
    tap(db, 222, "audio")
    job.main()
    assert [item for item in sent if item[0] != "delete"] == [
        ("audio", "111", b"mp3"), ("audio", "111", "audio-id"), ("video", "111", b"mp4"), ("video", "111", "video-id")]
    assert storage.load_episode(db, DAY, "audio") is None


def test_if_the_video_fails_the_audio_still_works(monkeypatch, db, sent):
    def broken(*args):
        raise RuntimeError("secret details")
    monkeypatch.setattr(job, "make_video", broken)
    for chat_id in (111, 222):
        tap(db, chat_id, "video")
    with pytest.raises(RuntimeError):
        job.main()
    messages = [item for item in sent if item[0] == "message"]
    assert [chat for _, chat, _ in messages] == ["111", "222"]  # an alert for the owner, a sorry for the other
    assert "No video this week" in messages[0][2] and "secret" not in messages[0][2]
    assert tap(db, 333, "video") == "Sorry, there's no video this week."
    assert tap(db, 333, "audio") is None


def test_no_stories_is_explained(monkeypatch, db, sent):
    monkeypatch.setattr(job, "make_episode", lambda *args: None)
    job.main()
    assert tap(db, 222, "audio") == "Sorry, there's no podcast this week."


def test_a_button_from_an_old_brief(db, sent):
    assert "too old" in tap(db, 222, "audio", today=date(2026, 12, 25))
    assert storage.who_wants_episode(db, DAY, "audio") == []


def test_the_buttons_reach_the_bot(monkeypatch, db, sent):
    job.main()
    popups = []
    monkeypatch.setattr(commands, "answer_button", lambda token, callback_id, text=None: popups.append(text))
    for button in episodes.button_row(DAY):
        commands.handle_button({"id": "1", "data": button["callback_data"], "message": {"chat": {"id": 222}}}, db, "t")
    assert popups == [None, None]
    assert sent[-2:] == [("audio", "222", "audio-id"), ("video", "222", "video-id")]


def test_whose_sunday_brief_has_the_buttons(monkeypatch):
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "111")
    monkeypatch.setenv("GITHUB_OUTPUT", "somewhere")
    shared = {"singapore": [], "world": [], "failed": []}
    def has_buttons(chat_id, sunday=True):
        text, buttons, _ = daily.personal_brief(FakeRedis(), chat_id, SUNDAY, {}, shared, [], [], sunday)
        offered = episodes.button_row(DAY) in buttons
        assert offered == (episodes.OFFER_TEXT in text)
        return offered
    monkeypatch.setattr(episodes, "OFFER_TO_EVERYONE", False)  # only the owner
    assert has_buttons("111") and not has_buttons("222") and not has_buttons("111", sunday=False)
    monkeypatch.setattr(episodes, "OFFER_TO_EVERYONE", True)
    assert has_buttons("222")
    monkeypatch.delenv("GITHUB_OUTPUT")  # on your own computer, no podcast gets made
    assert not has_buttons("111")


# --- The website ------------------------------------------------------------------------------

@pytest.fixture
def website(monkeypatch, sent):
    """Lets the job really put episodes on the website, with a pretend Supabase. Returns the files in it."""
    stored = {"2026-11-29-1005.mp3": b"", "2026-12-06-1005.mp3": b""}
    monkeypatch.setattr(job, "put_on_website", REAL_PUT_ON_WEBSITE)
    monkeypatch.setattr(job, "web_version", lambda video: (b"small", b"cover"))
    monkeypatch.setattr(job, "make_episode", lambda *args: {**EPISODE, "stories": podcast.stories_of_the_week(HISTORY, SUNDAY)})
    monkeypatch.setattr(job.articles_db, "connect", lambda: {"url": "https://s", "key": "k"})
    monkeypatch.setattr(job.files, "make_bucket", lambda supabase: None)
    monkeypatch.setattr(job.files, "save_file", lambda supabase, name, content, kind: stored.update({name: content}) or f"https://s/{name}")
    def delete(supabase, keep):
        for name in [name for name in stored if not name.startswith(tuple(keep))]:
            del stored[name]
    monkeypatch.setattr(job.files, "delete_files_except", delete)
    return stored


REAL_PUT_ON_WEBSITE = job.put_on_website


def test_the_new_episode_replaces_last_weeks_on_the_website(db, website):
    storage.save_website_episode(db, {"version": "2026-12-06-1005"})
    job.main()
    episode = storage.load_website_episode(db)
    assert episode["day"] == DAY and episode["video"] == "https://s/2026-12-13-1005.mp4"
    assert website["2026-12-13-1005.mp4"] == b"small"
    # Last week's files stay a while, for anyone still watching. Older ones go.
    assert "2026-12-06-1005.mp3" in website and "2026-11-29-1005.mp3" not in website


def test_last_weeks_stays_if_this_weeks_fails(monkeypatch, db, website):
    storage.save_website_episode(db, {"version": "2026-12-06-1005"})
    def broken(*args):
        raise RuntimeError()
    monkeypatch.setattr(job, "make_video", broken)
    with pytest.raises(RuntimeError):
        job.main()
    assert storage.load_website_episode(db) == {"version": "2026-12-06-1005"}


def test_a_website_problem_doesnt_spoil_the_telegram_episode(monkeypatch, db, website, sent):
    def broken(*args):
        raise RuntimeError("secret details")
    monkeypatch.setattr(job.files, "save_file", broken)
    with pytest.raises(RuntimeError):
        job.main()
    assert "isn't on the website" in sent[-1][2] and "secret" not in sent[-1][2]
    assert tap(db, 222, "video") is None


def test_a_run_by_hand_only_changes_the_website_if_asked(monkeypatch, db, website):
    monkeypatch.delenv("SUNDAY_RUN")
    job.main()
    assert storage.load_website_episode(db) is None
    monkeypatch.setenv("WEBSITE", "1")
    job.main()
    assert storage.load_website_episode(db)["day"] == DAY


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

    assert telegram_api.send_audio("t", "1", b"mp3", "hi", "Sunday recap")["audio"]["file_id"] == "abc"
    telegram_api.send_audio("t", "2", "abc", "hi", "Sunday recap")

    method, _, files, _ = uploads[0]
    assert method == "sendAudio" and files["audio"] == ("Sunday recap.mp3", b"mp3", "audio/mpeg")
    assert uploads[1][2] is None and uploads[1][3]["audio"] == "abc"  # the second time, just the id
