"""Ordinary chat: a greeting, a poem, an everyday question. The AI answers from what it knows, with
nothing looked up. What it may not do is state a fact or a figure about a company or a market, which
only comes from the data, or say what to buy."""

from __future__ import annotations

import re

HELLO = (
    "Hey! Ask me about any company in the S&P 500, your reports or your watchlist, or just chat."
)
THANKS = "You’re welcome. Ask away if anything else comes up."
BYE = "See you. This chat stays in the sidebar."
ABOUT = (
    "I’m Ask, the chat inside Tearsheet. I answer questions about S&P 500 companies from your saved"
    " reports, SEC filings and prices, with tables, charts and sources. I can also explain ideas and"
    " chat about everyday things. Try “Compare Apple and Nvidia” or “What are Nvidia’s biggest risks?”"
)
NEEDS_AI = "Replying to this needs the AI, and it couldn’t be reached this time."
NO_REPLY = (
    "I couldn’t put a good reply together for that. Try asking it another way, or name a company and"
    " I’ll look it up."
)

_WHO = r"(?:\s+(?:there|again|everyone|mate|man|bro|dude|buddy|friend|claude|tearsheet|you))?"
_SMALL = {
    ABOUT: r"(?:who|what)\s+(?:are|r)\s+(?:you|u)|what\s+(?:can|do)\s+(?:you|u)\s+do"
    r"|what\s+can\s+i\s+ask(?:\s+you)?|how\s+do(?:es)?\s+(?:this|you)\s+work|help",
    HELLO: r"hi+|hey+|hello+|hiya|howdy|yo+|sup|wass?up|what['’]?s\s+(?:up|good|new)"
    r"|what\s+is\s+up|good\s+(?:morning|afternoon|evening)"
    r"|how\s+(?:are|r)\s+(?:you|u)(?:\s+doing)?(?:\s+today)?"
    r"|how['’]?s\s+(?:it\s+going|things|your\s+day)|how\s+is\s+it\s+going",
    THANKS: r"thanks(?:\s+(?:a\s+lot|so\s+much))?|thank\s+(?:you|u)(?:\s+(?:so|very)\s+much)?|thx"
    r"|cheers|cool|nice|great|awesome|perfect|ok(?:ay)?|got\s+it|lol|haha+",
    BYE: r"(?:good\s?)?bye(?:\s+bye)?|see\s+(?:you|ya)(?:\s+later)?|good\s?night|later",
}
_ONE = re.compile("|".join(f"(?:{p})" for p in _SMALL.values()), re.I)
_ALL = re.compile(rf"^(?:(?:{_ONE.pattern}){_WHO}[\s,.!?;:)(]*(?=\s|[,.!?;:)(]|$|(?<=\s)))+$", re.I)


def small_talk(text: str) -> str | None:
    """Code's own reply when a message is a greeting, a thank you and the like and nothing more."""
    text = " ".join(text.split())
    if not text or len(text) > 80 or not _ALL.match(text):
        return None
    for reply, pattern in _SMALL.items():
        if re.search(rf"(?<!\w)(?:{pattern})(?!\w)", text, re.I):
            return reply
    return None


# Asked for as play: a company in it is a character, not a question about the company.
PLAY = re.compile(
    r"\b(?:joke|poem|haiku|limerick|song|lyrics|rap|riddle|pun|bedtime\s+story)s?\b", re.I
)
# What is bought and sold on a market, so what the rules answer or nobody here does.
INVESTING = re.compile(
    r"\b(?:stocks?|shares?|invest\w*|portfolio|savings|retirement|funds?|etfs?|bonds?|options"
    r"|crypto\w*|\w*coins?|ethereum|gold|silver|market)\b",
    re.I,
)
# Names with a number in them that say nothing about how a market did.
_THE_INDEX = re.compile(r"\bS&P\s+500\b(?!\s+(?:compan|stocks|names))", re.I)
_NAMES = re.compile(r"\bS&P\s+500\b|\b(?:10-[KQ]|8-K)s?\b|\b24/7\b|\b12-month\b", re.I)
_PRICED = re.compile(
    r"\b(?:stocks|stock\s+(?:price|market|exchange)|share\s+price|nasdaq|dow(?:\s+jones)?|s&p"
    r"|crypto\w*|bitcoin|ethereum|gold|silver|oil)\b",
    re.I,
)
_RATES = re.compile(r"\b(?:interest\s+rates?|mortgage\s+rates?|inflation|gdp)\b", re.I)
_LATELY = re.compile(
    r"\b(?:now|today|currently|right\s+now|at\s+the\s+moment|lately|recently|this\s+(?:year|month|week))\b",
    re.I,
)
_MADE_OF = re.compile(
    r"\b(?:revenues?|sales|profits?|earnings|margins?|dividends?|debt|share\s+price|stock\s+price"
    r"|market\s+(?:value|cap)|guidance)\b",
    re.I,
)
# "I can look up Apple's margins" and "ask me about Apple's debt" promise a look, and claim nothing.
_OFFER = re.compile(
    r"\b(?:i\s+can|i\s+could|i['’]?ll|ask\s+(?:me|about|for)|want\s+me\s+to|try|like|such\s+as"
    r"|do\s+you\s+want|would\s+you\s+like)\b|\?\s*$",
    re.I,
)


def tidy(text: str) -> str:
    """Its lines kept apart, without the marks the page doesn't draw."""
    # Half of an emoji can be shown but never saved.
    rows = text.encode("utf-8", "ignore").decode().replace("**", "").splitlines()
    rows = [re.sub(r"^\s*(?:#{1,6}|[-*•])\s+", "", " ".join(r.split())) for r in rows]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(rows)).strip()


def claims(text: str, *, company: bool, happened: bool) -> list[str]:
    """What a sentence says as fact about a company or a market. `company`: it names one."""
    plain = _NAMES.sub(" ", _THE_INDEX.sub("the S&P", text))
    number = re.search(r"\d", plain) is not None
    if company and (number or ((happened or _MADE_OF.search(plain)) and not _OFFER.search(plain))):
        return ["a fact about a company, which only comes from the data"]
    if number and (_PRICED.search(plain) or (_RATES.search(plain) and _LATELY.search(plain))):
        return ["a figure about a market, which nothing here can check"]
    return []
