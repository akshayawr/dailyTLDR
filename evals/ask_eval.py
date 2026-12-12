"""
Measures how well /ask finds the right articles.

evals/ask_questions.json has questions with the articles that should be found
for them, plus some that none of our articles can answer. This searches the
real database for each one and scores four ways of searching:

  - meaning only    embeddings (how /ask worked at first)
  - keywords only   exact words
  - hybrid          both rankings combined
  - /ask            hybrid plus the relevance cutoff: what people actually get

The scores:
  - found 1st    how often a right article came first
  - in top 5     how often a right article was among the 5 the AI gets to read
  - MRR          "mean reciprocal rank": 1 if it came 1st, 1/2 if 2nd, 1/3 if
                 3rd... averaged. Higher is better, 1.00 is perfect.

Run it after changing the search settings in tldr/news/ask.py:

    set -a; source .env; set +a
    python -m evals.ask_eval

It only reads from the database, and doesn't write any answers, so it uses
very little of the free Gemini quota. Articles are deleted after 180 days, so
questions whose articles are gone are skipped. Add new ones now and then: the
"expected" titles must match the saved titles exactly.
"""

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

from tldr.news import ask
from tldr.services import articles_db, gemini

QUESTIONS_FILE = Path(__file__).with_name("ask_questions.json")
SINGAPORE_TIME = timezone(timedelta(hours=8))


def saved_titles(db, titles):
    """Which of these titles are in the database."""
    found = set()
    for title in titles:
        response = requests.get(f"{db['url']}/rest/v1/articles", params={"select": "title", "title": f"eq.{title}"},
                                headers=articles_db._headers(db), timeout=30)
        response.raise_for_status()
        found.update(row["title"] for row in response.json())
    return found


def rankings(found, today):
    """The search results in the order each way of searching would put them."""
    return {
        "meaning only": sorted(found, key=lambda a: a["meaning_rank"]),
        "keywords only": sorted((a for a in found if a["keyword_rank"]), key=lambda a: a["keyword_rank"]),
        "hybrid": ask.combine_rankings(found, today),
        "/ask": ask.pick_articles(found, today),
    }


def place_of(expected, articles):
    """Where the first right article came (1 = first), or None if it isn't in the top 5."""
    for place, article in enumerate(articles[:ask.ARTICLES_PER_ANSWER], start=1):
        if article["title"] in expected:
            return place
    return None


def score(places):
    """(found 1st, in top 5, MRR) for a list of places, each from 0 to 1."""
    total = len(places)
    return (sum(place == 1 for place in places) / total,
            sum(place is not None for place in places) / total,
            sum(1 / place for place in places if place) / total)


def evaluate(questions, search, today):
    """
    Run every question. `search(question)` returns the raw search results.
    Returns a dict with the places per way of searching, the questions that
    went wrong, and the similarity scores used to choose the cutoff.
    """
    results = {"places": {}, "missed": [], "not_rejected": [], "right": [], "off_topic": []}
    for item in questions:
        found = search(item["question"])
        if not item["expected"]:
            results["off_topic"].append(max((a["similarity"] for a in found), default=0))
            if ask.pick_articles(found, today):
                results["not_rejected"].append(item["question"])
            continue
        for name, articles in rankings(found, today).items():
            place = place_of(item["expected"], articles)
            results["places"].setdefault(name, []).append(place)
            if name == "/ask" and place is None:
                results["missed"].append(item["question"])
        results["right"].append(max((a["similarity"] for a in found if a["title"] in item["expected"]), default=0))
    return results


def report(results):
    lines = []
    if results["right"]:
        lines += [f"{len(results['right'])} questions our articles can answer", "",
                  f"{'':15}{'found 1st':>10}{'in top 5':>10}{'MRR':>7}"]
        for name, places in results["places"].items():
            first, top, mrr = score(places)
            lines.append(f"{name:15}{first:>10.0%}{top:>10.0%}{mrr:>7.2f}")
        lines += [f"  missed: {question}" for question in results["missed"]]
        lines += ["", f"Lowest similarity of a right article: {min(results['right']):.3f}"]
    if results["off_topic"]:
        total = len(results["off_topic"])
        lines += [f"Highest similarity for an off-topic question: {max(results['off_topic']):.3f}",
                  f"The cutoff (MIN_SIMILARITY) is {ask.MIN_SIMILARITY}. It should be between those two.", "",
                  f"Off-topic questions correctly given no articles: {total - len(results['not_rejected'])} of {total}"]
        lines += [f"  got through: {question}" for question in results["not_rejected"]]
    return "\n".join(lines)


def main():
    db = articles_db.connect()
    if not db or not gemini.api_key():
        sys.exit("Set SUPABASE_URL, SUPABASE_SECRET_KEY and GEMINI_API_KEY first (see the top of this file).")

    questions = json.loads(QUESTIONS_FILE.read_text(encoding="utf-8"))
    saved = saved_titles(db, {title for item in questions for title in item["expected"]})
    usable = [item for item in questions if not item["expected"] or saved & set(item["expected"])]
    if len(usable) < len(questions):
        print(f"Skipping {len(questions) - len(usable)} questions whose articles aren't saved any more.\n")

    # Embed all the questions in one request.
    texts = [item["question"] for item in usable]
    embeddings = dict(zip(texts, gemini.embed(texts, for_question=True)))
    today = datetime.now(SINGAPORE_TIME).date()

    def search(question):
        since, keywords = ask.find_period(question, today)
        return articles_db.search(db, embeddings[question], keywords, ask.CANDIDATES, since)

    print(report(evaluate(usable, search, today)))


if __name__ == "__main__":
    main()
