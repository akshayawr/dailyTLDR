"""
Tests for /ask (tldr/news/ask.py and the /ask command).

Gemini and Supabase are replaced with fakes, so these run without the
internet, without keys, and without using up any free-tier quota.
Run them with:  pytest
"""

from datetime import date, timedelta

import pytest

from evals import ask_eval
from jobs import daily
from tldr.bot import commands as bot
from tldr.news import ask
from tldr.services import articles_db, gemini, storage
from tldr.services.gemini import GeminiError
from tests.fakes import FakeRedis, FakeTelegram

OWNER = 111
FRIEND = 222
TODAY = date(2026, 12, 10)

FARES = {"title": "MRT fares to rise next year", "link": "https://cna.example/fares", "source": "CNA",
         "added_on": "2026-12-09", "content": "MRT fares to rise next year\nThe fare review panel...",
         "similarity": 0.81, "meaning_rank": 1, "keyword_rank": 1}
BUDGET = {"title": "Budget 2027 announced", "link": "https://st.example/budget", "source": "Straits Times",
          "added_on": "2026-12-08", "content": "Budget 2027 announced\nNew grants...", "similarity": 0.62, "meaning_rank": 2, "keyword_rank": None}


class FakeArticlesDB:
    """Stands in for Supabase: keeps saved articles in a list."""

    def __init__(self, found=()):
        self.saved = []
        self.found = list(found)   # what search() returns
        self.deleted_before = None
        self.searches = []         # (keywords, since) for each search

    def install(self, monkeypatch):
        monkeypatch.setattr(articles_db, "connect", lambda: {"url": "fake", "key": "fake"})
        monkeypatch.setattr(articles_db, "links_saved_since", lambda db, day: {a["link"] for a in self.saved})
        monkeypatch.setattr(articles_db, "save_articles", lambda db, articles: self.saved.extend(articles))
        monkeypatch.setattr(articles_db, "delete_older_than", lambda db, day: setattr(self, "deleted_before", day))
        monkeypatch.setattr(articles_db, "search", self.search)
        return self

    def search(self, db, embedding, text, how_many, since=None):
        self.searches.append((text, since))
        return [a for a in self.found if not since or a["added_on"] >= since.isoformat()][:how_many]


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
    candidates = [headline("MRT fares to rise", "https://a"), headline("Hawker centre opens", "https://b"),
                  headline("UN vote", "https://blocked", "Guardian")]
    def paragraphs(url, skip_text="", **limits):
        return [] if url == "https://blocked" else [f"Opening of {url}."]

    saved = ask.save_new_articles({}, brief, candidates, TODAY, paragraphs)

    assert saved == 3  # the brief story isn't saved twice
    first, second, third = store.saved
    assert first["content"] == "MRT fares to rise\nA summary.\nOpening of https://a."
    assert second["content"] == "Hawker centre opens\nA summary.\nOpening of https://b."  # not just brief stories
    assert third["content"] == "UN vote\nA summary."  # a site that blocks us: just the summary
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
    prompt = ask.build_prompt("Why are fares rising?", [FARES, BUDGET], TODAY)
    assert prompt.startswith("Today is Thursday, 2026-12-10.\n\nArticles:\n\n[1] CNA, saved Wednesday 2026-12-09\nMRT fares to rise next year")
    assert "[2] Straits Times, saved Tuesday 2026-12-08" in prompt
    assert prompt.endswith("Question: Why are fares rising?")


def test_answer_lists_only_the_sources_it_cited(monkeypatch, fake_gemini):
    FakeArticlesDB(found=[FARES, BUDGET]).install(monkeypatch)

    text, exchange = ask.answer_question({}, "Why are fares rising?", TODAY)

    assert "Fares rise in 2027 because energy costs went up [1]." in text
    assert '[1] <a href="https://cna.example/fares">MRT fares to rise next year</a> — CNA, 9 Dec' in text
    assert "Budget 2027" not in text  # retrieved but not cited
    assert fake_gemini["embedded"][0] == (["Why are fares rising?"], True)  # embedded as a question
    assert exchange == {"question": "Why are fares rising?", "answer": fake_gemini["answer"]}


def test_cited_numbers_ignore_ones_that_dont_exist():
    assert ask.cited_numbers("A [2][1], B [7], C [2]", how_many=5) == [1, 2]


