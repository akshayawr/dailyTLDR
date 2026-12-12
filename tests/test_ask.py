"""
Tests for /ask (tldr/news/ask.py and the /ask command).

Gemini and Supabase are replaced with fakes, so these run without the
internet, without keys, and without using up any free-tier quota.
Run them with:  pytest
"""

from datetime import date

import pytest

from jobs import daily
from tldr.bot import commands as bot
from tldr.news import ask
from tldr.services import articles_db, gemini
from tldr.services.gemini import GeminiError
from tests.fakes import FakeRedis, FakeTelegram

OWNER = 111
FRIEND = 222
TODAY = date(2026, 12, 10)

FARES = {"title": "MRT fares to rise next year", "link": "https://cna.example/fares", "source": "CNA",
         "added_on": "2026-12-09", "content": "MRT fares to rise next year\nThe fare review panel...",
         "similarity": 0.81}
BUDGET = {"title": "Budget 2027 announced", "link": "https://st.example/budget", "source": "Straits Times",
          "added_on": "2026-12-08", "content": "Budget 2027 announced\nNew grants...", "similarity": 0.42}


class FakeArticlesDB:
    """Stands in for Supabase: keeps saved articles in a list."""

    def __init__(self, found=()):
        self.saved = []
        self.found = list(found)   # what search() returns
        self.deleted_before = None

    def install(self, monkeypatch):
        monkeypatch.setattr(articles_db, "connect", lambda: {"url": "fake", "key": "fake"})
        monkeypatch.setattr(articles_db, "links_saved_since", lambda db, day: {a["link"] for a in self.saved})
        monkeypatch.setattr(articles_db, "save_articles", lambda db, articles: self.saved.extend(articles))
        monkeypatch.setattr(articles_db, "delete_older_than", lambda db, day: setattr(self, "deleted_before", day))
        monkeypatch.setattr(articles_db, "search", lambda db, embedding, how_many: self.found[:how_many])
        return self


@pytest.fixture
def fake_gemini(monkeypatch):
    """Fake embeddings (one number per text) and a fixed answer; records the prompts."""
    calls = {"embedded": [], "prompts": [], "answer": "Fares rise in 2027 because energy costs went up [1]."}
    def embed(texts, for_question=False):
        calls["embedded"].append((texts, for_question))
        return [[0.1] for _ in texts]
    def generate(instructions, prompt):
        calls["prompts"].append(prompt)
        if isinstance(calls["answer"], Exception):
            raise calls["answer"]
        return calls["answer"]
    monkeypatch.setattr(gemini, "embed", embed)
    monkeypatch.setattr(gemini, "generate", generate)
    return calls


@pytest.fixture
def telegram(monkeypatch):
    fake = FakeTelegram()
    monkeypatch.setattr(bot, "send_message", fake.send_message)
    monkeypatch.setattr(bot, "send_typing", fake.send_typing)
    monkeypatch.setattr(bot, "today_in_singapore", lambda: TODAY)
    return fake


def ask_command(text, db, chat_id=FRIEND):
    bot.handle_update({"message": {"chat": {"id": chat_id, "type": "private"}, "text": text}},
                      db, "fake-token", str(OWNER))


# --- Saving the day's articles -------------------------------------------------------

def headline(title, link, source="CNA", blurb="A summary."):
    return {"title": title, "link": link, "source": source, "blurb": blurb, "covered_by": [source]}


def test_saving_embeds_new_articles_once(monkeypatch, fake_gemini):
    store = FakeArticlesDB().install(monkeypatch)
    brief = [headline("MRT fares to rise", "https://a")]
    candidates = [headline("MRT fares to rise", "https://a"), headline("Hawker centre opens", "https://b")]
    paragraphs = lambda url, skip_text="": ["The opening paragraph."]  # noqa: E731

    saved = ask.save_new_articles({}, brief, candidates, TODAY, paragraphs)

    assert saved == 2  # the brief story isn't saved twice
    first, second = store.saved
    assert first["content"] == "MRT fares to rise\nA summary.\nThe opening paragraph."  # brief stories get paragraphs
    assert second["content"] == "Hawker centre opens\nA summary."                       # others just the summary
    assert first["added_on"] == "2026-12-10" and first["embedding"] == [0.1]
    assert fake_gemini["embedded"][0][1] is False  # embedded as documents, not questions
    assert store.deleted_before == date(2026, 6, 13)  # old articles are cleared out

    # The next day, nothing new: nothing is embedded again.
    assert ask.save_new_articles({}, brief, candidates, TODAY, paragraphs) == 0
    assert len(fake_gemini["embedded"]) == 1


