"""
Saves articles to Supabase and finds the ones related to a question, for /ask.

Supabase gives every table a web API (called PostgREST), so we can use plain
`requests` instead of installing a Supabase library:

    POST   /rest/v1/articles              save articles
    GET    /rest/v1/articles?...          read articles
    DELETE /rest/v1/articles?...          delete articles
    POST   /rest/v1/rpc/match_articles    run the search function

The table and the search function are created by supabase/schema.sql.

The address and key come from the SUPABASE_URL and SUPABASE_SECRET_KEY
environment variables. The secret key can read and write everything, so it
only ever lives in GitHub Secrets, Vercel and your local .env file.
"""

import os

import requests


class ArticlesDBError(Exception):
    pass


def connect():
    """
    The database's address and key, or None if they aren't set (then the
    bot works as before, just without /ask).
    """
    url = os.environ.get("SUPABASE_URL", "").strip()
    # Supabase's Data API page shows the address with "/rest/v1/" on the end.
    # We add that part ourselves, so drop it if it was copied too.
    url = url.split("/rest/v1")[0].rstrip("/")
    key = os.environ.get("SUPABASE_SECRET_KEY", "").strip()
    if not url or not key:
        return None
    return {"url": url, "key": key}


def _headers(db, **extra):
    headers = {"apikey": db["key"], "Content-Type": "application/json", **extra}
    # Older Supabase projects use a "service_role" key, which is a JWT and must
    # also go in the Authorization header. The newer secret keys start with
    # "sb_secret_" and go in the "apikey" header only.
    if not db["key"].startswith("sb_"):
        headers["Authorization"] = f"Bearer {db['key']}"
    return headers


def _check(response):
    if not response.ok:
        raise ArticlesDBError(f"Supabase error {response.status_code}: {response.text[:300]}")
    return response


def as_vector(embedding):
    """pgvector reads embeddings written like "[0.1,0.2,0.3]"."""
    return "[" + ",".join(str(number) for number in embedding) + "]"


def links_saved_since(db, day):
    """The links of articles saved on or after `day` (a date), so we don't embed them twice."""
    response = _check(requests.get(
        f"{db['url']}/rest/v1/articles",
        params={"select": "link", "added_on": f"gte.{day.isoformat()}"},
        headers=_headers(db), timeout=30))
    return {row["link"] for row in response.json()}


def save_articles(db, articles):
    """
    Save articles: dicts with title, link, source, added_on, content and
    embedding. An article whose link is already saved is skipped.
    """
    if not articles:
        return
    rows = [{**article, "embedding": as_vector(article["embedding"])} for article in articles]
    _check(requests.post(
        f"{db['url']}/rest/v1/articles",
        params={"on_conflict": "link"},
        json=rows,
        headers=_headers(db, Prefer="resolution=ignore-duplicates,return=minimal"),
        timeout=60))


def delete_older_than(db, day):
    """Delete articles saved before `day` (a date), to stay inside the free plan's storage."""
    _check(requests.delete(
        f"{db['url']}/rest/v1/articles",
        params={"added_on": f"lt.{day.isoformat()}"},
        headers=_headers(db, Prefer="return=minimal"), timeout=30))


def search(db, question_embedding, how_many):
    """The `how_many` articles closest in meaning to the question, closest first."""
    response = _check(requests.post(
        f"{db['url']}/rest/v1/rpc/match_articles",
        json={"query_embedding": as_vector(question_embedding), "match_count": how_many},
        headers=_headers(db), timeout=30))
    return response.json()
