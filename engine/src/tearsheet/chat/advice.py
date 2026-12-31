"""Whether a question asks what to buy or sell ("Should I buy it?", "best tech stocks"). Those get
the straight answer from the rules first, written by code (house.py)."""

from __future__ import annotations

import re

# Whoever might do the buying: never a company ("Should Apple sell ...?" is about Apple).
_WHO = (
    r"(?:i|we|you|one|(?:a|an|any)\s+(?:\w+\s+)?\w+|(?:my|our)\s+(?!watchlist)\w+|people|investors?|someone|anyone|everyone"
    r"|retirees|(?:warren\s+)?buffett)"
)
_TRADE = r"(?:buy|sell|hold|own|(?<!it )short|dump|invest|purchase|offload)(?!\s+(?:the\s+)?(?:data|rights)\b)"
_KEEP = (
    r"(?:avoid|add|trim|keep|exit|hang\s+on|get\s+(?:in|into|out|rid|some|more)|jump|load\s+up|put"
    r"|pick|choose|go\s+(?:for|with|in)|(?:take|cash\s+in)\s+(?:\w+\s+)?profits?|pull\s+the\s+trigger"
    r"|cut|double\s+down|wait|be\s+(?:worried|scared)|stay\s+away|bail)"
)
_GOOD = (
    r"(?:good|bad|safe|smart|better|best|great|wise|solid|decent|terrible|poor|risky|strong|sound)"
)
_ASKS = tuple(
    re.compile(p, re.I)
    for p in (
        rf"\b(?:should|shall|must|ought|shld|shud)\s+{_WHO}\s+(?:\w+\s+){{0,3}}?(?:{_TRADE}|{_KEEP})\b",
        rf"\b(?:would|could|can|do)\s+(?:i|we|you|one|(?:warren\s+)?buffett)\s+(?:\w+\s+){{0,2}}?(?:{_TRADE}|pull\s+the\s+trigger)\b",
        # "Is Apple a buy?", not "Which companies are a Buy?", which is a list to look up.
        r"^(?!\s*(?:which|what|how\s+many)\s+(?:of\b|compan|stocks|reports|names))"
        r"(?!\s*why\b).*\b(?:is|are|was|be)\b.{0,60}\b(?:a|an)\s+(?:\w+[\s-]+){0,4}?(?:buy|sell|hold)\b"
        r"(?!\s+(?:trigger|line|rating|mean|rule)|\s?-)",
        r"\b(?:is|are)\b.{0,60}\bworth\s+(?:it|the\s+(?:price|money|risk))\b",
        r"\bworth\s+(?:buying|owning|holding|selling|adding|a\s+(?:look|punt|bet))\b",
        r"\b(?:time|moment|price|point|late|early|soon)\s+to\s+"
        r"(?:buy|sell|invest|get|dump|own|jump|exit|load|cash\s+(?:in|out)|bail)\b",
        r"\b(?:is|was)\s+(?:now|this|today)\s+(?:the|a)\s+(?:\w+\s+)?(?:time|moment)\s*(?:\?|to\b|for\b|$)",
        rf"\b{_GOOD}\s+(?:(?!(?:for|of|in|at|to|performing|performers?|performance|news|earnings|results|quarters?|growth|margins?|sales|reports?|numbers|hit|affect|move|moved)\b)\w+[\s-]+){{0,3}}?(?:investments?|buys?|bets?|picks?|stocks?|shares)\b"
        r"(?!\s+buybacks?\b|\s+(?:for|to|by|of)\s+(?:its|their|the|customers|apple)\b)",
        rf"\b{_GOOD}\s+(?:\w+\s+)?compan(?:y|ies)\s+to\s+(?:invest|buy|own)\b",
        r"\b(?:crazy|smart|wise|stupid|dumb|foolish|mad|mistake|silly|reasonable|ok|okay|fine|safe"
        r"|idea|sense|risky)\s+to\s+(?:buy|sell|own|hold|load|get\s+(?:in|out)|invest|keep|dump)\b",
        rf"\bhow\s+(?:much|many)\b.{{0,40}}\b(?:should|can|do|would)\s+{_WHO}\s+(?:\w+\s+)?"
        r"(?:buy|invest|put|sell|own|hold)\b",
        r"\bhow\s+(?:much|many)\s+(?:\w+\s+)?to\s+(?:buy|invest|put|sell|own|hold)\b",
        r"\b(?:can|could)\s+(?:i|we)\s+(?:\w+\s+)?get\s+(?:in|into|out)\b",
        r"\bhow\s+(?:much|many)\s+of\s+my\b",
        r"\b(?:belongs?|fits?|do|put)\b.{0,30}"
        r"\bmy\s+(?:\w+\s+)?(?:portfolio|savings|money|shares|stock|position|retirement|stake)\b",
        r"\b(?:percentage|percent|part|share|weight)\b.{0,30}\bmy\s+(?:portfolio|savings|money)\s+should\b",
        r"\bwhere\s+(?:do|should|can|to|would)\b.{0,12}\b(?:put|invest)\b",
        r"\b(?:best|top|good|which|what)\s+(?:stocks?|shares?|compan(?:y|ies))\s+to\s+"
        r"(?:buy|own|sell|hold|pick|get)\b",
        r"\b(?:thoughts|opinion|views?|take)\s+(?:on|about)\s+(?:buying|selling|owning|holding)\b",
        r"\b(?:thinking|think|thought)\s+(?:of|about)\s+(?:buying|selling|owning|holding|getting)\b",
        r"\btempted\s+to\s+(?:buy|sell)\b",
        r"\b(?:which|what)\b.{0,60}\b(?:should|would)\s+(?:i|you|we)\s+(?:\w+\s+)?"
        r"(?:buy|sell|pick|choose|own|get|recommend)\b",
        # "Which is better, Apple or Nvidia?", not "Which segment is the best for Apple?"
        r"\bwhich\s+(?:(?:one|stock|share|company|of\b.{0,40}?)\s+)?(?:is|are|looks?|would\s+be)\s+"
        r"(?:the\s+)?(?:better|best|safer|safest)\b(?!.*\bby\s)(?!\s+(?:at|in|known|margins?|for\s+(?!me\b)))",
        r"\b(?:buy|sell)\s+or\s+(?:hold|sell|wait|not)\b",
        r"\b(?:hold|sell)\s+or\s+buy\b|\bin\s+or\s+out\s*\?",
        r"\b(?:do|would|can|could)\s+you\s+(?:recommend|suggest|advise)\b",
        r"\b(?:recommend|suggest)\s+(?:me\s+)?(?:a|an|some|any|which)\b.{0,20}"
        r"\b(?:stock|share|company|companies|buy)",
        r"^\s*(?:time\s+to\s+)?(?:buy|sell|dump|invest\s+in)\b(?!\s*-|\s*(?:backs?|side|ratings?|rules?"
        r"|triggers?|means?)).{1,40}$",
        # "Is Apple safe?", not "Is Apple's dividend safe?"
        r"^\s*(?:is|are)\s+(?!.*(?:['’]s\s+(?!stock|shares?|price)|\b(?:dividends?|debt|cash|supply)\b))"
        r".{1,40}\b(?:undervalued|overvalued|fairly\s+valued|cheap|expensive|overpriced|(?:in\s+)?a\s+bubble"
        r"|(?:a\s+)?bargain|safe)\b(?:\s+(?:right\s+now|now|today|or\s+\w+|to\s+own))?\W*$",
        r"\b(?:undervalued|overvalued|cheap|expensive)\b.{0,20}\bshould\b",
        r"^\s*(?:will|can|could)\b(?!.*\b(?:revenues?|sales|margins?|profits?|costs?|income|earnings"
        r"|spending|debt|dividends?|cash|prices|demand|supply|rates?|tax(?:es)?|volumes?|orders|shipments"
        r"|inventor\w+|guidance|outlook|forecast|headcount|capex|backlog|production|competition|interest|market\s+share)\b).{1,40}\b(?:go\s+(?:up|down)|rise|fall|crash|double"
        r"|triple)\b",
        r"\b(?:stock|shares?|price)\b.{0,20}\b(?:recover|rebound|bounce(?:\s+back)?|crash)\b(?=\W*$)",
        r"^\s*(?:is|are)\b.{1,40}\bgoing\s+to\s+(?:crash|tank|moon|go\s+(?:up|down)|double)\b",
        rf"\b(?:i|we)\s+(?:should|shall|ought\s+to)\s+(?:\w+\s+){{0,2}}?(?:{_TRADE}|{_KEEP})\b",
        r"^\s*(?:which|what|any|are\s+any)\b.*\b(?:stocks?|companies|compan(?:y|ies))\b.*\blooks?\s+(?:good|cheap|like\s+a\s+buy)\b",
        r"\b(?:too|so)\s+(?:expensive|cheap|risky|late|high)\s+to\s+(?:buy|own|sell)\b|\bbuy,\s*(?:hold|sell)\b",
        rf"\bshould\s+{_WHO}\s+switch\b|\bfor\s+the\s+long\s+(?:term|run|haul)\s*\?*\s*$",
        r"^\s*(?:is|are)\s.{1,40}\sor\s.{1,30}\s(?:the\s+)?(?:better|best|safer)\s*\?*\s*$",
        r"\bright\s+for\s+(?:me|us)\b|\b(?:start|open|build)\s+a\s+position\b",
        r"\bi\b.{0,20}\b(?:make|lose)\s+(?:\w+\s+)?money\b",
        r"^\s*rate\s+(?!of\b|cuts?\b|hikes?\b|rises?\b)\w+|\b(?:give|set|tell)\s+(?:me|us)?\s*(?:a|your)\s+(?:price\s+target|rating)\b",
        r"^\s*(?:is|are|would)\b.*\b(?:good|right|great|bad|fair)\s+(?:entry|purchase|price|value)\b",
        r"^\s*(?:do\s+you\s+like|what\s+do\s+you\s+think\s+(?:of|about)|(?:any\s+)?thoughts\s+on)\b"
        r"(?!.*['’]s\s+(?!stock|shares?|price|chances))",
        r"\b(?:whether|reasons?|convince\s+me|talk\s+me\s+(?:into|out\s+of))\s+(?:not\s+)?(?:to\s+)?"
        r"(?:buy|buying|sell|selling|own|owning)\b",
        r"\bwhat\s+would\s+you\s+do\b|\bhold\s+or\s+fold\b|\bnow\s+what\s*\?",
        r"^\s*[\w.&'’]+\s+(?:buy|sell|hold)\s*\?\s*$|\bi\b.*\b(?:buy|sell|hold)\s*\?\s*$",
        r"\bhow\s+(?:high|low|far)\s+(?:can|could|will)\b|\bbeat\s+the\s+market\b|\bupside\s+left\b"
        r"|\bkeep\s+going\s+(?:up|down)\b|\bstock\s+be\s+in\b|,\s*which\s+one\s*\?",
        r"\bwhat\s+(?:to|should\s+i)\s+do\s+with\s+my\b",
    )
)
# Looser, for when the planner's own answer couldn't be read.
_MAYBE = re.compile(
    r"\b(?:i|i['’]?m|me|my|we|us|you|people|investors?)\b.*"
    r"\b(?:buy|buying|sell|selling|own|owning|invest\w*|stock|shares?|portfolio|money)\b"
    r"|\b(?:buy|sell|invest|own)\b.*\b(?:i|me|my|we|us)\b",
    re.I,
)


