"""
"Why it matters to you" tags, like 💰 Your wallet or 🌐 Big picture.

Each tag has a list of keywords. If a story's title or summary mentions one,
the story gets that tag. To change what gets tagged, edit the lists below.

Keywords in lowercase match any capitalisation and plurals ("price" matches
"Prices"). Keywords with capitals must match exactly ("AI" won't match "said").
"""

from tldr.news.fetch import mentions

MAX_TAGS = 2  # at most this many tags per story, so the brief stays tidy

TAGS = {
    "💰 Your wallet": [
        "price", "inflation", "GST", "CPF", "COE", "HDB", "BTO", "rent", "rental",
        "salary", "salaries", "wage", "interest rate", "mortgage", "fare", "tax",
        "cost of living", "subsidy", "subsidies", "payout", "voucher", "refund",
        "Budget", "savings", "loan",
    ],
    "🌐 Big picture": [
        "AI", "artificial intelligence", "tariff", "trade war", "recession", "Fed",
        "election", "semiconductor", "chip", "layoff", "job cuts", "startup",
        "merger", "acquisition", "IPO", "supply chain", "cyberattack", "climate",
        "sanction", "GDP",
    ],
    "🇸🇬 SG life": [
        "MRT", "LRT", "bus", "hawker", "haze", "HDB", "BTO", "CPF", "COE", "NS",
        "national service", "Changi", "NDP", "CDC", "ERP", "LTA", "NEA",
    ],
    "🎓 Students": [
        "student", "university", "universities", "NUS", "NTU", "SMU", "SUTD", "SIT",
        "exam", "scholarship", "internship", "graduate", "MOE", "polytechnic",
    ],
}


def tags_for(headline):
    """The tags for one headline, e.g. ["💰 Your wallet"]."""
    text = f"{headline['title']} {headline['blurb']}"
    matching = [tag for tag, keywords in TAGS.items() if any(mentions(text, k) for k in keywords)]
    return matching[:MAX_TAGS]
