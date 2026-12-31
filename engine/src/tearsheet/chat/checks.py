"""The checks every line of an answer passes before it is shown. A line that fails is left out and
counted; it is never put right by guessing."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import lru_cache
from importlib.resources import files
from typing import Any

from tearsheet.chat import private, talk
from tearsheet.chat.figures import _DATE, table_like
from tearsheet.chat.lookups import WATCHLIST
from tearsheet.chat.names import Names
from tearsheet.chat.pack import Item, Line, Pack
from tearsheet.dig import wording_guard
from tearsheet.render import PLACEHOLDER, fill
from tearsheet.verify.numeric_guard import NumericGuard
from tearsheet.verify.quotes import normalize

LONGEST = 1000  # a paragraph of a few sentences
NOT_FOUND = "Not found in what was searched: "
SHORT = 70  # a heading or a point's label
# Where one sentence ends and the next begins, not after "Inc.", "U.S." or an initial.
_SENTENCE = re.compile(
    r"(?<!\b[A-Z]\.)(?<!\bInc\.)(?<!\bCorp\.)(?<!\bCo\.)(?<!\bLtd\.)(?<!\bSt\.)(?<!\bNo\.)"
    r"(?<!\bvs\.)(?<!\be\.g\.)(?<!\bi\.e\.)(?:(?<=[.!?])|(?<=[.!?][”\"]))\s+(?=[A-Z{“\"])"
)
_QUOTED = re.compile(r'"([^"]+)"|“([^”]+)”')
_ABOUT = r"(?:(?:by|about|around|roughly|nearly|almost|some|just|only|over|more\s+than|sharply,?|another|a\s+further|an\s+estimated)\s+)*"
_RISES = (
    r"(?:rose|risen|rises|rising|grew|grown|growing|gained|gaining|climbed|jumped|increased"
    r"|increasing|surged|soared|added|up|higher|improved)"
)
_FALLS = (
    r"(?:fell|fallen|falls|falling|dropped|declined|declining|lost|slid|sank|slipped|decreased"
    r"|decreasing|plunged|tumbled|down|lower|shrank)"
)
# What may stand between a direction and its figure: nothing that turns it round, or starts
# another thought.
_BETWEEN = (
    r"(?:(?!\b(?:rose|rise|rises|up|grew|gain|gained|fell|fall|falls|down|drop|dropped|decline|while"
    r"|but|and|after|despite|whose|from|than|to|below|above|short|behind|when|as|even)\b|\d)[^.;{}])"
    r"{0,32}?"
)
_RISE_BEFORE_A_FALL = re.compile(
    rf"\b(?:{_RISES}|(?:gain|rise|increase|jump|profit)\s+of|earned|earning|brought\s+in)\s*{_BETWEEN}(?<!\w)[-−]\$?\d",
    re.I,
)
_FALL_BEFORE_A_RISE = re.compile(r"(?<!\w)[-−]\$?[\d.,]+%?\s+(?:higher|more|above|up)\b", re.I)
_FALL_BEFORE_A_TAG = re.compile(
    rf"\b(?:{_FALLS}|(?:decline|fall|drop|loss|decrease|slide)\s+of)\s*{_BETWEEN}"
    r"\{\{([^}]+)\}\}",
    re.I,
)
_TAG_BEFORE_A_FALL = re.compile(r"\{\{([^}]+)\}\}\s+(?:lower|less|below|down)\b", re.I)
# "Lost -$11.8 billion", "a net loss of -$2 billion", "a -4.1% drop": the words say which way, so
# the minus goes. It stays after "fell to", or once the sentence has moved to what can be either.
_MINUS = re.compile(r"(?<![\w.])[-−](?=\$?\d)")
_LOSS = re.compile(
    r"\b(?:loss|losses|lost|loses|losing|t(?:ook|akes?|aken|aking)\s+(?:away|off)|wip(?:es?|ed|ing)\s+(?:out|off)|burn(?:s|ed|t|ing)?|outflows?|shortfalls?|deficits?)\b",
    re.I,
)
# "Charges of -$823 million": a charge is a charge, whatever sign its table gives it.
_A_CHARGE = re.compile(r"\b(?:charges?|costs?|expenses?|write-?downs?|impairments?)\s+of\s+$", re.I)
_FELL = re.compile(
    rf"\b(?:{_FALLS}|dip(?:s|ped)?|drops?|declines?|decreases?|slides?|shed|cut|reduced|trimmed"
    r"|shrunk|worse)\b",
    re.I,
)
_EITHER_WAY = re.compile(
    r"\b(?:income|profits?|margins?|earnings|cash\s+flows?|change|returns?|results?|growth|sales"
    r"|revenues?|stock|shares?|price|equity|yield)\b",
    re.I,
)
_FELL_AFTER = re.compile(
    r"^-?\$?[\d.,]+(?:%|\s(?:trillion|billion|million|thousand))?\s+(?:(?:net|quarterly|annual|yearly)\s+)?"
    r"(?:lower|less|below|down|decline|drop|fall|loss|decrease|slide|dip|shortfall|deficit)\b",
    re.I,
)


# From one figure to the next in a list: nothing that starts another thought.
_NEXT_IN_LIST = re.compile(
    r"\$?[\d.,]+(?:%|\s(?:trillion|billion|million|thousand))?"
    r"(?:(?!\b(?:to|from|than|was|were|is|are|at|against|versus|vs|while|but|whereas|return\w*|rose|up|grew"
    r"|gain\w*|margins?|income|profits?|growth|compared|if|though|although|despite|with)\b)[^.;:]"
    r"|(?<=\d)\.(?=\d)){0,90}",
    re.I,
)


_SIZES = {"trillion": 1e12, "billion": 1e9, "million": 1e6, "thousand": 1e3}
_A_SIZE = r"(-?)(\$?)([\d,]+(?:\.\d+)?)(%|\s(?:trillion|billion|million|thousand))?"
_FROM_TO = re.compile(
    rf"\b(?:(?P<up>{_RISES})|(?P<down>{_FALLS}))\s+from\s+{_A_SIZE}[^;:]{{0,40}}?\s+to\s+{_A_SIZE}(?![\w.,]\d)",
    re.I,
)


def _wrong_way(filled: str) -> bool:
    """ "Rose from $310.88 to $306.46". A loss can be said either way, so it is left alone."""
    for match in _FROM_TO.finditer(filled):
        if _LOSS.search(filled[: match.start()]):
            continue
        first, last = (
            float(f"{sign}{number.replace(',', '')}") * _SIZES.get(unit.strip(), 1)
            for sign, _, number, unit in (
                tuple(x or "" for x in match.groups()[at : at + 4]) for at in (2, 6)
            )
        )
        same = (match.group(4), match.group(6) == "%") == (match.group(8), match.group(10) == "%")
        if same and (last < first if match.group("up") else last > first):
            return True
    return False


def _lost(before: str) -> bool:
    """Whether the words before a figure say it is a loss, whatever its size."""
    clause = re.split(r"[;:]|\.\s|\b(?:while|but|whereas|although)\b", before)[-1]
    said = list(_LOSS.finditer(clause))
    if not said:
        return False
    since = clause[said[-1].end() :]
    return not _EITHER_WAY.search(since) and not re.search(rf"\bprofit|{_RISES}\s+by\b", since)


def _signs(text: str) -> str:
    """The line without a minus its own words already say."""

    done = [-1]  # where the last figure whose minus went begins

    def bare(match: re.Match[str]) -> str:
        said = drop(match)
        if said:
            done[0] = match.end()
        return "" if said else match.group(0)

    def drop(match: re.Match[str]) -> bool:
        before, after = text[: match.start()], text[match.end() :]
        # "Fell 4.9% in 2021, -59.7% in 2022 and -78.9% in 2023": one verb for them all.
        if done[0] >= 0 and _NEXT_IN_LIST.fullmatch(before[done[0] :]):
            return True
        if _lost(before) or _FELL_AFTER.match(after) or _A_CHARGE.search(before):
            return True
        fell = list(_FELL.finditer(before))
        between = before[fell[-1].end() :] if fell else ""
        # "Cut its share count by -1.9%": "by" ties the two however much stands between.
        if fell and (
            re.fullmatch(rf"\s*(?:of\s+)?{_BETWEEN}", between, re.I)
            or re.fullmatch(r"[^.;:]{0,60}\bby\s+", between)
        ):
            return True
        return False

    return _MINUS.sub(bare, text)


_CHANGE = re.compile(r"\b(?:change|since the report|against a year before)\b", re.I)
_MARKUP = re.compile(r"[*_#`|]{2,}|^\s*[-#*•]\s|https?://|<[a-z/]", re.I)
# Around a tag code writes the whole figure: a sign before it or a unit after it changes it.
_BEFORE_TAG = re.compile(r"(?:\b(?:minus|negative|plus)\s+|[-−–+$€£~.,\d]|\w)\{\{", re.I)
_AFTER_TAG = re.compile(
    r"\}\}(?:[\d%$\w{]|[.,]\d|\s*(?:%|percent|per\s+cent|basis\s+points?|percentage\s+points?"
    r"|hundred|thousand|million|billion|trillion|bn|mn|[KMB])(?!\w))",
    re.I,
)
# Quantities in words the shared guard lets by. One passes when its source says it that way.
_PART = r"(?:half|third|quarter|fifth|sixth|seventh|eighth|ninth|tenth|twentieth|hundredth)"
_IN_WORDS = re.compile(
    r"\b(?:one|a|an|half\s+a|a\s+couple\s+of|a\s+few)\s+(?:percent|per\s+cent|percentage\s+points?"
    r"|basis\s+points?|hundred|thousand|million|billion|trillion|dozen)\b"
    rf"|\b(?:a|an|one|by)\s+{_PART}\b(?!\s+(?:party|parties))"
    rf"|\b{_PART}s?\s+of\s+(?:its|the|their|all|sales|revenue|profit)\b"
    r"|\b(?:two|three|four|five|six|seven|eight|nine|ten|hundred|thousand|many|several)-?fold\b"
    r"|\b(?:tripl|quadrupl|quintupl|halv|doubl)(?:e|es|ed|ing)\b|\b(?:one|nine|ten)\s+in\s+\w+\b"
    r"|\b(?:percent|per\s+cent)\b|\b[a-z]{3,}fold\b|\b(?:decades?|centur(?:y|ies)|yesterday|tomorrow)\b"
    r"|\b(?:last|next|this)\s+(?:week|month|quarter)\b"
    r"|\b(?:several|many|a\s+few|a\s+number\s+of)\s+(?:straight\s+)?(?:years|months|quarters|weeks|days)\b"
    r"|\b(?:low|mid|high)[\s-](?:single|double|teens|twenties|thirties|forties|fifties)\b|\bteens\b|\bcouple\s+of\b"
    r"|\b(?:twent|thirt|fort|fift|sixt|sevent|eight|ninet)ies\b"
    r"|\b(?:tens|scores|hundreds|thousands|millions|billions)\s+of\b",
    re.I,
)
# An explanation is true at any time, so it says nothing of now or lately.
_NOW = re.compile(
    r"\b(?:now|today(?!['’]s)|currently|right\s+now|at\s+the\s+moment|lately|recently|this\s+year|last\s+year"
    r"|next\s+year|(?:have|has)\b.{0,40}\bfor\s+years|in\s+recent\s+\w+|these\s+days|since\s+the\s+\w+"
    r"|(?:during|after)\s+the\s+(?:financial\s+)?(?:summer|winter|spring|autumn|fall|pandemic|crisis))\b",
    re.I,
)
_COUNTS = "one two three four five six seven eight nine ten eleven twelve".split()
_SPAN = re.compile(
    rf"(?<![\w.,$-])(?:({'|'.join(_COUNTS)}|1[0-2]|[1-9])[\s-](day|week|month|quarter|year)s?)\b",
    re.I,
)
_YEAR = re.compile(r"(?<![\w.,$])((?:19|20)\d\d)(?![\w%]|[.,]\d)")
_YEAR_BEFORE = re.compile(
    r"\b(?:in|by|through|until|till|since|from|to|for|before|after|during|between|and|or|than|with"
    r"|fiscal|calendar|year|early|mid|late|spring|summer|autumn|fall|winter|of|the|(?:first|second|third|fourth)\s+quarter"
    r"|(?:19|20)\d\d\s+(?:and|to|or)|January|February|March|April|May|June|July|August|September"
    r"|October|November|December)[\s-]+$",
    re.I,
)
# After "to 2030" or "for 2041", a plural is what is being counted: "2030 stores".
_COUNTING = re.compile(r"\b(?:to|for|by|from|of|than|and|or|with)\s+$", re.I)
_PLURAL = re.compile(
    r"^\s+(?!(?:as|its|this|was|has|is|versus|plus|thus|less|sales|results)\b)[a-z]+s\b"
)
# "Apple's 2025 sales": a year as a word before what it is the year of.
_YEAR_OF = re.compile(
    r"^\s+(?:sales|revenues?|results?|profits?|net|operating|fiscal|annual|report|filing|10-K|margins?"
    r"|earnings|income|costs?|cash|capital|spending|figures?|guidance|forecast|plan|gains?|gross"
    r"|growth|losses|loss|rise|increase|decline|drop|jump|demand|performance)\b"
)
_QUARTER = re.compile(
    r"\bQ([1-4])\b|\b([1-4])Q\d*\b|\b(first|second|third|fourth)[\s-]quarter\b", re.I
)
_MONTHS = (
    "January February March April May June July August September October November December".split()
)
# "Quarter" as a stretch of time, which the shared guard would read as a fourth part.
_A_PERIOD = re.compile(
    r"\b(?:(?:the|its|their|this|that|a|an|any)\s+)?(?:(?:latest|(?:most\s+)?recent|same|each|every|holiday"
    r"|year-ago|year-earlier|best|worst|strongest|weakest|biggest|highest|lowest|prior|previous"
    r"|current|full|record|reported|single|whole|per|another|earlier|later|fiscal|following"
    rf"|{'|'.join(_MONTHS)})\s+)+quarters?\b"
    r"|\ba\s+quarter\s+(?:before|earlier|ago|later)\b"
    r"|\ba\s+quarter\s+(?=(?:is|means|covers|lasts)\b)",
    re.I,
)
_ORDINALS = ("first", "second", "third", "fourth")
_HALF = re.compile(r"\b(first|second)\s+half\b", re.I)
_MONTH = re.compile(rf"\b({'|'.join(_MONTHS)})\b")
# Capital letters that name no company, in any sentence.
_PLAIN_NAMES = frozenset(
    "Item Section Part Wall Street Treasury Federal Reserve American America Americans United States Kingdom Union Securities"
    " Exchange Commission Congress Form Tearsheet I AI CEO CFO COO EPS EBIT EBITDA ROE ROIC ROA"
    " P E PE PEG DCF FCF GAAP GDP IPO ETF ESG SEC FDA FTC IRS US USA UK EU U.S U.K S&P SP R&D M&A"
    " IT K Q Hold Buy Sell China Chinese"
    " Europe European Asia Asian".split()
)
_VERB = re.compile(r"^(?:'s|’s|,|\s+(?:is|was|has|had|and|may|could|will|[a-z]+(?:s|ed))\b)")
# Companies outside the list whose name is an ordinary word. Only where one is doing something:
# "Epic sued", never "Gap in the market".
_NAMES_TOO = frozenset(
    "arm bolt discord epic gap grab lucid lyft mars orange puma sea shell signal slack square"
    " stripe subway zoom".split()
)


@lru_cache(maxsize=1)
def ordinary_words() -> frozenset[str]:
    """Words company filings write in small letters, so a capital on one at a sentence's start
    says nothing. A name ("Huawei") never is."""
    return frozenset((files("tearsheet.chat") / "words.txt").read_text("utf-8").split())


_THE_COMPANY = re.compile(
    r"(?:^|[.;:]\s+)(?:so\s+|but\s+|and\s+)?(?:the|this|its|their)\s+"
    r"(?:company|firm|business|stock|shares|group|maker)\b(?!\s+(?:price|market|value))"
    r"|\bmeans\s+the\s+(?:shares|stock)\b|^here\b|\bhere,"
    r"|\bthis\s+(?:company|firm|stock)\b|\bthe\s+\w+\s+maker\b|^its\b",
    re.I,
)
# Advice the shared wording guard doesn't know, because a report never came near it.
_GOOD = (
    r"(?:good|great|solid|strong|smart|safe|attractive|compelling|excellent|bad|poor|risky|wise"
    r"|sensible|better|best|worthwhile|fine|decent|cheap)"
)
_ADVICE = tuple(
    re.compile(p, re.I)
    for p in (
        rf"\b(?:an?|the|your)\s+(?:\w+\s+)?{_GOOD}\s+(?:\w+[\s-]+){{0,2}}(?:buy|investment|bet|stock"
        r"|pick|purchase|entry|holding|bargain|choice|opportunity|time|moment)\b",
        r"\b(?:investors?|you|buyers|shareholders|holders|readers|people|anyone|one)\s+"
        r"(?:(?:should|must|ought|need\s+to)\b|(?:would|could|might|may|can|will)\s+(?:\w+\s+)?"
        r"(?:do\s+well|buy|sell|own|purchase|hold|want|consider|avoid|wait|act|be\s+(?:wise|smart|better"
        r"|tempted|well)|profit|feel))\b",
        r"\b(?:now|today|this)\s+(?:is|looks\s+like|may\s+be)\s+(?:the|a|your)\b.{0,30}\b(?:time"
        r"|moment|chance|opportunity)\b",
        r"\b(?:load|stock)\s+up\s+on\b|\bget\s+(?:in|out)\s+(?:now|early|before|while)\b",
        r"\bat\s+(?:this|today['’]s|the\s+current|current)\s+(?:price|prices|level|levels|valuation)\b",
        r"\b(?:set|bound|sure|certain|guaranteed|poised)\s+to\s+(?:rise|fall|climb|soar|drop|grow"
        r"|outperform|double)\b",
        r"\bshares?\s+(?:will|is\s+going\s+to|are\s+going\s+to)\b",
        r"\b(?:don['’]?t|do\s+not|consider|please|just|never|always)\s+"
        r"(?:buy|buying|sell|selling|holding|avoid|avoiding|own|owning)\b",
        r"^(?:buy|sell|avoid|own|snap\s+up|pick)\s",
        r"\b(?:steer|stay|keep)\s+(?:clear|away)\b|\bbest\s+avoided\b|\bno-brainer\b|\ba\s+steal\b",
        r"\bbuying\s+(?:opportunity|chance)\b|\bmust-(?:own|buy|have)\b",
        r"\b(?:buying|selling|owning)\s+(?:\w+\s+){0,3}(?:now|makes\s+sense)\b",
        r"\b(?:deserves?|merits?|earns?)\s+(?:a\s+(?:place|buy|spot)|to\s+be\s+(?:owned|bought))\b",
        r"\broom\s+to\s+(?:run|rise|grow)\b|\bfurther\s+to\s+(?:fall|rise|run)\b",
        r"\b(?:better|reason|wise|wait|waits|best)\s+to\s+(?:buy|sell|wait)\b|\bbefore\s+buying\b",
        r"\b(?:stock|shares?|price)\s+(?:should|(?:will|is|are)\s+likely|likely)\b",
        r"\bexpect\s+(?!.{0,40}\bto\s+(?:be|cost|pay|spend)\b).{0,40}\b(?:stock|shares)\s+to\b",
        r"\b(?:outweighs?|outweighed)\s+(?:the|its|any)\s+(?:risks?|rewards?|upside|downside)\b",
        r"\b(?:safer|safest|smarter|better)\s+choice\b|\bas\s+an\s+investment\b|\bone\s+to\s+watch\b",
        r"\b(?:to|in)\s+(?:a|any|your)\s+(?:\S+\s+)?portfolio\b|\bcaution\s+is\s+warranted\b",
        r"\b(?:patient|long-term)\s+(?:investors|holders|shareholders)\b",
        r"^(?!.*\b(?:says?|said|expects?|expected|warns?|warned|plans?|forecasts?|guid\w+|estimates?"
        r"|according)\b).*\b(?:profits?|revenues?|sales|earnings|margins?|results)\s+"
        r"(?:will|(?:is|are)\s+going\s+to)\b",
        r"\byour\s+(?:money|portfolio|savings|retirement)\b",
        r"\b(?:i|we|you)['’]?(?:d|ll|re|ve)?\s+(?:buy|sell|hold|own|avoid|recommend|suggest|advise)\b",
        r"\b(?:i|we|you)\s+(?:would|should|might|could|may|can|will)\s+(?:\w+\s+)?(?:buy|sell|hold|own"
        r"|avoid|add|trim|invest|recommend|suggest|advise)\b",
        r"\bworth\s+(?:a\s+(?:look|punt|bet|buy)|the\s+(?:price|risk|money)|it|adding|considering"
        r"|your)\b",
    )
)
_TO_TRADE = re.compile(
    r"\b(?:to|not|never|for|against|should)\s+(?:\w+\s+)?(?:buy|sell|hold|own|avoid|invest|buying|selling"
    r"|holding|owning|avoiding|investing)\b",
    re.I,
)
# Verdicts that are the source's to give, never the AI's.
_VERDICT = re.compile(
    r"\b(?:undervalued|overvalued|fairly\s+valued|expensive|cheap|cheaply|a\s+good\s+value|bargain|overpriced|underpriced|mispriced"
    r"|outperform|underperform|attractive|attractively|a\s+(?:buy|sell))\b",
    re.I,
)
_HAPPENED = re.compile(
    r"\b(?:rose|risen|grew|gained|climbed|jumped|surged|soared|increased|fell|fallen|dropped"
    r"|declined|lost|slid|sank|slipped|decreased|plunged|tumbled|shrank|collapsed?|crashed|missed|beat|cut|failed|bankrupt\w*"
    r"|fraud\w*|scandal|losing|cutting|failing)\b",
    re.I,
)
_STATES = re.compile(r"\b(?:is|are|was|were|has|had|will)\b", re.I)
_ASKING = re.compile(
    r"^(?:how|what|which|whether|when|who|where|any|the\s+\w+\s+(?:that|which))\b", re.I
)
_RATED = re.compile(r"\b(Buy|Hold|Sell)s?\b")
# "Nothing on your watchlist is rated Sell": said of a whole list, so the list settles it.
_NONE_RATED = re.compile(
    r"^(?:no,\s+)?(?:nothing|none|no\s+(?:stock|company|one|name))\b[^.;:]*?\b(?:rated|is|are|has|have)\s+"
    r"(?:rated\s+)?(?:an?\s+)?(Buy|Hold|Sell)(?:\s+rating)?\b(?!\s+(?:or|and)\b)",
    re.I,
)
_TO_A_YEAR = re.compile(rf"\b{_RISES}\s+(?:to|by)\s+$|\b{_FALLS}\s+(?:to|by)\s+$", re.I)
_TO_A_TAG = re.compile(rf"\b(?:{_RISES}|{_FALLS})\s+to\s+\{{\{{([^}}]+)\}}\}}", re.I)
_AS_OBJECT = re.compile(
    r"\b(?:than|of|against|with|versus|vs|beat|beats|trailed|lagged|outpaced|topped|behind|like"
    r"|unlike|over|passed|matched|overtook)\s+$",
    re.I,
)
# The period said right after a figure: "in fiscal 2025", "for the year ended 26 Sep 2026".
_YEAR_AFTER = re.compile(
    r"^\s*[,(]?\s*(?:in|for|during|at)\s+(?:the\s+)?(?:(?:fiscal|calendar|same)\s+)?"
    r"(?:(?:year|quarter|(?:three|six|nine|twelve)\s+months)\s+)?(?:(?:ended|ending|to)\s+)?"
    r"(?P<date>\d{1,2}\s+[A-Z][a-z]{2}\s+)?(?P<year>(?:19|20)\d\d)\b"
)
_ENDED = re.compile(rf"\b(?:ended|ending|closed\s+on|close\s+on)\s+({_DATE})")
_LENGTH = re.compile(
    rf"\b(?:(?:past|last|a|one|over\s+the)\s+(?P<one>week|month|quarter|year)\b"
    rf"|(?P<n>\d+|{'|'.join(_COUNTS)})\s+(?P<unit>week|month|quarter|year)s\b)",
    re.I,
)
# Which kind of period a figure is said to be of. A quarter takes the year it is in with it.
_KIND = re.compile(
    rf"(?P<q>\b(?:(?P<month>{'|'.join(_MONTHS)})\s+)?quarters?\b|\bQ[1-4]\b|\bthree\s+months\b)"
    rf"(?:\s*(?:,|of|in|ended|ending|to|its|the|fiscal|year|{_DATE}|(?:19|20)\d\d\b))*"
    r"|(?P<n>\b(?:six|nine|6|9)[\s-]months?\b)"
    r"|(?P<y>\bthis\s+year\b|\byear[\s-]to[\s-]date\b|\b(?:yearly|annual)\s+(?=\w)|\b(?:full|whole|fiscal|latest|last)\s+(?:fiscal\s+)?year\b|\byear\s+(?:ended|ending)\b"
    r"|\b(?:in|for|during)\s+(?:(?:fiscal|calendar)\s+)?(?:year\s+)?(?:19|20)\d\d\b"
    r"|\bfiscal\s+(?:19|20)\d\d\b)",
    re.I,
)
_KIND_AFTER = re.compile(
    r"^\s*[,(]?\s*(?:(?:in|for|during|at|over)\s+)?(?:(?:the|its|a)\s+)?$", re.I
)
_LENGTH_AFTER = re.compile(
    r"^\s*[,(]?\s*(?:over|in|during|for|across|from|on)\s+(?:the\s+)?$", re.I
)
_WEEKS = {"week": 1, "month": 4, "quarter": 12, "year": 48}


_FROM_THE_CLOSE = re.compile(
    r"\b(?:since|from)\s+(?:the\s+)?"
    r"(?:(?:last|final)\s+(?:close|session|trading\s+day)|end|close)\s+of\s+((?:19|20)\d\d)\b",
    re.I,
)


def _in_year(year: int, label: str, text: str) -> bool:
    """Whether a figure under this label may be said to be of this year. A year that ends in
    January is often called by the one before, and a quarter by the fiscal year it is in."""
    near = {int(y) for y in re.findall(r"\b(?:19|20)\d\d\b", label)}
    if "This year so far" in label:  # "from the last close of 2025"
        # "Since the last close of 2025" says where it is measured from, not the year it is of.
        return year - 1 in near or (
            year in near and any(int(y) == year for y in _FROM_THE_CLOSE.findall(text))
        )
    if re.search(r"\b(?:Jan|Feb)\b", label):
        near |= {y - 1 for y in near}
    if "uarter" in label and "fiscal" in text:
        near |= {y + 1 for y in near}
    return not near or year in near


def _lengths(text: str) -> list[int]:
    """The lengths of time a text gives, in one measure: "the past three months", "a year"."""
    out = []
    for match in _LENGTH.finditer(text):
        if match.group("one"):
            out.append(_WEEKS[match.group("one").lower()])
        else:
            n = match.group("n").lower()
            count = int(n) if n.isdigit() else _COUNTS.index(n) + 1
            out.append(count * _WEEKS[match.group("unit").lower()])
    return out


_THIS_YEAR = re.compile(r"\b(?:so\s+far\s+)?this\s+year\b|\byear[\s-]to[\s-]date\b", re.I)
_SINCE = re.compile(r"\bsince\s+(?:the|its|that|this|our|your)\s+(?:\w+\s+)?report\b", re.I)
_ON = re.compile(rf"^\s*(?:,\s*)?on\s+({_DATE})")
_OF_REPORT = re.compile(rf"\breport\s+(?:of|from|dated)\s+({_DATE})", re.I)


def _other_day(text: str, start: int, end: int, until: int, labels: list[str]) -> str | None:
    """A change given for another stretch ("since the report" for a year's), or a figure given
    another day or another report than its own line names."""
    changes = [x for x in labels if re.match(r"\s*(?:Over the past|This year so far)\b", x)]
    if len(changes) == len(labels):
        after, before = text[end:until], re.split(r"[.;]\s|,\s+(?:and|but)\b", text[:start])[-1]
        near = (
            after
            if re.match(
                r"\s*(?:,?\s*measured\s+)?(?:so\s+far\s+)?(?:this|since|from|year|over|in)\b", after
            )
            else before
        )
        if (_THIS_YEAR.search(near) or _FROM_THE_CLOSE.search(near)) and not any(
            "This year so far" in x for x in labels
        ):
            return "a change that isn't this year's"
        if all("This year so far" in x for x in labels) and re.search(
            r"\b(?:past|last)\s+(?:year|month|quarter|\w+\s+months)\b", near, re.I
        ):
            return "a change over another length of time"
        if _SINCE.search(near):
            return "a change that isn't since the report"
    dated = all(re.search(_DATE, x) for x in labels)
    if dated and (on := _ON.match(text[end:until])) and not any(on.group(1) in x for x in labels):
        return f"a figure that isn't from {on.group(1)}"
    of = [m.group(1) for m in _OF_REPORT.finditer(text[:start])]
    if nearer := re.match(
        rf"\s*(?:in|on|from)\s+(?:the|its|that)\s+{_OF_REPORT.pattern}", text[end:until]
    ):
        of = [nearer.group(1)]
    if dated and of:
        day = of[-1]
        if any("eport" in x for x in labels) and not any(day in x for x in labels):
            return f"a figure that isn't from the report of {day}"
    return None


# What a date's tag may come right after: "on", "filed", "ended", a bracket.
_BEFORE_DATE = re.compile(
    r"(?:^|\b(?:on|of|at|by|to|in|since|until|till|from|before|after|through|between|and|or|for|dated|filed"
    r"|ended|ending|ends|closed|made|the|its|a|as|than|with|is|was)\s+|[(,–—-]\s*)$",
    re.I,
)
_A_YEAR = re.compile(
    r"(?:(?:fiscal|calendar|early|mid|late|spring|summer|autumn|fall|winter)[\s-]+)?(?:year\s+)?((?:19|20)\d\d)(?:\s*(?:to|and|-|–)\s*((?:19|20)\d\d))?",
    re.I,
)
_MILLIONS = re.compile(r"(?<![\d.,])(\d{1,3}(?:,\d{3})+)(?:\.\d+)?\smillion\b")


def _in_words(text: str) -> str:
    """ "0.5×" as "0.5 times" in a sentence."""
    return re.sub(r"(?<=\d)\s?×(?:\s+times\b)?", " times", text)


def _in_billions(text: str) -> str:
    """ "$443,506 million" as "$443.5 billion", the way the rest of an answer says it. Words in
    quotes stay as they were filed."""

    def write(match: re.Match[str]) -> str:
        value = int(match.group(1).replace(",", "")) / 1000
        return f"{value / 1000:,.1f} trillion" if value >= 1000 else f"{value:,.1f} billion"

    out, at = [], 0
    for quoted in _QUOTED.finditer(text):
        out += [_MILLIONS.sub(write, text[at : quoted.start()]), quoted.group(0)]
        at = quoted.end()
    return "".join([*out, _MILLIONS.sub(write, text[at:])])


# A figure as a sentence says it: money, a percentage, a multiple or a decimal, never a bare count.
_SAID = re.compile(
    r"[$€£]\d[\d,]*(?:\.\d+)?(?:\s(?:trillion|billion|million|thousand))?"
    r"|\d[\d,]*(?:\.\d+)?(?:%|×|\s(?:trillion|billion|million|thousand)\b|\stimes\b)"
    r"|\d[\d,]*\.\d+"
)
_COMMON = frozenset(
    "about above after also among been before being below between both business company could during"
    " each even expects from have into just less more most much only other over quarter report said"
    " says some such than that their them then there these they this those through under very were"
    " what when where which while will with within would year years".split()
)
_SAME = 0.8  # of a sentence's words, in one sentence before it
_NOT_THERE = re.compile(
    r"\b(?:don['’]t|doesn['’]t|do\s+not|does\s+not|didn['’]t|did\s+not|isn['’]t|aren['’]t|not|no|none|nothing|never)\b"
    r".{0,40}\b(?:say|says|give|gives|state|show|shows|report|break|name|mention|disclose|hold|include|covers?"
    r"|source|sources|figure|figures|filings?|found|there|here|available)\b",
    re.I,
)


_LACKS = re.compile(
    r"\b(?:sources?|filings?|reports?|data|passages?)\b(?:\s+\w+){0,4}?\s+(?:don['’]t|doesn['’]t|do\s+not|does\s+not"
    r"|didn['’]t|did\s+not|give\s+no|gives\s+no|say\s+nothing|says\s+nothing|have\s+no|has\s+no|show\s+no)\b",
    re.I,
)


# "Rose because of X" and "X led to a rise": the reason comes after the first and before the second.
_BECAUSE = re.compile(
    r"\b(?:because(?:\s+of)?|due\s+to|owing\s+to|thanks\s+to|as\s+a\s+result\s+of|on\s+the\s+back\s+of"
    r"|(?:driven|caused|fuell?ed|led|helped|lifted|boosted|pushed\s+up|hurt|held\s+back|powered)\s+"
    r"(?:mainly\s+|mostly\s+|largely\s+|partly\s+|in\s+part\s+)?by|stem(?:s|med)\s+from|came\s+(?:mainly\s+|mostly\s+)?from)\b",
    re.I,
)
_LED_TO = re.compile(
    r"\b(?:led\s+to|resulted\s+in|caused|which\s+is\s+why|explains?\s+why)\b(?!\s+by\b)", re.I
)
_NEXT_THOUGHT = re.compile(
    r"[,;:()]|\s[–—-]\s|\b(?:but|though|although|while|which|even|as\s+well|despite|however)\b",
    re.I,
)


# Words for which part of its accounts a figure sits in, which every company has.
_WHERE = {"outs", "insi", "item", "ever", "oper", "runn", "part", "side", "main", "ordi"}


def _roots(text: str) -> set[str]:
    """Its words cut to how they start, so "limited" meets "limits" and "schools" meets "school"."""
    words = re.findall(r"[a-z]{4,}", PLACEHOLDER.sub(" ", text).casefold())
    return {w[:4] for w in words if w not in _COMMON}


def figures_in(text: str) -> set[str]:
    return set(_SAID.findall(re.sub(_DATE, " ", text)))


def _stems(text: str) -> set[str]:
    words = re.findall(r"[a-z]{4,}", PLACEHOLDER.sub(" ", text).casefold())
    return {w[:5] for w in words if w not in _COMMON}


def _opening(sentence: str) -> set[tuple[str, ...]]:
    """A sentence's first six words, when they already say something."""
    words = re.findall(r"[a-z&'’]+", PLACEHOLDER.sub(" ", sentence).casefold())[:6]
    return {tuple(words)} if len(words) == 6 and len(_stems(" ".join(words))) >= 3 else set()


class Once:
    """Lets an answer through once. Now and then the writer breaks off and starts its whole answer
    again in the same reply: the second telling has the same headings and points in other words, so
    no check of the words alone finds it. What only the second telling gets to is kept."""

    def __init__(self) -> None:
        self._led = False  # the answer's first line has come
        self._over = False  # the writer has started again
        self._under: dict[str, set[str]] = {}  # each heading, with the labels told under it
        self._last = ""  # the heading the first telling broke off under
        self._at = ""
        self._new = False  # under a heading only the second telling has
        self._explained: set[str] = set()

    def said(self, raw: Any) -> bool:
        """Whether this has been told already. Every object goes through here, in order."""
        if not isinstance(raw, dict):
            return False
        kind = raw.get("t")
        words = _plain_words(raw.get("text"))
        if kind == "lead":
            again, self._led = self._led, True
            if again:
                self._start_over()
            return again
        if kind == "head":
            if not self._over and words in self._under and words == next(iter(self._under)):
                if self._at != words:
                    self._start_over()
            self._at, self._new = words, words not in self._under
            self._under.setdefault(words, set())
            return self._over and not self._new
        if kind == "general":
            if words in self._explained:
                return True
            self._explained.add(words)
        label = _plain_words(raw.get("label"))
        told = self._under.setdefault(self._at, set())
        if self._over and not self._new:
            if self._at != self._last or not label or label in told:
                return True
        if label:
            told.add(label)
        return False

    def _start_over(self) -> None:
        if not self._over:
            self._over, self._last = True, self._at
        self._at, self._new = "", False


def _plain_words(text: Any) -> str:
    return " ".join(re.findall(r"[^\W_]+", text.casefold())) if isinstance(text, str) else ""


class Told:
    """What an answer has said already, so no line says it again."""

    def __init__(self, question: str = ""):
        self.question = question
        self._figures: set[str] = set()
        self._sentences: list[set[str]] = []
        self._openings: set[tuple[str, ...]] = set()
        self._not_there: set[str] = set()  # words of a sentence that said a thing isn't there

    def add(self, line: Line) -> None:
        if line.kind not in ("fact", "note"):
            return
        self._figures |= figures_in(line.text)
        for sentence in _SENTENCE.split(line.text.replace("**", "")):
            self._openings |= _opening(sentence)
            if len(words := _stems(sentence)) >= 4:
                self._sentences.append(words)
            if _NOT_THERE.search(sentence):
                self._not_there |= _stems(sentence)

    def again(self, line: Line, *, last: bool = False) -> list[str]:
        """What a new line repeats. On its `last` try a line stays when it says anything new."""
        if line.kind == "missing":
            return self._missing_again(line)
        if line.kind != "fact":
            return []
        figures = figures_in(line.text)
        twice = figures & self._figures
        parts = [(w, s) for s in _SENTENCE.split(line.text) if (w := _stems(s))]
        same = [
            w
            for w, s in parts
            if len(w) >= 4
            # The same words round a new figure say something new.
            and not figures_in(s) - self._figures
            and any(len(w & e) >= _SAME * len(w) for e in self._sentences)
        ]
        if last and (figures - twice or (len(same) < len(parts) and not twice)):
            return []
        if twice:
            return [
                f"said already in the answer: {', '.join(sorted(twice))}. Say something new, without"
                " that figure"
            ]
        if not last and any(
            _opening(s) & self._openings for s in _SENTENCE.split(line.text) if not figures_in(s)
        ):
            return ["a line before it opens in the same words. Say only what is new, or drop it"]
        if same:
            return ["said already in the answer in other words. Say something new, or drop it"]
        return []

    def _missing_again(self, line: Line) -> list[str]:
        about = _stems(line.text.partition(": ")[2])
        asked = _stems(self.question)
        if self._not_there and len(about & (asked | self._not_there)) * 2 >= len(about):
            return ["said already to be missing"]
        why = re.match(
            r"(?:the\s+)?(?:reasons?|causes?|why|what\s+(?:drove|caused))\b",
            line.text.partition(": ")[2],
            re.I,
        )
        if self._sentences and asked and not why and not about & asked:
            return ["missing, but nobody asked for it"]
        return []


@dataclass
class Checked:
    line: Line | None
    reasons: list[str] = field(default_factory=list)


class LineChecks:
    def __init__(
        self,
        pack: Pack,
        names: Names,
        lists: dict[str, Any],
        run_year: int,
        question: str = "",
    ):
        self.pack, self.names, self.question = pack, names, question
        self.guard = NumericGuard(lists, company_names=pack.names.values(), run_year=run_year)
        self.shown_blocks: set[str] = set()
        self._last: set[int] = set()  # the companies the last fact shown was about
        self._owned: dict[str, set[int]] = {}
        self._names_in: dict[str, list[int]] = {}
        self._own_names = sorted(self.guard.names, key=len, reverse=True)

    def check(self, raw: Any) -> Checked:
        """One object the writer sent. Anything not in one of the prompt's shapes is refused."""
        if not isinstance(raw, dict):
            return Checked(None, ["not a line"])
        for part in ("text", "label", "about"):
            if isinstance(raw.get(part), str) and (what := private.found(raw[part], tags=False)):
                return Checked(None, [f"{what}, which is never said"])
        kind = raw.get("t")
        if kind in ("lead", "text", "fact"):
            style = "lead" if kind == "lead" else None
            return self._fact(raw.get("text"), raw.get("sources"), style)
        if kind == "point":
            return self._fact(raw.get("text"), raw.get("sources"), "point", raw.get("label"))
        if kind == "head":
            return self._head(raw.get("text"))
        if kind == "general":
            return self._general(raw.get("text"))
        if kind == "show":
            return self._show(raw.get("id"))
        if kind == "missing":
            return self._missing(raw.get("about"))
        return Checked(None, ["not a line"])

    @staticmethod
    def _words(text: Any) -> tuple[str, list[str]]:
        if not isinstance(text, str) or not text.strip():
            return "", ["no words"]
        # Half of an emoji can be shown but never saved.
        text = " ".join(text.encode("utf-8", "ignore").decode().split())
        if not re.search(r"[A-Za-z]{2}", text):
            return "", ["no words"]
        if len(text) > LONGEST:
            return "", ["too long"]
        reasons = []
        if _MARKUP.search(text):
            reasons.append("markup or a web address")
        return text, reasons

    # --- numbers the AI may write in words ------------------------------------------------------

    def _bare(self, text: str, cited: list[Item]) -> tuple[str, list[str]]:
        """The text as the shared guard should read it, and what is wrong already. Years,
        quarters, lengths of time and quantities in words pass only when a cited source says
        the same: they name a period there, and nothing here could check any other."""
        there = " \n ".join(f"{i.title}\n{i.text}" for i in cited)
        low, reasons = there.casefold(), []
        if any(c.isnumeric() and not ("0" <= c <= "9") for c in text):
            reasons.append("a number outside a placeholder")
        plain = PLACEHOLDER.sub("▯", text)
        for name in self._own_names:
            plain = re.sub(rf"(?<!\w){re.escape(name)}(?!\w)", "▯", plain)
        for match in _IN_WORDS.finditer(plain):
            if " ".join(match.group(0).casefold().split()) not in low:
                reasons.append(f"a quantity in words: {match.group(0)!r}")
        for match in _QUARTER.finditer(plain):
            nth = int(match.group(1) or match.group(2) or 0) or (
                _ORDINALS.index(match.group(3).lower()) + 1
            )
            said = rf"\bq{nth}\b|\b{nth}q\d*\b|\b{_ORDINALS[nth - 1]}(?:\s+fiscal)?[\s-]quarter"
            if not re.search(said, low):
                reasons.append(f"a quarter its source doesn't name: {match.group(0)!r}")
        for match in _HALF.finditer(plain):
            if match.group(0).casefold() not in low:
                reasons.append(f"a period its source doesn't name: {match.group(0)!r}")
        for match in _MONTH.finditer(plain):
            month = match.group(1)
            if month in ("May", "March") and not re.search(
                r"\b(?:in|since|by|until|of|from|to|and|late|early|mid)[\s-]$",
                plain[: match.start()],
            ):
                continue
            if not re.search(rf"\b{month[:3]}(?:\.|t\b|{month[3:]})?(?!\w)", there):
                reasons.append(f"a month its source doesn't name: {month}")

        named_there = " ".join(i.text for i in cited)

        def year(match: re.Match[str]) -> str:
            before, after = plain[: match.start()], plain[match.end() :]
            named = re.search(rf"(?<![\w.,$]){match.group(1)}(?![\w%]|[.,]\d)", there)
            counted = _COUNTING.search(before) and _PLURAL.match(after)
            if _TO_A_YEAR.search(before):
                counted = True
            # "Its 2025 Restructuring Plan", when the source has that very name.
            title = re.match(r"\s+[A-Z][\w-]+(?:\s+[A-Z][\w-]+)*", after)
            if title and f"{match.group(1)}{title.group(0)}" in named_there:
                return "then"
            if (
                named
                and not counted
                and (_YEAR_BEFORE.search(before) or not before.strip() or _YEAR_OF.match(after))
            ):
                return "then"
            reasons.append(f"a year its source doesn't give: {match.group(1)}")
            return "then"

        def span(match: re.Match[str]) -> str:
            word, unit = match.group(1).lower(), match.group(2).lower()
            number = int(word) if word.isdigit() else _COUNTS.index(word) + 1
            word = _COUNTS[number - 1]
            said = rf"(?<![\w.,$-])(?:{word}|{number})[\s-]{unit}s?\b"
            asked = self.question.casefold()
            said = re.search(said, low) or re.search(said, asked)
            return f"the {unit}s" if said else match.group(0)

        plain = _SPAN.sub(span, _YEAR.sub(year, plain))
        plain = _A_PERIOD.sub("the quarter", plain)
        # "The two companies", when the sources read are about just that many.
        about = {cik for i in self.pack.items for cik in self._about(i)}
        if 2 <= len(about) <= len(_COUNTS):
            plain = re.sub(
                rf"\b(the|these|those)\s+{_COUNTS[len(about) - 1]}\b(?=\s+(?:companies|stocks|names)\b|\s*[,.;:]|\s+(?:is|are|was|were|has|have|had|both|rose|fell)\b)",
                r"\1 companies",
                plain,
                flags=re.I,
            )
        if 3 <= len(about) <= len(_COUNTS):  # "ahead of the other two", when there are three
            plain = re.sub(rf"\bother\s+{_COUNTS[len(about) - 2]}\b", "others", plain, flags=re.I)
        plain, more = self._numbered_names(plain, cited)
        return plain, reasons + more

    @staticmethod
    def _numbered_names(text: str, cited: list[Item]) -> tuple[str, list[str]]:
        """ "Intel 18A", "Section 301", "iPhone 17": a name with a number in it, when a source's
        prose has the very same one. Never a table's cells, and never a decimal."""
        prose = [i.text for i in cited if i.kind != "figures" and not table_like(i.text)]
        reasons: list[str] = []

        def named(match: re.Match[str]) -> str:
            run = re.sub(r"^(?:The|A|An|In|On|Under|Its)\s+", "", match.group(0).rstrip("."))
            same = re.compile(rf"(?<![\w.,$]){re.escape(run)}(?![\w%]|[.,]\d)")
            if any(same.search(p) for p in prose):
                return "▯"
            reasons.append("a number outside a placeholder")
            return "▯"

        name = r"(?:[A-Z][\w&'’\-]*|[a-z]+[A-Z]\w*)"
        text = re.sub(rf"\b{name}(?:\s+{name})*\s+\d{{1,4}}[A-Za-z]?\b(?![%,.]\d|%)", named, text)
        # Inside one word: "COVID-19", "H100", "A17".
        text = re.sub(r"\b[A-Za-z]+-?\d{1,4}[A-Za-z]{0,2}\b", named, text)
        return text, reasons

    def _fact(
        self, text: Any, sources: Any, style: str | None = None, label: Any = None
    ) -> Checked:
        """A sentence or a few, each checked by itself. Bold is code's to give, so any is taken
        out."""
        if isinstance(text, str):
            text = text.replace("**", "")
        text, reasons = self._words(text)
        if reasons and not text:
            return Checked(None, reasons)
        given = [s for s in sources if isinstance(s, str)] if isinstance(sources, list) else []
        made_up = [s for s in given if self.pack.item(s) is None]
        if made_up:
            reasons.append(f"a source that wasn't given: {', '.join(made_up[:3])}")
        # A figure's tag names the source it is from, so that source is cited too.
        tagged = [k.split(":", 1)[1].rsplit(".", 1)[0] for k in PLACEHOLDER.findall(text)]
        cited = [i for s in dict.fromkeys([*given, *tagged]) if (i := self.pack.item(s))]
        if not cited:
            reasons.append("no source")
        last = self._last
        name = None
        if style == "point":
            name, wrong = self._label(label, cited)
            reasons += wrong
        said = []
        for sentence in _SENTENCE.split(text):
            written, wrong = self._sentence(sentence, cited)
            said.append(written)
            reasons += wrong
        if reasons:
            self._last = last
            return Checked(None, list(dict.fromkeys(reasons)))
        return Checked(Line("fact", " ".join(said), [i.id for i in cited], style=style, label=name))

    def _label(self, text: Any, cited: list[Item]) -> tuple[str, list[str]]:
        """What a point is about: a company, or a few words its sources can back."""
        if isinstance(text, str):
            text = text.replace("**", "").strip().rstrip(".:")
            if year := _A_YEAR.fullmatch(text):  # "2024", over what happened in it
                there = " ".join(f"{i.title} {i.text}" for i in cited)
                if all(re.search(rf"\b{y}\b", there) for y in year.groups() if y):
                    return text, []
        text, reasons = self._words(text)
        if len(text) > SHORT:
            reasons.append("a label that is too long")
        if "{{" in text:
            reasons.append("a figure in a label")
        if reasons:
            return text, reasons
        plain, reasons = self._bare(text, cited)
        reasons += self.guard.check(plain, cited=[]).reasons + self._advice(text, cited)
        reasons += self._companies(text, cited) + self._strangers(text, cited)
        self._last = set(self.names.mentioned(text)) or self._last
        return text, reasons

    def _head(self, text: Any) -> Checked:
        text, reasons = self._label(text, self.pack.items)
        return Checked(None, reasons) if reasons else Checked(Line("head", text))

    def _sentence(self, text: str, cited: list[Item]) -> tuple[str, list[str]]:
        """One sentence with its figures written in, and what is wrong with it."""
        reasons: list[str] = []
        plain, wrong = self._bare(self._unquoted(text, cited), cited)
        reasons += wrong
        # Without the sources: their numbers in quotes or in names were settled just above.
        reasons += self.guard.check(plain, cited=[]).reasons
        if _BEFORE_TAG.search(text) or _AFTER_TAG.search(text):
            reasons.append("a sign or unit written round a figure")
        reasons += self._advice(text, cited)
        filled, problem = fill(text, self.pack.values)
        if problem or "{{" in filled or "}}" in filled:
            reasons.append(problem or "a placeholder that isn't one")
        else:
            reasons += self._dates(text)
            reasons += self._direction(text, filled)
            reasons += self._whose(text, cited)
            reasons += self._when(text)
            reasons += self._rating(text, cited)
        reasons += self._quotes(text, cited)
        reasons += self._cause(text, cited)
        reasons += self._companies(text, cited)
        reasons += self._strangers(text, cited)
        self._last = set(self.names.mentioned(PLACEHOLDER.sub(" ", text))) or self._last
        return ("" if reasons else _in_words(_in_billions(_signs(filled)))), reasons

    def _cause(self, text: str, cited: list[Item]) -> list[str]:
        """A reason is only ever a source's: most of its words have to be in one that is cited."""
        plain = PLACEHOLDER.sub(" ", text)
        there = _roots(" ".join(f"{i.title} {i.text}" for i in cited))
        there |= _roots(" ".join(self.names.name(c) for i in cited for c in self._about(i)))
        causes = [plain[m.end() :] for m in _BECAUSE.finditer(plain)]
        causes += [plain[: m.start()] for m in _LED_TO.finditer(plain)]
        for cause in causes:
            # Up to where the next thought starts, and past the one before when it comes first.
            parts = [p for p in _NEXT_THOUGHT.split(cause) if _roots(p)]
            if not parts:
                continue
            said = _roots(parts[-1] if plain.startswith(cause) else parts[0]) - _WHERE
            if len(said & there) * 2 < len(said):
                return ["a reason its source doesn't give"]
        return []

    def _dates(self, text: str) -> list[str]:
        """ "Rates the stock {{a date}}": a date's tag where a rating or a figure belongs."""
        for match in PLACEHOLDER.finditer(text):
            value = self.pack.values.get(match.group(1))
            if value is None or not re.fullmatch(_DATE, str(value.value)):
                continue
            before = PLACEHOLDER.sub("▯", text[: match.start()])
            measured = re.search(
                r"\b(?:margin|revenue|sales|income|profit|debt|cash|price|score|rating|growth|ratio)\w*\s+(?:is|was|of|at)\s+$",
                before,
                re.I,
            )
            if measured or not _BEFORE_DATE.search(before):
                return ["a date where a figure or a rating belongs"]
        return []

    @staticmethod
    def _advice(text: str, cited: list[Item]) -> list[str]:
        reasons = wording_guard.check(text)
        found = next((m for p in _ADVICE if (m := p.search(text))), None)
        if found:
            reasons.append(f"advice wording: {found.group(0).strip()!r}")
        if not cited:  # an explanation or a gap: neither can name a company
            return reasons
        there = " ".join(i.text for i in cited).casefold()
        none = _NONE_RATED.search(text)
        lists = [i.text for i in cited if i.title == WATCHLIST]
        if none and lists:
            if any(f", {none.group(1).casefold()}" in x.casefold() for x in lists):
                reasons.append(f"its list has a {none.group(1)}")
            else:  # true, so the rating needn't stand in the source
                text = text[: none.start()] + text[none.end() :]
        for match in _VERDICT.finditer(text):
            if not re.search(rf"\b{re.escape(match.group(0).casefold())}\b", there):
                reasons.append(f"a verdict of its own: {match.group(0)!r}")
        for match in _RATED.finditer(text):
            if not re.search(rf"\b{match.group(1)}\b", " ".join(i.text for i in cited)):
                reasons.append(f"a rating of its own: {match.group(0)!r}")
        return reasons

    def _direction(self, text: str, filled: str) -> list[str]:
        """ "Rose" before a fall, or "fell" before a change that code worked out as a rise."""
        if _wrong_way(filled) or _RISE_BEFORE_A_FALL.search(filled):
            return ["a rise that is a fall"]
        if _FALL_BEFORE_A_RISE.search(filled):
            return ["a rise that is a fall"]
        for match in PLACEHOLDER.finditer(text):
            value = self.pack.values.get(match.group(1))
            if (
                value is None
                or str(value.value).startswith("-")
                or not _lost(text[: match.start()])
            ):
                continue
            item = self.pack.item(match.group(1).split(":", 1)[1].rsplit(".", 1)[0])
            if item is None or item.kind != "figures":
                continue
            label = re.split(r"[;\n]", item.shown.split("{{" + match.group(1) + "}}")[0])[-1]
            if re.search(r"\b(?:income|profit|earnings|cash\s+flow)\b[^:;]*:[^:;]*$", label, re.I):
                return ["a loss that is a profit"]
        for match in _TO_A_TAG.finditer(text):
            if "growth" in text[max(0, match.start() - 40) : match.start()]:
                continue
            if self._is_change(match.group(1)):
                return ["a change written as the level it reached"]
        for match in (*_FALL_BEFORE_A_TAG.finditer(text), *_TAG_BEFORE_A_FALL.finditer(text)):
            value = self.pack.values.get(match.group(1))
            if value is None or str(value.value).startswith("-"):
                continue
            if self._is_change(match.group(1)):
                return ["a fall that is a rise"]
        for match in _FALL_BEFORE_A_TAG.finditer(text):
            at = match.end()
            for later in PLACEHOLDER.finditer(text, at):
                if not _NEXT_IN_LIST.fullmatch("1" + text[at : later.start()]):
                    break
                value, at = self.pack.values.get(later.group(1)), later.end()
                rose = value is not None and not str(value.value).startswith("-")
                if rose and self._is_change(later.group(1)):
                    return ["a fall that is a rise"]
        return []

    def _rating(self, text: str, cited: list[Item]) -> list[str]:
        """ "Jabil is rated Buy" when its own line says Hold. Only where one company is named."""
        named, said = self.names.mentioned(text), set(_RATED.findall(text))
        if len(named) != 1 or len(said) != 1:
            return []
        lines = [
            line
            for i in cited
            for line in i.text.split("\n")
            if self._about(i) == set(named) or named[0] in self.names.mentioned(line)
        ]
        given = {r for line in lines for r in _RATED.findall(line)}
        return [] if not given or said & given else [f"a rating it doesn't have: {said.pop()}"]

    def _is_change(self, key: str) -> bool:
        """A percentage code worked out as a change ("Change over 3 months")."""
        value = self.pack.values.get(key)
        item = self.pack.item(key.split(":", 1)[1].rsplit(".", 1)[0])
        if value is None or item is None or item.kind != "figures":
            return False
        before = item.shown.split("{{" + key + "}}")[0]
        label = re.split(r"[;\n]", before)[-1]
        return str(value.value).endswith("%") and _CHANGE.search(label) is not None

    @staticmethod
    def _in(quoted: str, cited: list[Item]) -> bool:
        """Whether a source says these words, whole: "254" isn't in "254,098"."""
        wanted = normalize(quoted).rstrip(".,;")
        return any(
            re.search(rf"(?<![\w.,$-]){re.escape(wanted)}(?![\w%]|[.,]\d)", normalize(i.text))
            for i in cited
        )

    def _unquoted(self, text: str, cited: list[Item]) -> str:
        """Without the source's own words in quotes. A quoted number alone isn't words."""

        def gone(match: re.Match[str]) -> str:
            quoted = match.group(1) or match.group(2)
            words = re.findall(r"[A-Za-z]{2,}", quoted)
            return "▯" if len(words) >= 3 and self._in(quoted, cited) else match.group(0)

        return _QUOTED.sub(gone, text)

    def _quotes(self, text: str, cited: list[Item]) -> list[str]:
        for match in _QUOTED.finditer(PLACEHOLDER.sub("", text)):
            quoted = match.group(1) or match.group(2)
            # A word or two in quotes is a name for something, not somebody's words.
            if len(quoted.split()) > 3 and not self._in(quoted, cited):
                return ["a quotation that isn't in its source"]
        return []

    # --- whose figure, whose name -------------------------------------------------------------

    def _named(self, item: Item) -> list[int]:
        """The companies a source's own words name, by any name they go by."""
        if item.id not in self._names_in:
            self._names_in[item.id] = self.names.mentioned(f"{item.title}\n{item.text}")
        return self._names_in[item.id]

    def _about(self, item: Item) -> set[int]:
        return {self.names.current(c) for c in item.ciks}

    def _companies(self, text: str, cited: list[Item]) -> list[str]:
        """Every company a sentence names is one its sources are about, or name themselves."""
        about = {c for i in cited for c in (*self._about(i), *self._named(i))}
        for cik in self.names.mentioned(PLACEHOLDER.sub(" ", text)):
            if cik not in about:
                return [f"{self.names.name(cik)} isn't in the sources it cites"]
        return []

    def _owners(self, key: str) -> set[int]:
        if key not in self._owned:
            self._owned[key] = self._find_owners(key)
        return self._owned[key]

    def _find_owners(self, key: str) -> set[int]:
        """The companies a figure can be: its source's one company, or in a list or a table the
        one named before it on its line, or in a filing also those its sentence names."""
        item = self.pack.item(key.split(":", 1)[1].rsplit(".", 1)[0])
        if item is None:
            return set()
        about = self._about(item)
        before, found, after = item.shown.partition("{{" + key + "}}")
        if not found:  # in the source's title
            return about | set(self._named(item))
        if item.kind == "figures":
            if len(about) <= 1:
                return about
            line = PLACEHOLDER.sub(" ", before.rsplit("\n", 1)[-1])
            named = self.names.places(line)
            return {named[-1][1]} if named else about
        start = re.split(r"(?<=[a-z)%}][.;])\s|\n", before)[-1]
        end = re.split(r"[.;]\s|\n", after)[0]
        return about | set(self.names.mentioned(PLACEHOLDER.sub(" ", f"{start} {end}")))

    def _same_there(self, key: str, cik: int, cited: list[Item]) -> bool:
        """Whether a cited source gives this very figure or date for that company as well:
        "alerts for Jabil and Micron on 4 Dec"."""
        value = self.pack.values.get(key)
        ids = {i.id for i in cited}
        return value is not None and any(
            other.value == value.value and cik in self._owners(k)
            for k, other in self.pack.values.items()
            if k != key and k.split(":", 1)[1].rsplit(".", 1)[0] in ids
        )

    def _whose(self, text: str, cited: list[Item]) -> list[str]:
        """Each figure stands with the company it belongs to: the one named right after it
        ("33.0% at Apple"), else the last one named before it, else the first one after. Where
        two are named before it and either could be meant ("Apple beat Nvidia, rising 40%"),
        the line is left out."""
        blank = PLACEHOLDER.sub(lambda m: " " * len(m.group(0)), text)
        named = self.names.spans(blank)
        tags = [(m.start(), m.end(), m.group(1)) for m in PLACEHOLDER.finditer(text)]
        if not named:
            for start, _, key in tags:
                if reasons := self._others_figure(blank[:start], key):
                    return reasons
            owners = [o for _, _, key in tags if (o := self._owners(key))]
            if len(owners) > 1 and not set.intersection(*owners):
                return ["figures of more than one company, and none named"]
            if self._last and any(not (o & self._last) for o in owners):
                return ["a figure of another company than the line before, and none named"]
            return []
        # "Visa has a higher margin than Mastercard: 61.2% against 58.6%": as many figures as
        # companies, all after the names, each its own company's.
        order = list(dict.fromkeys(n[2] for n in named))
        sizes = [t for t in tags if not re.fullmatch(_DATE, str(self.pack.values[t[2]].value))]
        if len(order) > 1 and len(sizes) == len(order) and named[-1][1] <= sizes[0][0]:
            if all(
                cik in self._owners(t[2]) or self._same_there(t[2], cik, cited)
                for cik, t in zip(order, sizes, strict=True)
            ) and not any(self._owners(t[2]) >= set(order) for t in sizes):
                return []
        if re.search(r"\brespectively\b", text, re.I) and len(sizes) == len(order):
            wrong = [c for c, t in zip(order, sizes, strict=True) if c not in self._owners(t[2])]
            return [f"a figure that isn't {self.names.name(wrong[0])}'s"] if wrong else []
        done = 0
        for start, end, key in tags:
            since, done = done, end
            owners = self._owners(key)
            if not owners:
                continue

            def fits(cik: int, key: str = key, owners: set[int] = owners) -> bool:
                return cik in owners or self._same_there(key, cik, cited)

            after = [n for n in named if n[0] >= end]
            close = after and re.fullmatch(
                r"\s*(?:,?\s*(?:(?:rise|gain|fall|drop|increase|decline|margin)\s+)?"
                r"(?:for|at|by|from|in\s+the\s+case\s+of)\s+|\()(?:the\s+)?",
                blank[end : after[0][0]],
            )
            before = [n for n in named if n[0] < start]
            here = [n for n in before if n[0] >= since]
            stands = (after[0] if close or not before else before[-1])[2]
            if not close and len({n[2] for n in here}) > 1 and not all(fits(n[2]) for n in here):
                first, last, _ = before[-1]
                own = re.match(r"['’]s?\b", blank[last:]) or blank[first:last].endswith(
                    ("'s", "’s")
                )
                if not own and (
                    "," in blank[last:start] or _AS_OBJECT.search(blank[: before[-1][0]])
                ):
                    return ["a figure either of two companies could be meant by"]
            if not fits(stands):
                return [f"a figure that isn't {self.names.name(stands)}'s"]
            reasons = self._others_figure(blank[max([since, *(n[1] for n in here)]) : start], key)
            if reasons:
                return reasons
        return []

    def _others_figure(self, before: str, key: str) -> list[str]:
        """ "Samsung's revenue was ..." with a figure whose own sentence isn't about Samsung."""
        whose = [
            w.removesuffix("'s").removesuffix("’s")
            for w in self._capitals(before)
            if w.endswith(("'s", "’s"))
            or re.search(rf"\b{re.escape(w)}\s+(?:had|made|earned|reported|took|sold)\b", before)
        ]
        item = self.pack.item(key.split(":", 1)[1].rsplit(".", 1)[0])
        if not whose or item is None:
            return []
        there = simple_text(f"{item.title} {self._around(item, key)}")
        name = simple_text(whose[-1])
        return [] if name in there else [f"a figure that isn't {whose[-1]}'s"]

    @staticmethod
    def _around(item: Item, key: str) -> str:
        """The sentence, or the line of a table or a list, that a figure is in."""
        before, _, after = item.shown.partition("{{" + key + "}}")
        start = re.split(r"(?<=[a-z)%}][.;])\s|\n", before)[-1]
        return f"{start} {re.split(r'[.;]\s|\n', after)[0]}"

    def _dated(self, text: str) -> tuple[str, list[tuple[int, int, str]]]:
        """The text with each tag blanked, but a period's date written out ("the year ended 26
        Sep 2026"), and where the other figures stand in it."""
        out, tags, at, size = [], [], 0, 0
        for match in PLACEHOLDER.finditer(text):
            before = text[at : match.start()]
            value = self.pack.values.get(match.group(1))
            words = str(value.value) if value is not None else ""
            is_date = re.fullmatch(_DATE, words) is not None
            period = re.search(
                r"\b(?:ended|ending|closed\s+on|close\s+on|on|report\s+(?:of|from|dated))\s+$",
                text[: match.start()],
                re.I,
            )
            filling = words if is_date and period else " "
            out += [before, filling]
            size += len(before)
            if not is_date:
                tags.append((size, size + len(filling), match.group(1)))
            size += len(filling)
            at = match.end()
        return "".join([*out, text[at:]]), tags

    def _year_said(self, item: Item, key: str) -> str:
        """The year a filing's own sentence gives a figure: right after it, else any there."""
        after = PLACEHOLDER.sub("", item.shown.partition("{{" + key + "}}")[2])
        said = _YEAR_AFTER.match(after)
        around = PLACEHOLDER.sub("", self._around(item, key))
        return said.group("year") if said else " ".join(_YEAR.findall(around))

    def _labels(self, item: Item, key: str) -> list[str]:
        """What stands before a figure on its line of a list, and before any other figure there
        that reads the same: a flat year is true of both its years."""
        value, out = self.pack.values.get(key), []
        for other in PLACEHOLDER.findall(item.shown):
            if other == key or (value and self.pack.values[other].value == value.value):
                line = item.shown.partition("{{" + other + "}}")[0].rsplit("\n", 1)[-1]
                out.append(PLACEHOLDER.sub(" ", line))
        return out

    def _when(self, text: str) -> list[str]:
        """A figure from a list ("Year ended 26 Sep 2026: ...") stands with no other year, and a
        change over one length of time isn't given for another."""
        blank, tags = self._dated(text)
        taken: list[tuple[int, int]] = []  # periods said right after a figure are that figure's
        spans: list[int] = []
        kinds: list[int] = []
        for n, (start, end, key) in enumerate(tags):
            until = tags[n + 1][0] if n + 1 < len(tags) else len(blank)
            said = _YEAR_AFTER.match(blank[end:until])
            if said is not None:
                taken.append((end, end + said.end()))
            item = self.pack.item(key.split(":", 1)[1].rsplit(".", 1)[0])
            if item is None or key.endswith(".900"):
                continue
            if item.kind == "figures":
                labels = self._labels(item, key)
            elif not table_like(item.text):
                labels = [self._year_said(item, key)]
            else:
                continue
            free = [
                m
                for m in _YEAR.finditer(blank[:start])
                if not any(a <= m.start() < b for a, b in taken)
                and not re.search(
                    r"\b(?:from|than|since|over|against|with|to|and|through|between|before|after)"
                    r"\s+(?:fiscal\s+)?$",
                    blank[: m.start()],
                )
            ]
            year = int(said.group("year")) if said else int(free[-1].group(1)) if free else None
            if year is not None and not any(_in_year(year, x, blank) for x in labels):
                return [f"a figure that isn't from {year}"]
            date = said and said.group("date") and said.group("date") + said.group("year")
            if not said:
                ended = [
                    m.group(1)
                    for m in _ENDED.finditer(blank[:start])
                    if not any(a <= m.start(1) < b for a, b in taken)
                ]
                date = ended[-1] if ended else None
            if (
                date
                and item.kind == "figures"
                and all(re.search(_DATE, x) and date not in x for x in labels)
                # "It closed on 28 Dec 2026 at ..., near its high of ...": the past year ends there.
                and not (
                    all("close in the past year" in x for x in labels)
                    and f"Last close, {date}" in item.text
                    and re.search(
                        r"\b(?:highs?|lows?|highest|lowest|between|ranged?|peak)\b",
                        blank[blank.rfind(date, 0, start) : start],
                        re.I,
                    )
                )
            ):
                return [f"a figure that isn't from the period to {date}"]
            if item.kind != "figures":
                continue
            if reason := self._wrong_kind(blank, start, end, until, labels, kinds):
                return [reason]
            if reason := _other_day(blank, start, end, until, labels):
                return [reason]
            # Only a change "over" a time has a length, not a note like "less its nine months".
            mine = [re.findall(r"\bover\s.*", x, re.I) for x in labels]
            if not all(m and _lengths(m[0]) for m in mine):
                continue
            # A length said right after a change is its own; else the last one before it that no
            # other change took; else the next one after it.
            near = [m for m in _LENGTH.finditer(blank, end, until)]
            if near and _LENGTH_AFTER.match(blank[end : near[0].start()]):
                spans.append(near[0].start())
                theirs = _lengths(near[0].group(0))
            else:
                free = [m for m in _LENGTH.finditer(blank[:start]) if m.start() not in spans]
                theirs = _lengths((free[-1] if free else near[0] if near else None or [""])[0])
            if theirs and all(_lengths(m[0])[-1:] != theirs for m in mine):
                return ["a change over another length of time"]
        return []

    @staticmethod
    def _wrong_kind(
        text: str, start: int, end: int, until: int, labels: list[str], taken: list[int]
    ) -> str | None:
        """A quarter's figure said to be a year's, or the other way round, or another month's."""
        after = next(_KIND.finditer(text, end, until), None)
        if after is not None and _KIND_AFTER.match(text[end : after.start()]):
            taken.append(after.start())
            said = after
        else:
            before = [m for m in _KIND.finditer(text[:start]) if m.start() not in taken]
            if not before:
                return None
            said = before[-1]
        if said.group("n") and all(re.match(r"\s*(?:Quarter|Year) ended", x) for x in labels):
            return "a figure said to be of more months, or fewer, than it is"
        if said.group("n"):
            return None
        kind = "Quarter ended" if said.group("q") else "Year ended"
        other = "Year ended" if said.group("q") else "Quarter ended"
        if all(x.lstrip().startswith(other) for x in labels):
            return "a figure of a quarter said to be a year's, or the other way round"
        month = (said.group("month") or "")[:3].capitalize()
        dated = [x for x in labels if x.lstrip().startswith(kind)]
        if month and dated and not any(month in x for x in dated):
            return f"a figure that isn't from the {month} quarter"
        return None

    def _strangers(self, text: str, cited: list[Item]) -> list[str]:
        """A name the app doesn't know as a company ("Samsung") must be in the source too."""
        there = f" {simple_text(' '.join(f'{i.title} {i.text}' for i in cited))} "
        if _LACKS.search(text) and not PLACEHOLDER.search(text):
            # "The sources don't say how many work in Austin": the question named it, and
            # nothing is claimed of it.
            there += f"{simple_text(self.question)} "
        for word in self._capitals(self._unnamed(text)):
            plain = simple_text(re.sub(r"['’]s$", "", word))
            # "PCs" and "PC-related", when the source has "PC".
            forms = {plain, simple_text(re.sub(r"(?<=[A-Z])s$|(?<=[A-Z])-[a-z]+$", "", word))}
            if plain and not any(f" {f} " in there for f in forms):
                return [f"a name that isn't in its source: {word}"]
        return []

    def _unnamed(self, text: str) -> str:
        """Without the companies the other checks have already looked at."""
        for start, end, _ in reversed(self.names.spans(text)):
            text = f"{text[:start]}▯{text[end:]}"
        return text

    @staticmethod
    def _capitals(text: str) -> list[str]:
        """The words written as names: a capital inside a sentence, capitals or a small letter
        then a capital anywhere, and a sentence's first word when it says or has something."""
        out = []
        text = PLACEHOLDER.sub(" ▯ ", text)
        for match in re.finditer(r"[A-Za-z][\w&'’\-]*(?:\.[A-Z])*", text):
            word = match.group(0).strip("'’-")
            bare = re.sub(r"['’]s$", "", word)
            if len(bare) == 1 and text[: match.start()][-1:].isdigit():
                continue  # "Item 1A"
            if bare in _PLAIN_NAMES or bare in _MONTHS or not any(c.isupper() for c in bare):
                continue
            if all(p in _PLAIN_NAMES or p.islower() for p in re.split(r"[-/]", bare)):
                continue
            first = not re.search(
                r"[\w▯,;:)(\"“'’—–-]\s*[\"“(]?$", text[: match.start()].rstrip(" ")
            )
            odd = bare[1:] != bare[1:].lower()
            if first and not odd:
                low, follows = bare.casefold(), text[match.start() + len(bare) :]
                known = all(len(p) < 2 or p in ordinary_words() for p in re.split(r"[-/&]", low))
                if known and not (low in _NAMES_TOO and _VERB.match(follows)):
                    continue
            out.append(word)
        return out

    def _general(self, text: Any) -> Checked:
        """An explanation: no figure, no company, no advice, nothing that needs a source."""
        text, reasons = self._words(text)
        if reasons and not text:
            return Checked(None, reasons)
        if PLACEHOLDER.search(text) or "{{" in text:
            reasons.append("a figure in an explanation")
        plain, wrong = self._bare(text, [])
        reasons += [r for r in wrong if "'percent'" not in r]
        reasons += self.guard.check(plain, cited=[]).reasons
        reasons += self._advice(text, [])
        if _NOW.search(text):
            reasons.append("an explanation about now")
        if self.names.mentioned(text) or self._capitals(text):
            reasons.append("a name in an explanation")
        if _THE_COMPANY.search(text):
            reasons.append("an explanation about one company")
        return Checked(None, reasons) if reasons else Checked(Line("general", text))

    def say(self, raw: Any) -> Checked:
        """A line of ordinary chat (talk.py): free to say what it likes, but for a fact about a
        company or a market, what to buy, and a web address nobody checked."""
        if not isinstance(raw, dict) or not isinstance(raw.get("text"), str):
            return Checked(None, ["not a line"])
        text, label = talk.tidy(raw["text"]), None
        if raw.get("t") == "point":
            label = raw.get("label") if isinstance(raw.get("label"), str) else ""
            label = talk.tidy(label).replace("\n", " ").rstrip(".:")[:SHORT] or None
        if not text:
            return Checked(None, ["no words"])
        if len(text) > 3 * LONGEST:
            return Checked(None, ["too long"])
        if what := private.found(f"{label or ''} {text}"):
            return Checked(None, [f"{what}, which is never said"])
        reasons = ["a web address"] if re.search(r"https?://|\bwww\.", text, re.I) else []
        if talk.INVESTING.search(f"{self.question} {label or ''} {text}"):
            reasons += self._advice(text, [])
        for sentence in _SENTENCE.split(text):
            reasons += talk.claims(
                sentence,
                company=bool(self.names.mentioned(f"{label or ''}: {sentence}")),
                happened=bool(_HAPPENED.search(sentence) or _VERDICT.search(sentence)),
            )
        if reasons:
            return Checked(None, list(dict.fromkeys(reasons)))
        return Checked(
            Line(
                "say",
                text,
                style="point" if label or raw.get("t") == "point" else None,
                label=label,
            )
        )

    def _show(self, id_: Any) -> Checked:
        block = self.pack.block(id_) if isinstance(id_, str) else None
        if block is None:
            return Checked(None, ["a chart or table that wasn't given"])
        if block.id in self.shown_blocks:
            return Checked(None, ["shown already"])
        self.shown_blocks.add(block.id)
        return Checked(Line("show", block.title, list(block.source_ids), block=block.id))

    def _missing(self, about: Any) -> Checked:
        text, reasons = self._words(about)
        if len(text) > 160:
            reasons.append("too long")
        if PLACEHOLDER.search(text) or "{{" in text:
            reasons.append("a figure in what is missing")
        plain = text
        for match in _YEAR.finditer(text):  # a year the question asked about
            if match.group(1) in self.question:
                plain = plain.replace(match.group(1), "then")
        reasons += self.guard.check(plain, cited=[]).reasons
        reasons += self._advice(text, [])
        if _TO_TRADE.search(text):  # "a reason not to buy it" is a push, not a thing to look up
            reasons.append("advice wording in what is missing")
        # It names what is missing; what happened would be a claim with no source.
        asked = self.question.casefold()
        for match in _HAPPENED.finditer(text):
            if match.group(0).casefold() not in asked:
                reasons.append(f"a claim in what is missing: {match.group(0)!r}")
        if re.search(r"[.;:]\s", text) or (
            not _ASKING.match(text)
            and any(m.group(0).casefold() not in asked for m in _STATES.finditer(text))
        ):
            reasons.append("a claim in what is missing")
        if reasons:
            return Checked(None, reasons)
        return Checked(Line("missing", f"{NOT_FOUND}{text.rstrip('.')}."))


def simple_text(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", text.casefold().replace("&", " and ")))


class LineReader:
    """Finds each finished JSON object in an answer as its pieces come in. Whatever is between
    objects (a code fence, a stray word) is passed over."""

    def __init__(self, on_object: Callable[[Any], None], *, most: int = 60):
        self._on_object = on_object
        self._most = most
        self._buffer = ""
        self._depth = 0
        self._in_string = self._escaped = False
        self.found = 0

    def feed(self, piece: str) -> None:
        for char in piece:
            if self._depth == 0:
                if char == "{":
                    self._buffer, self._depth = "{", 1
                    self._in_string = self._escaped = False
                continue
            if self._in_string and char == "\n":
                # No string holds a line's end, so this one was broken off: the next line is whole.
                self._give(self._buffer)
                self._buffer, self._depth = "", 0
                continue
            self._buffer += char
            if self._in_string:
                if self._escaped:
                    self._escaped = False
                elif char == "\\":
                    self._escaped = True
                elif char == '"':
                    self._in_string = False
            elif char == '"':
                self._in_string = True
            elif char == "{":
                self._depth += 1
            elif char == "}":
                self._depth -= 1
                if self._depth == 0:
                    self._give(self._buffer)
                    self._buffer = ""

    def _give(self, text: str) -> None:
        self.found += 1
        if self.found > self._most:
            return
        try:
            found = json.loads(text)
        except ValueError:
            found = None
        self._on_object(found)

    @property
    def unfinished(self) -> bool:
        return self._depth > 0
