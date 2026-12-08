"""
Tests for tldr/news/fetch.py. Run them with:  pytest

Each test calls a function with example input and checks ("asserts") that the
output is what we expect. None of these tests use the internet - they use
made-up headlines, so they're fast and always give the same result.
"""

from tldr.news.fetch import clean_text, make_blurb, rank_headlines, same_story, take_turns


def headline(title, source):
    """Make a fake headline for testing."""
    return {"title": title, "blurb": "", "link": f"https://example.com/{len(title)}", "source": source}


# --- clean_text -------------------------------------------------------------

def test_clean_text_removes_html_tags_and_codes():
    assert clean_text("<p>Prices up&nbsp;5% &amp; rising</p>") == "Prices up 5% & rising"


# --- make_blurb -------------------------------------------------------------

def test_blurb_keeps_only_first_sentence():
    assert make_blurb("First sentence. Second sentence.", "Title") == "First sentence."


def test_blurb_is_empty_when_it_just_repeats_the_title():
    assert make_blurb("Big news today - Reuters", "Big news today") == ""


def test_long_blurb_is_shortened_with_dots():
    blurb = make_blurb("word " * 100, "Title")
    assert len(blurb) <= 163
    assert blurb.endswith("...")


# --- same_story -------------------------------------------------------------

def test_same_story_matches_differently_worded_headlines():
    assert same_story(
        "Ex-EDB manager admits to retaining government documents in breach of Official Secrets Act",
        "Ex-EDB manager admits to Official Secrets Act offence; kept documents",
    )


def test_same_story_does_not_match_unrelated_headlines():
    assert not same_story(
        "South Korean minister nominee apologises for Singapore remarks",
        "South Korean battery maker resumes production after cyberattack",
    )


# --- take_turns -------------------------------------------------------------

def test_take_turns_alternates_between_lists():
    assert take_turns([["a1", "a2", "a3"], ["b1"]]) == ["a1", "b1", "a2", "a3"]


# --- rank_headlines ---------------------------------------------------------

def test_story_covered_by_two_outlets_goes_first():
    cna = [headline("MRT fares to rise next year", "CNA"),
           headline("Singapore GDP growth beats forecasts in third quarter", "CNA")]
    st = [headline("Hawker centre opens in Punggol", "ST"),
          headline("Singapore third quarter GDP growth beats forecasts", "ST")]

    picked = rank_headlines([cna, st], how_many=3)

    assert "GDP" in picked[0]["title"]
    assert picked[0]["covered_by"] == ["CNA", "ST"]


def test_same_story_is_not_shown_twice():
    cna = [headline("Singapore GDP growth beats forecasts in third quarter", "CNA")]
    st = [headline("Singapore third quarter GDP growth beats forecasts", "ST")]

    picked = rank_headlines([cna, st], how_many=3)

    assert len(picked) == 1


def test_already_sent_headlines_are_skipped():
    cna = [headline("Old story", "CNA"), headline("Fresh story", "CNA")]

    picked = rank_headlines([cna], how_many=1, skip_titles={"Old story"})

    assert picked[0]["title"] == "Fresh story"


def test_sources_are_mixed():
    cna = [headline("MRT fares to rise next year", "CNA"),
           headline("New hawker centre opens in Punggol", "CNA"),
           headline("Haze expected to return this weekend", "CNA")]
    st = [headline("Changi Airport sees record December travel", "ST"),
          headline("Parliament debates housing grants", "ST"),
          headline("National Day Parade tickets go on sale", "ST")]

    picked = rank_headlines([cna, st], how_many=3)

    assert [h["source"] for h in picked] == ["CNA", "ST", "CNA"]


def test_blurb_uses_only_the_first_paragraph_of_the_summary():
    summary = "<p>Athlete found dead at home is latest in string of cases</p><p>The athlete was 20 years old.</p>"
    assert make_blurb(summary, "Title") == "Athlete found dead at home is latest in string of cases"