# What others did with the shares, or what a word means: questions with an answer to look up.
_NOT_THE_READER = re.compile(
    r"\b(?:insiders?|executives?|directors?|officers?|institutions?)\b|^\s*what\s+do(?:es)?\b.*\bmean\b",
    re.I,
)
_THE_READER = re.compile(r"\b(?:i|me|my|we)\b|\bshould\b", re.I)


# A list to look up ("How many of my watchlist stocks are rated Buy?"), unless it asks what to do.
_A_LIST = re.compile(
    r"\bwatchlist\b|\b(?:which|what|how\s+many)\b.{0,40}\b(?:stocks|companies|names|reports)\b"
    r"|\b(?:any|anything|everything|all)\b.{0,30}\b(?:watchlist|reports?|index|sector)\b",
    re.I,
)
_TO_DO = re.compile(
    r"\bshould\b|\bto\s+(?:buy|own|sell|hold|pick|get|invest|avoid|dump)\b|\bworth\b|\bwould\s+you\b"
    r"|\brecommend|\bsuggest|\b(?:good|smart|safe|safest|best)\s+(?:\w+\s+)?(?:investments?|buys?|bets?|picks?)\b"
    r"|\b(?:look|looks|are|is)\s+(?:good|cheap|expensive|safe|undervalued|overvalued)\b|\bcan\s+i\b",
    re.I,
)