def test_long_articles_are_cut_short():
    text = ask.article_text(headline("Title", "x"), ["word " * 1000])
    assert len(text) == ask.MAX_ARTICLE_LENGTH


def test_a_failure_saving_articles_only_alerts_the_owner(monkeypatch):
    sent = FakeTelegram()
    monkeypatch.setattr(daily, "send_message", sent.send_message)
    monkeypatch.setattr(articles_db, "connect", lambda: {"url": "fake", "key": "fake"})
    def broken(*args):
        raise articles_db.ArticlesDBError("Supabase error 500")
    monkeypatch.setattr(daily, "save_new_articles", broken)

    daily.save_articles_for_ask("token", "111", {"singapore": [], "world": []}, [], TODAY)  # doesn't raise

    assert sent.sent[0][0] == "111" and "Couldn't save today's articles" in sent.last_text


# --- Answering --------------------------------------------------------------------------

def test_prompt_numbers_the_articles():
    prompt = ask.build_prompt("Why are fares rising?", [FARES, BUDGET])
    assert prompt.startswith("Articles:\n\n[1] CNA, 2026-12-09\nMRT fares to rise next year")
    assert "[2] Straits Times, 2026-12-08" in prompt
    assert prompt.endswith("Question: Why are fares rising?")


def test_answer_lists_only_the_sources_it_cited(monkeypatch, fake_gemini):
    FakeArticlesDB(found=[FARES, BUDGET]).install(monkeypatch)

    text = ask.answer_question({}, "Why are fares rising?")

    assert "Fares rise in 2027 because energy costs went up [1]." in text
    assert '[1] <a href="https://cna.example/fares">MRT fares to rise next year</a> — CNA, 9 Dec' in text
    assert "Budget 2027" not in text  # retrieved but not cited
    assert fake_gemini["embedded"][0] == (["Why are fares rising?"], True)  # embedded as a question


def test_cited_numbers_ignore_ones_that_dont_exist():
    assert ask.cited_numbers("A [2][1], B [7], C [2]", how_many=5) == [1, 2]


def test_answer_cannot_inject_html(monkeypatch, fake_gemini):
    FakeArticlesDB(found=[FARES]).install(monkeypatch)
    fake_gemini["answer"] = '<a href="https://evil.example">click</a> [1]'

    text = ask.answer_question({}, "<b>hi</b>")

    assert "evil.example" not in text.split("&lt;a href=")[0]
    assert "&lt;a href=" in text and "&lt;b&gt;hi&lt;/b&gt;" in text


def test_no_articles_saved_yet(monkeypatch, fake_gemini):
    FakeArticlesDB(found=[]).install(monkeypatch)
    assert "haven't saved any articles" in ask.answer_question({}, "Anything?")
    assert fake_gemini["prompts"] == []  # didn't bother asking Gemini


# --- The /ask command -------------------------------------------------------------------

def test_ask_answers_with_sources(monkeypatch, fake_gemini, telegram):
    FakeArticlesDB(found=[FARES]).install(monkeypatch)
    ask_command("/ask Why are fares rising?", FakeRedis())
    assert "Sources" in telegram.last_text
    assert telegram.typing == [FRIEND]  # shows "typing..." while it thinks


def test_ask_without_a_question_shows_examples(monkeypatch, telegram):
    FakeArticlesDB().install(monkeypatch)
    ask_command("/ask", FakeRedis())
    assert "/ask why are MRT fares going up?" in telegram.last_text


def test_ask_when_supabase_isnt_set_up(monkeypatch, telegram):
    monkeypatch.setattr(articles_db, "connect", lambda: None)
    ask_command("/ask hello?", FakeRedis())
    assert "isn't switched on" in telegram.last_text