def test_answer_cannot_inject_html(monkeypatch, fake_gemini):
    FakeArticlesDB(found=[FARES]).install(monkeypatch)
    fake_gemini["answer"] = '<a href="https://evil.example">click</a> [1]'

    text, _ = ask.answer_question({}, "<b>hi</b>", TODAY)

    assert "evil.example" not in text.split("&lt;a href=")[0]
    assert "&lt;a href=" in text and "&lt;b&gt;hi&lt;/b&gt;" in text


@pytest.mark.parametrize("found", [[], [{**FARES, "similarity": 0.5}]])
def test_nothing_relevant_isnt_sent_to_gemini(monkeypatch, fake_gemini, found):
    FakeArticlesDB(found=found).install(monkeypatch)
    text, exchange = ask.answer_question({}, "Who won the 1998 World Cup?", TODAY)
    assert "haven't saved any articles about that" in text and exchange is None
    assert fake_gemini["prompts"] == []  # didn't bother asking Gemini


# --- Choosing the articles: cutoff, hybrid search, dates -------------------------------

def article(title, meaning, keyword=None, similarity=0.7, added_on="2026-12-10"):
    return {"title": title, "meaning_rank": meaning, "keyword_rank": keyword,
            "similarity": similarity, "added_on": added_on}


def titles(articles):
    return [a["title"] for a in articles]


def test_cutoff_drops_articles_that_arent_close_enough():
    found = [article("close", 1), article("far", 2, 1, similarity=ask.MIN_SIMILARITY - 0.01)]
    assert titles(ask.pick_articles(found, TODAY)) == ["close"]


def test_doing_well_in_both_searches_wins():
    found = [article("meaning only", 1), article("both", 3, 1), article("weak in both", 15, 15)]
    assert titles(ask.combine_rankings(found, TODAY)) == ["both", "meaning only", "weak in both"]


def test_newer_articles_win_close_calls_only():
    old = article("old", 1, added_on="2026-07-01")
    assert titles(ask.combine_rankings([old, article("new", 2)], TODAY)) == ["new", "old"]
    assert titles(ask.combine_rankings([old, article("new", 8)], TODAY)) == ["old", "new"]


@pytest.mark.parametrize("question, days, keywords", [
    ("Any scams this week?", 7, "Any scams ?"),
    ("What's in today's news?", 1, "What's in  news?"),
    ("What happened yesterday", 1, "What happened "),
    ("Scams in the last 3 days", 3, "Scams "),
    ("Scams over the past two weeks?", 14, "Scams ?"),
    ("Anything on mpox LAST MONTH?", 60, "Anything on mpox ?"),
])
def test_find_period(question, days, keywords):
    assert ask.find_period(question, TODAY) == (TODAY - timedelta(days=days), keywords)


@pytest.mark.parametrize("question", ["Why are fares rising?", "Who is the last person to leave?", "A weekly pass?"])
def test_find_period_leaves_other_questions_alone(question):
    assert ask.find_period(question, TODAY) == (None, question)


def test_a_question_about_this_week_only_searches_this_week(monkeypatch, fake_gemini):
    old = {**BUDGET, "added_on": "2026-11-01"}
    store = FakeArticlesDB(found=[FARES, old]).install(monkeypatch)
    assert ask.find_articles({}, "Any fare news this week?", TODAY) == [FARES]
    assert store.searches == [("Any fare news ?", date(2026, 12, 3))]


def test_nothing_from_that_time_falls_back_to_older_articles(monkeypatch, fake_gemini):
    old = {**BUDGET, "added_on": "2026-11-01"}
    store = FakeArticlesDB(found=[old]).install(monkeypatch)
    assert ask.find_articles({}, "Budget news this week?", TODAY) == [old]
    assert [since for _, since in store.searches] == [date(2026, 12, 3), None]


# --- Follow-up questions ------------------------------------------------------------------

PREVIOUS = {"question": "Are MRT fares rising?", "answer": "Yes, next year [1]."}


def test_first_question_isnt_rewritten(fake_gemini):
    assert ask.complete_question("Why?", None) == "Why?"
    assert fake_gemini["prompts"] == []  # saves a request


@pytest.mark.parametrize("reply, expected", [
    ("Why are MRT fares rising?\n", "Why are MRT fares rising?"),
    ("", "Why?"),               # no reply: keep what the person typed
    ("blah " * 100, "Why?"),    # an essay isn't a question
])
def test_follow_up_is_rewritten_as_a_full_question(fake_gemini, reply, expected):
    fake_gemini["answer"] = reply
    assert ask.complete_question("Why?", PREVIOUS) == expected
    assert "Are MRT fares rising?" in fake_gemini["prompts"][0]