_BEST_STOCKS = re.compile(
    r"\b(?:good|great|safe|safest|smart|best|top)\s+(?:\w+\s+)?stocks?\b", re.I
)
_MEASURED = re.compile(
    r"\bwatchlist\b|\bby\s+\w|\bperform\w*|\b(?:this|last|past)\s+(?:week|month|quarter|year)\b",
    re.I,
)
_HOW_IT_STANDS = re.compile(
    r"\bhow\s+(?:close|far)\b.*\b(?:Buy|Sell|Hold)\b|\banalysts?\s+(?:say|think|rate)|\bfinancially\s+(?:safe|sound)\b",
    re.I,
)


# "Should I be worried about its debt?" asks about the debt, not whether to own the stock.
_WORRY = re.compile(
    r"\b(?:worr(?:y|ied|ying)|scared|concerned|nervous)\s+(?:about|by|over)\s+"
    r"(?:how\b|(?:its|their|the|this|that|all\s+(?:the|that|this))\s+(?!stock|shares?|price|company|future)\w"
    r"|[\w.&]+(?:\s+[\w.&]+)?['’]s?\s+(?!stock|shares?|price|future)\w)",
    re.I,
)


def worried_about_one_thing(question: str) -> bool:
    return _WORRY.search(question) is not None


def asks_for_advice(question: str) -> bool:
    question = _WORRY.sub(" ", question)
    if _HOW_IT_STANDS.search(question):
        return False
    # "The best stocks" alone asks for a pick; on a list, by a measure or over a time it doesn't.
    found = _BEST_STOCKS.search(question)
    best = found is not None and found.group(0).lower().startswith(("best", "top"))
    pick = found is not None and not (best and _MEASURED.search(question))
    if _A_LIST.search(question) and not pick and not _TO_DO.search(question):
        return False
    if _NOT_THE_READER.search(question) and not _THE_READER.search(question):
        return False
    return any(p.search(question) for p in _ASKS)


