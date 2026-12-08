"""
Tests for reading more than the headline: the article reader, smarter
ranking and preferring free outlets. Run them with:  pytest
"""

from tldr.news.article import pick_paragraphs
from tldr.news.brief import singapore_priority, tell_me_more_message
from tldr.news.fetch import rank_headlines

ARTICLE_HTML = """
<html><body>
  <header><p>Menu: Singapore · Asia · World · Business · Sport · Lifestyle</p></header>
  <article>
    <figure><figcaption><p>A photo caption that is long enough to look like a paragraph but is not one.</p></figcaption></figure>
    <p>The current prescribed limits for alcohol have been in force since 1985.</p>
    <p>By Jane Tan</p>
    <p>SINGAPORE: Motorists will face lower legal alcohol limits from Mar 1 next year, the minister said.</p>
    <p>The breath alcohol limit will be lowered from 35mcg of alcohol in 100ml of breath to 15mcg.</p>
    <p>Sign up for our newsletter to get the latest news delivered to your inbox every day.</p>
    <p>The blood alcohol limit will also be lowered from 80mg of alcohol in 100ml of blood to 30mg.</p>
    <p>A fourth paragraph that should not be included because three is the maximum we show.</p>
  </article>
  <footer><p>Copyright Mediacorp 2026. All rights reserved. Long footer text goes here.</p></footer>
</body></html>
"""


def story(title, source="CNA", blurb="", paywalled=False, **extra):
    return {"title": title, "blurb": blurb, "link": f"https://{source}.example/{title}",
            "source": source, "paywalled": paywalled, **extra}


# --- Reading the article -----------------------------------------------------------

def test_picks_the_first_real_paragraphs():
    paragraphs = pick_paragraphs(ARTICLE_HTML, skip_text="The current prescribed limits for alcohol have been in force since 1985.")
    assert paragraphs == [
        "SINGAPORE: Motorists will face lower legal alcohol limits from Mar 1 next year, the minister said.",
        "The breath alcohol limit will be lowered from 35mcg of alcohol in 100ml of breath to 15mcg.",
        "The blood alcohol limit will also be lowered from 80mg of alcohol in 100ml of blood to 30mg.",
    ]


def test_page_without_paragraphs():
    assert pick_paragraphs("<html><body><div>Please enable JavaScript</div></body></html>") == []


# --- Tell me more message ----------------------------------------------------------

def test_tell_me_more_falls_back_to_the_summary():
    headline = story("Big news", source="Guardian", blurb="What happened in one line.", covered_by=["Guardian"])
    text, _ = tell_me_more_message(headline, [], "save:world:0")
    assert "What happened in one line." in text
    assert "doesn't let me read the article" in text


def test_tell_me_more_explains_jargon_from_the_paragraphs():
    headline = story("Central bank decision", covered_by=["CNA"])
    text, _ = tell_me_more_message(headline, ["MAS kept its policy unchanged on Tuesday."], "save:singapore:0")
    assert "<b>MAS</b>" in text


def test_paywalled_articles_are_marked():
    headline = story("Story", source="Straits Times", covered_by=["Straits Times"])
    text, buttons = tell_me_more_message(headline, ["A paragraph long enough to count as one."], "save:singapore:0")
    assert "Straits Times 🔒" in text
    assert buttons[0][0]["text"] == "Open full article 🔒"


# --- Smarter ranking ---------------------------------------------------------------

def test_crime_stories_rank_below_everyday_stories():
    feed = [story("Man arrested for robbery in Jurong"), story("MRT fares to rise next year"),
            story("New library opens in Punggol")]
    titles = [h["title"] for h in rank_headlines([feed], 3, priority=singapore_priority)]
    assert titles == ["MRT fares to rise next year", "New library opens in Punggol", "Man arrested for robbery in Jurong"]


def test_coverage_still_beats_priority():
    cna = [story("MRT fares to rise next year"), story("Police probe Jurong West armed robbery case")]
    st = [story("Jurong West armed robbery case probed by police", source="ST")]
    picked = rank_headlines([cna, st], 1, priority=singapore_priority)
    assert "robbery" in picked[0]["title"]


# --- Preferring free outlets -------------------------------------------------------

def test_free_outlet_is_used_when_it_covers_the_same_story():
    st = [story("Singapore to lower drink-driving alcohol limits from March", source="Straits Times", paywalled=True)]
    cna = [story("Singapore lowers alcohol limits for drink-driving from March", source="CNA")]
    picked = rank_headlines([st, cna], 1)
    assert picked[0]["source"] == "CNA"
    assert picked[0]["covered_by"] == ["CNA", "Straits Times"]


def test_paywalled_story_is_kept_when_no_free_outlet_has_it():
    st = [story("Hawker centre opens in Punggol", source="Straits Times", paywalled=True)]
    picked = rank_headlines([st], 1)
    assert picked[0]["source"] == "Straits Times"


def test_readable_outlet_is_used_instead_of_one_that_blocks_the_bot():
    guardian = [story("Husband named as suspect in death of Ethiopian athlete", source="Guardian", unreadable=True)]
    bbc = [story("Ethiopian athlete's husband named as suspect in her death", source="BBC")]
    assert rank_headlines([guardian, bbc], 1)[0]["source"] == "BBC"