def test_ask_remembers_the_last_question_until_stop(monkeypatch, telegram, fake_gemini):
    FakeArticlesDB(found=[FARES]).install(monkeypatch)
    def generate(instructions, prompt):
        fake_gemini["prompts"].append(prompt)
        return "Why are MRT fares rising?" if instructions == ask.REWRITE_INSTRUCTIONS else "Energy costs [1]."
    monkeypatch.setattr(gemini, "generate", generate)
    db = FakeRedis()

    ask_command("/ask Are MRT fares rising?", db)
    assert "I took this as" not in telegram.last_text
    ask_command("/ask why?", db)

    assert "I took this as: Why are MRT fares rising?" in telegram.last_text
    assert fake_gemini["embedded"][-1][0] == ["Why are MRT fares rising?"]  # searched with the full question
    assert storage.load_last_ask(db, OWNER) is None  # other people's questions aren't mixed up

    ask_command("/stop", db)
    assert storage.load_last_ask(db, FRIEND) is None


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

    found = articles_db.search({"url": "https://x.supabase.co", "key": "sb_secret_abc"}, [0.5, -1.0],
                               "mrt fares", 5, date(2026, 12, 3))

    url, body, headers = requests_made[0]
    assert found == [FARES]
    assert url == "https://x.supabase.co/rest/v1/rpc/search_articles"
    assert body == {"query_embedding": "[0.5,-1.0]", "query_text": "mrt fares", "match_count": 5,
                    "since": "2026-12-03"}
    assert headers["apikey"] == "sb_secret_abc" and "Authorization" not in headers  # new-style key

    articles_db.search({"url": "https://x.supabase.co", "key": "eyJlegacy"}, [0.5], "fares", 5)
    assert requests_made[1][2]["Authorization"] == "Bearer eyJlegacy"  # old-style service_role key


def test_search_still_works_before_schema_sql_is_run_again(monkeypatch):
    plain = {k: v for k, v in FARES.items() if not k.endswith("_rank")}
    def post(url, json, headers, timeout):
        if url.endswith("search_articles"):
            return FakeResponse({"code": "PGRST202"}, 404)
        return FakeResponse([plain, {**plain, "added_on": "2026-01-01"}])
    monkeypatch.setattr(articles_db.requests, "post", post)

    found = articles_db.search({"url": "https://x", "key": "sb_x"}, [0.5], "fares", 5, date(2026, 12, 3))
    assert found == [{**plain, "meaning_rank": 1, "keyword_rank": None}]


@pytest.mark.parametrize("url", ["https://x.supabase.co", "https://x.supabase.co/",
                                 "https://x.supabase.co/rest/v1", "https://x.supabase.co/rest/v1/"])
def test_supabase_address_works_however_it_was_copied(monkeypatch, url):
    monkeypatch.undo()  # use the real connect()
    monkeypatch.setenv("SUPABASE_URL", url)
    monkeypatch.setenv("SUPABASE_SECRET_KEY", "sb_secret_abc")
    assert articles_db.connect()["url"] == "https://x.supabase.co"


# --- The eval script (evals/ask_eval.py) --------------------------------------------------

def test_eval_scores():
    first, top5, mrr = ask_eval.score([1, 2, None, 1])
    assert (first, top5, mrr) == (0.5, 0.75, 0.625)


def test_eval_reports_misses_and_off_topic_questions():
    results = {"right one?": [article("A", 1), article("B", 2, 1)],
               "too far?": [article("C", 1, similarity=0.3)],
               "off topic?": [article("A", 1, similarity=0.4)]}
    questions = [{"question": "right one?", "expected": ["B"]}, {"question": "too far?", "expected": ["C"]},
                 {"question": "off topic?", "expected": []}]

    scored = ask_eval.evaluate(questions, results.get, TODAY)

    assert scored["places"]["meaning only"] == [2, 1]
    assert scored["places"]["hybrid"] == [1, 1]
    assert scored["places"]["/ask"] == [1, None]  # the cutoff dropped C
    assert scored["missed"] == ["too far?"] and scored["not_rejected"] == []
    assert "Off-topic questions correctly given no articles: 1 of 1" in ask_eval.report(scored)
