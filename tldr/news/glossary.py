"""
The jargon buster: plain-English meanings for terms that appear in the news.

When a story mentions one of these terms, the brief adds its meaning at the
bottom, so a headline like "MAS keeps monetary policy unchanged" makes sense
even if you don't know what MAS or monetary policy is.

To add a term, add a line to GLOSSARY. Terms written in lowercase match any
capitalisation and plurals ("tariff" matches "Tariffs"). Terms with capitals
must match exactly ("MAS" won't match "Christmas").
"""

from html import escape

from tldr.news.fetch import mentions

MAX_TERMS = 3  # at most this many explanations per brief

GLOSSARY = {
    # Money and the economy
    "GDP": "Gross domestic product: the total value of everything a country produces. It's the main measure of how big an economy is and whether it's growing.",
    "inflation": "When prices in general go up over time, so each dollar buys a bit less.",
    "CPI": "Consumer price index: tracks the price of a typical basket of things people buy. It's the main way inflation is measured.",
    "recession": "When an economy shrinks for a while instead of growing, often defined as two quarters in a row of falling GDP.",
    "interest rate": "The cost of borrowing money. Higher rates make loans more expensive and saving more rewarding.",
    "central bank": "The institution that manages a country's money and keeps inflation in check, like MAS in Singapore or the Fed in the US.",
    "monetary policy": "How a central bank manages money, interest rates or exchange rates to keep prices stable and the economy healthy.",
    "MAS": "Monetary Authority of Singapore: Singapore's central bank. Instead of setting interest rates, it controls inflation by managing the Singapore dollar's exchange rate.",
    "Fed": "The Federal Reserve, the US central bank. Its interest rate decisions affect borrowing costs and markets around the world, including Singapore.",
    "deficit": "When a government spends more than it earns in a year, so it has to borrow or use its savings.",
    "bond": "A loan you give to a government or company. They pay you interest and return the money at the end.",
    "IPO": "Initial public offering: when a company first sells its shares on a stock exchange, so anyone can buy them.",
    "tariff": "A tax on imported goods. It makes foreign products more expensive, to protect local industries or put pressure on another country.",
    "sanction": "A penalty one country places on another, like a trade ban or freezing its money, to pressure it to change course.",

    # Singapore
    "GST": "Goods and Services Tax: the tax added to most things you buy in Singapore, 9% since 2024.",
    "CPF": "Central Provident Fund: Singapore's compulsory savings scheme. You and your employer put in money every month, for housing, healthcare and retirement.",
    "HDB": "Housing and Development Board: the agency that builds and manages Singapore's public flats, where most Singaporeans live.",
    "BTO": "Build-To-Order: new HDB flats you apply for before they're built, then wait a few years to move in.",
    "COE": "Certificate of Entitlement: a permit you must win in a bidding exercise to own a car in Singapore for 10 years. It keeps car numbers down.",
    "GRC": "Group Representation Constituency: an electoral area where parties contest as a team, which must include at least one minority-race candidate.",
    "PAP": "People's Action Party: Singapore's ruling party, in government since 1959.",
    "Official Secrets Act": "A law that makes it a crime to share or keep government information without permission.",

    # Politics and the world
    "ceasefire": "An agreement to stop fighting, often temporary, usually while peace talks happen.",
    "coalition": "When several parties team up to form a government, because none has enough seats on its own.",
    "confidence vote": "A vote in parliament on whether it still supports the government. Losing one can bring the government down.",
    "ASEAN": "Association of Southeast Asian Nations: a group of Southeast Asian countries, including Singapore, that work together on trade and security.",
    "NATO": "A military alliance of the US, Canada and most of Europe. Members promise to defend each other if attacked.",
}

# Other ways the news writes the same term.
ALIASES = {
    "Federal Reserve": "Fed",
    "interest rates": "interest rate",
    "Monetary Authority of Singapore": "MAS",
    "Goods and Services Tax": "GST",
    "Central Provident Fund": "CPF",
}


def find_terms(text):
    """The glossary terms mentioned in `text`, in the order they first appear."""
    found = {}  # term -> position where it first appears
    for phrase in list(GLOSSARY) + list(ALIASES):
        if mentions(text, phrase):
            term = ALIASES.get(phrase, phrase)
            position = text.lower().find(phrase.lower())
            found[term] = min(position, found.get(term, position))
    return sorted(found, key=found.get)


def jargon_section(headlines):
    """The "📘 Jargon buster" section for the brief, or "" if no terms appear."""
    text = " ".join(f"{h['title']} {h['blurb']}" for h in headlines)
    terms = find_terms(text)[:MAX_TERMS]
    if not terms:
        return ""
    lines = ["<b>📘 Jargon buster</b>"]
    lines += [f"• <b>{escape(term, quote=False)}</b>: {escape(GLOSSARY[term], quote=False)}" for term in terms]
    return "\n".join(lines)