def test_ask_has_a_daily_limit_except_for_the_owner(monkeypatch, fake_gemini, telegram):
    FakeArticlesDB(found=[FARES]).install(monkeypatch)
    db = FakeRedis()
    for _ in range(bot.ASKS_PER_DAY):
        ask_command("/ask Why?", db)
    assert "Sources" in telegram.last_text

    ask_command("/ask One more?", db)
    assert "daily limit" in telegram.last_text

    for _ in range(bot.ASKS_PER_DAY + 1):
        ask_command("/ask Why?", db, chat_id=OWNER)
    assert "Sources" in telegram.last_text


def test_ask_when_gemini_is_busy(monkeypatch, fake_gemini, telegram):
    FakeArticlesDB(found=[FARES]).install(monkeypatch)
    fake_gemini["answer"] = GeminiError(429, "quota")
    ask_command("/ask Why?", FakeRedis())
    assert "too many questions" in telegram.last_text


# --- The real HTTP code, with `requests` faked ------------------------------------------

class FakeResponse:
    def __init__(self, body, status=200):
        self.body, self.status_code, self.ok, self.text = body, status, status < 400, str(body)

    def json(self):
        return self.body


def test_gemini_key_goes_in_a_header_not_the_address(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "secret-key")
    requests_made = []
    def post(url, json, timeout, headers):
        requests_made.append((url, json, headers))
        return FakeResponse({"embeddings": [{"values": [0.5, 0.25]}]})
    monkeypatch.setattr(gemini.requests, "post", post)

    assert gemini.embed(["hello"], for_question=True) == [[0.5, 0.25]]

    url, body, headers = requests_made[0]
    assert "secret-key" not in url and headers["x-goog-api-key"] == "secret-key"
    assert body["requests"][0]["taskType"] == "RETRIEVAL_QUERY"
    assert body["requests"][0]["outputDimensionality"] == 768


def test_gemini_skips_thinking_and_reports_errors(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    reply = {"candidates": [{"content": {"parts": [{"text": "hmm...", "thought": True}, {"text": "Answer [1]."}]}}]}
    monkeypatch.setattr(gemini.requests, "post", lambda *a, **kw: FakeResponse(reply))
    assert gemini.generate("rules", "question") == "Answer [1]."

    monkeypatch.setattr(gemini.requests, "post", lambda *a, **kw: FakeResponse({"error": "quota"}, 429))
    with pytest.raises(GeminiError) as error:
        gemini.generate("rules", "question")
    assert error.value.status == 429


def test_supabase_search_sends_a_pgvector_and_the_right_key_header(monkeypatch):
    requests_made = []
    def post(url, json, headers, timeout):
        requests_made.append((url, json, headers))
        return FakeResponse([FARES])
    monkeypatch.setattr(articles_db.requests, "post", post)

    found = articles_db.search({"url": "https://x.supabase.co", "key": "sb_secret_abc"}, [0.5, -1.0], 5)

    url, body, headers = requests_made[0]
    assert found == [FARES]
    assert url == "https://x.supabase.co/rest/v1/rpc/match_articles"
    assert body == {"query_embedding": "[0.5,-1.0]", "match_count": 5}
    assert headers["apikey"] == "sb_secret_abc" and "Authorization" not in headers  # new-style key

    articles_db.search({"url": "https://x.supabase.co", "key": "eyJlegacy"}, [0.5], 5)
    assert requests_made[1][2]["Authorization"] == "Bearer eyJlegacy"  # old-style service_role key


@pytest.mark.parametrize("url", ["https://x.supabase.co", "https://x.supabase.co/",
                                 "https://x.supabase.co/rest/v1", "https://x.supabase.co/rest/v1/"])
def test_supabase_address_works_however_it_was_copied(monkeypatch, url):
    monkeypatch.undo()  # use the real connect()
    monkeypatch.setenv("SUPABASE_URL", url)
    monkeypatch.setenv("SUPABASE_SECRET_KEY", "sb_secret_abc")
    assert articles_db.connect()["url"] == "https://x.supabase.co"
