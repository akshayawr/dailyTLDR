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
    },
]

WORLD_FEEDS = [
    {
        "name": "BBC",
        "url": "https://feeds.bbci.co.uk/news/world/rss.xml",
    },
    {
        # Reuters shut down its own RSS feeds in 2020, so we use a free
        # Google News search that only returns reuters.com articles.
        "name": "Reuters",
        "url": "https://news.google.com/rss/search?q=site:reuters.com+world&hl=en-SG&gl=SG&ceid=SG:en",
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

# How many headlines to show in each section.
HEADLINES_PER_SECTION = 3
