"""
The news sources the bot reads from.

Each section has a list of RSS feeds. An RSS feed is a free, public web page
(in XML format) that news sites publish, listing their latest articles.

To add or swap a source, just edit the lists below - no other code needs to change.
"""

SINGAPORE_FEEDS = [
    {
        "name": "CNA",
        "url": "https://www.channelnewsasia.com/api/v1/rss-outbound-feed?_format=xml&category=10416",
    },
    {
        "name": "Straits Times",
        "url": "https://www.straitstimes.com/news/singapore/rss.xml",
        # Most ST articles need a subscription. When a free outlet covers the
        # same story, the brief links to that one instead.
        "paywalled": True,
    },
]

WORLD_FEEDS = [
    {
        "name": "BBC",
        "url": "https://feeds.bbci.co.uk/news/world/rss.xml",
    },
    {
        # Free to read, and its feed has the longest summaries of any source we tried.
        # (We used to use Reuters, but its feed had no summaries at all.)
        "name": "Guardian",
        "url": "https://www.theguardian.com/world/rss",
        # The Guardian blocks automated readers, so "Tell me more" can only show
        # its summary. When BBC covers the same story, the brief uses BBC's version.
        "unreadable": True,
    },
]

# For /light: lighter reads for days when you don't want heavy news.
LIGHT_FEEDS = [
    {
        "name": "Straits Times Life",
        "url": "https://www.straitstimes.com/news/life/rss.xml",
    },
    {
        "name": "Good News Network",
        "url": "https://www.goodnewsnetwork.org/feed/",
    },
]

# Singapore stories that mention these go lower in the ranking: individual
# crime and court cases are rarely what you need to know about the day.
# (Only used for Singapore, because "killed" or "court" in world news is
# often the big story, like a war or a landmark ruling.)
LOW_PRIORITY_WORDS = [
    "arrested", "charged", "jailed", "fined", "sentenced", "court", "missing",
    "molest", "robbery", "stabbing", "accident", "allegedly", "suspect", "police",
]

# How many headlines to show in each section.
HEADLINES_PER_SECTION = 3
