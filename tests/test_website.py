"""Tests for the website (tldr/website.py). Run them with:  pytest"""

import re
from datetime import date

from tldr.bot import episodes
from tldr.services import storage
from tests.fakes import FakeRedis
from tldr.website import TAG_COLOURS, build_page

TODAY = date(2026, 12, 9)


def story(title, *outlets, **extra):
    return {"title": title, "blurb": "One-line summary.", "link": "https://example.com/a?b=1&c=2",
            "covered_by": list(outlets), **extra}


def brief(*singapore):
    return {"singapore": list(singapore), "world": [story("World story", "BBC")], "failed": []}


def test_shows_today_and_earlier_days():
    db = FakeRedis()
    storage.save_brief(db, "2026-12-09", brief(story("Today's story", "CNA")))
    storage.save_brief(db, "2026-12-07", brief(story("Monday's story", "CNA")))

    page = build_page(db, TODAY, "TLDRDailyBot")

    assert page.index("Today's story") < page.index("Monday's story")
    assert "Today" in page and "Monday" in page
    assert 'href="https://t.me/TLDRDailyBot?start=web"' in page


def test_before_brief_time_says_when_todays_brief_arrives():
    db = FakeRedis()
    storage.save_brief(db, "2026-12-08", brief(story("Yesterday's story", "CNA")))
    page = build_page(db, TODAY)
    assert "arrives at 10 AM" in page
    assert "Yesterday" in page


def test_markers_and_links():
    db = FakeRedis()
    storage.save_brief(db, "2026-12-09", brief(
        story("Big story", "CNA", "Straits Times", tags=["💰 Your wallet"],
              thread={"title": "Earlier headline", "date": "2026-12-08", "days": 1})))

    page = build_page(db, TODAY)

    assert "🔥" in page and "Straits Times 🔒" in page and "💰 Your wallet" in page
    assert "🧵 Follow-up to Tue’s: Earlier headline" in page
    assert 'href="https://example.com/a?b=1&amp;c=2"' in page  # links are made safe for HTML


def test_headlines_cannot_inject_html():
    db = FakeRedis()
    storage.save_brief(db, "2026-12-09", brief(story("<script>alert(1)</script>", "CNA")))
    page = build_page(db, TODAY)
    assert "<script>alert(1)</script>" not in page


def test_works_without_a_database_or_username():
    page = build_page(None, TODAY)
    assert "No briefs yet" in page
    assert "t.me" not in page


def test_tag_colours_arent_used_to_style_anything_else():
    # ".sky" once styled both the Students tag and the hero's background, so the
    # tag stretched over its whole card. Tag colours may only appear as ".chip.sky".
    page = build_page(None, TODAY)
    for colour in [*TAG_COLOURS.values(), "sand"]:
        assert f".chip.{colour} " in page
        assert not re.search(rf"(?<!\.chip)\.{colour}(?![\w-])", page), colour


EPISODE = {"version": "v", "day": "2026-12-06", "seconds": 126, "audio": "https://s/v.mp3", "video": "https://s/v.mp4",
           "cover": "https://s/v.jpg", "photos": [{"credit": "Ann, CC BY 4.0", "page": "https://commons.example/a"}],
           "stories": [{"title": "<b>Big</b> story", "link": "https://x?a=1&b=2", "covered_by": ["CNA"]}]}


def test_shows_the_latest_sunday_episode():
    db = FakeRedis()
    assert 'id="sunday"' not in build_page(db, TODAY)  # none yet
    storage.save_website_episode(db, EPISODE)
    page = build_page(db, TODAY)
    assert 'src="https://s/v.mp4"' in page and 'src="https://s/v.mp3"' in page and 'poster="https://s/v.jpg"' in page
    assert "06 December 2026" in page and "about 2 minutes" in page and "Ann, CC BY 4.0" in page
    assert "&lt;b&gt;Big&lt;/b&gt; story" in page and 'href="https://x?a=1&amp;b=2"' in page


def test_only_mentions_the_telegram_version_if_everyone_can_get_it(monkeypatch):
    db = FakeRedis()
    storage.save_website_episode(db, EPISODE)
    for offered in (False, True):
        monkeypatch.setattr(episodes, "OFFER_TO_EVERYONE", offered)
        assert ("Subscribers can ask" in build_page(db, TODAY)) == offered
