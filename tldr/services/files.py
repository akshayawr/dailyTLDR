"""
Keeps the website's podcast and video in Supabase Storage (the same project as /ask).

They can't be in the GitHub repo (it would grow by megabytes every week) or come
from Telegram (its download links contain the bot's token). Files here are public:
anyone with the link can play them, which is what the website needs.
"""

import requests

from tldr.services.articles_db import _check, _headers

BUCKET = "episodes"  # Supabase calls a folder of files a "bucket"
ONE_YEAR = 365 * 24 * 60 * 60  # seconds. Every episode has new file names, so browsers can keep them.


def make_bucket(db):
    """Make the public folder, if it isn't there yet."""
    address = f"{db['url']}/storage/v1/bucket"
    if not requests.get(f"{address}/{BUCKET}", headers=_headers(db), timeout=30).ok:
        _check(requests.post(address, json={"id": BUCKET, "name": BUCKET, "public": True},
                             headers=_headers(db), timeout=30))


def save_file(db, name, content, content_type):
    """Upload a file (as bytes). Returns its public web address."""
    headers = _headers(db, **{"Content-Type": content_type, "Cache-Control": f"max-age={ONE_YEAR}", "x-upsert": "true"})
    _check(requests.post(f"{db['url']}/storage/v1/object/{BUCKET}/{name}", data=content, headers=headers, timeout=180))
    return f"{db['url']}/storage/v1/object/public/{BUCKET}/{name}"


def delete_files_except(db, keep):
    """Delete the files whose names don't start with any of `keep`."""
    files = _check(requests.post(f"{db['url']}/storage/v1/object/list/{BUCKET}", json={"prefix": "", "limit": 1000},
                                 headers=_headers(db), timeout=30)).json()
    old = [file["name"] for file in files if not file["name"].startswith(tuple(keep))]
    if old:
        _check(requests.delete(f"{db['url']}/storage/v1/object/{BUCKET}", json={"prefixes": old},
                               headers=_headers(db), timeout=30))