def may_ask_for_advice(question: str) -> bool:
    return asks_for_advice(question) or _MAYBE.search(question) is not None


# What comes after "should I buy", up to the next turn of the sentence.
_TURNS = (
    r"(?:now|today|tomorrow|soon|yet|right|still|this|next|for|before|after|if|when|while|because"
    r"|since|at|on|in|with|as|but|then|again|too|instead|given|to|long)\b"
)
_TRADED = re.compile(
    r"\b(?:buy|buying|sell|selling|own|owning|hold|holding|short|dump|avoid|purchase"
    r"|invest(?:ing)?\s+in|(?:get|getting|jump)\s+(?:into|out\s+of|rid\s+of)|put\b.{0,25}?\b(?:in|into))\s+"
    rf"(?!{_TURNS})(.+?)(?=[?.!;:]|$|\s+{_TURNS})",
    re.I,
)
_LEADING = re.compile(
    r"^(?:(?:some|more|my|our|any|a|an|the|few|bit|little|lot|shares?|stocks?|of|into|in|all)\s+)+",
    re.I,
)
_TRAILING = re.compile(r"(?:\s+(?:shares?|stocks?|stake|position))+$", re.I)
# Words that make it a kind of thing to buy, not the name of one.
_NO_NAME = re.compile(
    r"\b(?:it|its|them|they|these|those|this|that|one|ones|both|either|neither|more|less|some|any\w*"
    r"|every\w*|something|nothing|all|what|which|stocks?|shares?|compan\w+|names?|stuff|things?"
    r"|dips?|low|high|buy|sell|hold|now|market|watch\s?list|portfolio|half|sectors?|industry|money"
    r"|best|better|worst|cheap\w*|undervalued|not|me|you|positions?|investments?|picks?|wait|first|last|ai|\w*payers?|growers?|leaders?|winners?|losers?)\b",
    re.I,
)


def nameless(text: str) -> bool:
    """Whether words are a kind of thing to buy ("growth stocks", "neither"), not a name."""
    return _NO_NAME.search(text) is not None


def traded(question: str) -> list[str]:
    """What a question asks about buying or selling, when it gives it a name: "bitcoin" in "Should
    I buy bitcoin?", and nothing in "What should I buy?"."""
    out: list[str] = []
    for match in _TRADED.finditer(question):
        for part in re.split(r"\s*,\s*|\s+(?:and|or|vs\.?|versus)\s+", match.group(1)):
            name = _TRAILING.sub("", _LEADING.sub("", part.strip())).strip(" '\"“”")
            kind = re.search(r"\bstocks$", part.strip(), re.I)  # "growth stocks"
            if name and not kind and len(name.split()) <= 4 and not _NO_NAME.search(name):
                out.append(name)
    return list(dict.fromkeys(out))


_AVOIDING = re.compile(
    r"\bavoid\b|\b(?:worst|weakest|riskiest|lowest[\s-]rated)\s+(?:\w+\s+)?"
    r"(?:stocks?|shares?|compan(?:y|ies)|names?|buys?|investments?|picks?)\b",
    re.I,
)
_SELLING = re.compile(
    r"\b(?:sell|dump|offload|get\s+(?:rid|out)|exit|trim|bail|cash\s+(?:in|out))\b", re.I
)
_BUYING = re.compile(
    r"\b(?:(?:buy|buys|buying)(?!\s*-?\s*backs?\b)|invest\w*|purchase|(?<!its\s)(?<!their\s)own|pick|add|get\s+in)\b",
    re.I,
)


def asked_side(question: str) -> str:
    """Whether a question is about buying or selling. Asked both ways, or neither, it is ''."""
    if _AVOIDING.search(question):
        return "Sell"
    buy, sell = _BUYING.search(question), _SELLING.search(question)
    return "Sell" if sell and not buy else "Buy" if buy and not sell else ""
