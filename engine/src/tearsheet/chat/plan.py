"""What a question needs looked up. One small AI call picks from fixed lists; code turns its picks
into a `Plan`, dropping anything that isn't on a list and any company that can't be found."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from tearsheet.chat import history
from tearsheet.chat.advice import (
    asked_side,
    asks_for_advice,
    may_ask_for_advice,
    nameless,
    traded,
)
from tearsheet.chat.house import OWN
from tearsheet.chat.lookups import CHART_DAYS, FILING_SECTIONS, FORMS, LEVELS, MEASURES, SECTIONS
from tearsheet.chat.names import Names
from tearsheet.chat.stocks import PARTS
from tearsheet.chat.talk import INVESTING, PLAY

LOOKUPS = (
    "overview",
    "screen",
    "reports",
    "report_section",
    "changes",
    "metrics",
    "rank",
    "history",
    "prices",
    "rating_rules",
    "watchlist",
    "track_record",
    "search_filings",
)
# "Apple or Nvidia?", and nothing more.
_ONE_OR_OTHER = re.compile(
    r"^\s*(?!(?:is|are|was|were|do|does|did|has|have|had|who|what|which|how|why|when|can|could|will)\b)(?:[\w.&'’-]+\s+){1,3}or(?:\s+[\w.&'’-]+){1,3}\s*\?*\s*$",
    re.I,
)
# A question about the companies before it, not a new list ("Should I buy it?").
_POINTS_BACK = re.compile(
    r"\b(?:it|its|they|them|their|these|those|this\s+(?:one|stock|company)|that\s+(?:one|stock|company)"
    r"|either|both|which\s+(?:one|is|of\s+(?:them|the\s+two)))\b",
    re.I,
)
# Sectors as people name them.
_SECTOR_WORDS = {
    "Information Technology": r"tech|technology|software|chips?|chipmakers?|semiconductors?|semis?|ai\s+stocks",
    "Health Care": r"health|healthcare|pharma|pharmaceuticals?|biotechs?|biotechnology|drug\s?makers?|drug|medical",
    "Financials": r"financials|financial(?=\s+(?:stocks?|shares?|compan\w+|names?|sector|services|firms?|institutions?)\b)|banks?|banking|insurers?|insurance|fintech",
    "Energy": r"energy|oil|gas",
    "Utilities": r"utility|utilities|power\s+companies",
    "Real Estate": r"real\s+estate|property|reits?",
    "Materials": r"materials?|miners?|mining|chemicals?",
    "Industrials": r"industrials?|aerospace|defen[cs]e|airlines?|railroads?|machinery",
    "Consumer Staples": r"staples|food|drinks?|beverages?|groceries|household",
    "Consumer Discretionary": r"discretionary|retail\w*|cars?|carmakers?|autos?|restaurants?|travel|hotels?|luxury",
    "Communication Services": r"communications?|telecoms?|media|streaming",
}
KINDS = ("data", "general", "advice", "chat")
MAX_COMPANIES = 25
MAX_LOOKUPS = 5
MAX_TERMS = 10


class PlanDraft(BaseModel):
    """The planner's answer. Everything is a plain word, so one it made up costs only itself:
    `resolve` checks each against its list."""

    model_config = ConfigDict(extra="ignore")

    kind: str = "data"
    companies: list[str] = Field(default_factory=list)
    scope: str = "named"
    sector: str | None = None
    lookups: list[str] = Field(default_factory=list)
    sections: list[str] = Field(default_factory=list)
    measures: list[str] = Field(default_factory=list)
    order: str = "highest"
    side: str = "buy"
    parts: list[str] = Field(default_factory=list)
    count: int = 0
    items: list[str] = Field(default_factory=list)
    by: str = "quarter"
    span: str = "year"
    search_terms: list[str] = Field(default_factory=list)
    forms: list[str] = Field(default_factory=list)
    filing_parts: list[str] = Field(default_factory=list)
    since: str | None = None
    until: str | None = None


@dataclass
class Plan:
    kind: str = "data"
    ciks: list[int] = field(default_factory=list)
    scope: str = "named"
    sector: str | None = None
    lookups: list[str] = field(default_factory=list)
    sections: list[str] = field(default_factory=list)
    measures: list[str] = field(default_factory=list)
    highest: bool = True
    # A list to choose from: the rating it wants, or the score parts it is put in order by.
    side: str = "Buy"
    parts: list[str] = field(default_factory=list)
    # The one rating a list keeps to: "Buy" for "Which companies are rated Buy?".
    only: str = ""
    # A list that has to leave out any company with real debt, not only score well for low debt.
    hardly_any_debt: bool = False
    # What a buying question says it turns on, beyond the rating.
    dividend: bool = False
    # A list whose companies the question's own words settle, so no planning call is needed.
    sure: bool = False
    # "Should I buy it?" with nothing before it to be about.
    guessed: bool = False
    # About all the person owns, which isn't known: their watchlist stands in for it.
    own: bool = False
    count: int = 10
    items: list[str] = field(default_factory=list)
    by: str = "quarter"
    span: str = "year"
    terms: list[str] = field(default_factory=list)
    forms: list[str] = field(default_factory=list)
    filing_parts: list[str] = field(default_factory=list)
    since: str | None = None
    until: str | None = None
    # Say what each measure was worked out from ("Explain this number").
    inputs: bool = False
    # Names the question gave that fit no company, or more than one.
    unknown: list[str] = field(default_factory=list)

    def out(self) -> dict[str, Any]:
        """What was looked up, for the saved message."""
        return {k: v for k, v in vars(self).items() if v not in (None, [], "", False)}


def _known(values: Sequence[str], allowed: Any, limit: int) -> list[str]:
    seen = [v.strip() for v in values if isinstance(v, str)]
    return list(dict.fromkeys(v for v in seen if v in allowed))[:limit]


def _day(text: str | None) -> str | None:
    try:
        return date.fromisoformat((text or "").strip()).isoformat()
    except ValueError:
        return None


def instructions(
    question: str, names: Names, earlier: Sequence[tuple[str, list[int]]], today: date, prompt: str
) -> str:
    parts = [
        prompt,
        f"Today is {today.isoformat()}. The sectors: {', '.join(names.sectors())}.",
    ]
    if earlier:
        rows = [
            f"- {asked[:300]}"
            + (f" [companies: {', '.join(names.ticker(c) for c in ciks)}]" if ciks else "")
            for asked, ciks in earlier
        ]
        parts.append("The earlier questions in this chat, oldest first:\n" + "\n".join(rows))
    parts.append(f"The question:\n{question}")
    return "\n\n".join(parts)


def _terms_of(question: str) -> list[str]:
    """The question's own words, for a search when the planner gave none."""
    common = set(
        "a about all an and any are as at be been by can did do does for from give had has have how"
        " i in into is it its latest me mention mentions of on or our over say says show tell than"
        " that the their them there these they this to up us was were what when where which who"
        " why will with would you your company companies filing filings report reports".split()
    )
    words = [w for w in re.findall(r"[A-Za-z][A-Za-z\-]{2,}", question) if w.lower() not in common]
    return list(dict.fromkeys(words))[:MAX_TERMS]


def resolve(
    draft: PlanDraft,
    question: str,
    names: Names,
    *,
    in_play: Sequence[int] = (),
    shown: int | None = None,
) -> Plan:
    """The plan code will run. `in_play` holds the companies of the question before, and `shown`
    the company whose page the question was asked from."""
    unknown, found, guessed = [], names.mentioned(question), False
    # "out_of_scope" was this kind's name when such a question was turned away.
    if draft.kind in ("chat", "out_of_scope"):
        traded_for = draft.companies or INVESTING.search(question)
        named = any(names.find(c) for c in draft.companies if isinstance(c, str))
        stocks = found or named or (traded_for and asks_for_advice(question))
        if PLAY.search(question) or not stocks:
            return Plan(kind="chat")
    for text in draft.companies[:MAX_COMPANIES]:
        cik = names.find(text) if isinstance(text, str) else None
        if cik is None:
            if isinstance(text, str) and text.strip() and text.casefold() in question.casefold():
                unknown.append(text.strip()[:60])
        elif cik not in found:
            found.append(cik)
    if asks_for_advice(question) and _sector_in(question, names) is None:
        # "Should I buy bitcoin?": said to be not covered, never answered with other companies.
        for text in traded(question):
            cik = names.find(text)
            if cik is not None:
                found += [cik] if cik not in found else []
            elif not names.mentioned(text) and text.casefold() not in map(str.casefold, unknown):
                unknown.append(text[:60])
    either = _either(question, names)  # "Coke or Pepsi?": neither is dropped
    if either:
        found = list(dict.fromkeys([*(c for _, c in either if c is not None), *found]))
        for name in (n for n, c in either if c is None):
            if not any(u.casefold() in name.casefold() for u in unknown):
                unknown.append(name)
    only = "" if found or unknown else rating_asked_for(question, names)
    own = not found and asks_for_advice(question) and OWN.search(question) is not None
    if own:
        unknown = []
    kind = draft.kind if draft.kind in KINDS and draft.kind != "chat" else "data"
    lookups = _known(draft.lookups, LOOKUPS, MAX_LOOKUPS)
    if (
        asks_for_advice(question)
        or (len(found) > 1 and _ONE_OR_OTHER.match(question))
        or ("screen" in lookups and not found and not unknown)
        or only
    ):
        kind = "advice"
    elif found and kind == "general":
        kind = "data"
    sector = next(
        (s for s in names.sectors() if draft.sector and s.lower() == draft.sector.strip().lower()),
        None,
    )
    scope = draft.scope if draft.scope in ("named", "watchlist", "sector", "index", "none") else ""
    if scope == "sector" and sector is None:
        scope = "named"
    if own:
        sector, scope = None, "index"
    elif kind == "advice" and not found:
        sector = sector or _sector_in(question, names)
        if re.search(r"\bwatch\s?list\b", question, re.I):
            scope = "watchlist"
        elif sector:
            scope = "sector"
        elif scope != "watchlist":
            # "What should I buy?" asks for a list. "Should I buy it?" is about the one before.
            scope = "named" if _POINTS_BACK.search(question) else "index"
    if not found and not unknown and kind in ("data", "advice") and scope in ("named", "none", ""):
        # "What about its margins?": the company open on screen, or the ones just talked about.
        found = [shown] if shown is not None else list(in_play)
        if not found and kind == "advice":
            scope, guessed = "index", _POINTS_BACK.search(question) is not None
    if unknown and not found and kind == "advice" and scope != "sector":
        # Only a company nobody here knows: a list of others would answer another question.
        kind, scope, lookups = "data", "named", []
    listed = kind == "advice" and not found
    side = (
        only
        or asked_side(question)
        or ("Sell" if draft.side.strip().lower() == "sell" and kind == "advice" else "Buy")
    )
    plan = Plan(
        kind=kind,
        ciks=found[:MAX_COMPANIES],
        scope=scope or "named",
        sector=sector,
        lookups=[x for x in lookups if x != "screen"],
        sections=_known(draft.sections, SECTIONS, 4),
        measures=_known(draft.measures, {**MEASURES, **LEVELS}, 8),
        highest=draft.order != "lowest",
        side=side,
        guessed=guessed,
        own=own,
        only=only if listed else "",
        hardly_any_debt=listed and _HARDLY_ANY_DEBT.search(question) is not None,
        dividend=kind == "advice" and bool(found) and _DIVIDEND.search(question) is not None,
        sure=own or listed and (scope == "watchlist" or sector is not None or bool(only)),
        parts=(
            _known([p.strip().lower() for p in draft.parts if isinstance(p, str)], PARTS, 3)
            or _parts_in(question)
        )
        if listed
        else [],
        count=max(1, min(int(draft.count or (5 if listed else 10)), 25)),
        items=_known(draft.items, history.ITEMS, 4),
        by=draft.by if draft.by in ("quarter", "year") else "quarter",
        span=draft.span if draft.span in CHART_DAYS else "year",
        terms=[t.strip()[:60] for t in draft.search_terms if isinstance(t, str) and t.strip()][
            :MAX_TERMS
        ],
        forms=_known(draft.forms, FORMS, 3),
        filing_parts=_known(draft.filing_parts, FILING_SECTIONS, 4),
        since=_day(draft.since),
        until=_day(draft.until),
        unknown=list(dict.fromkeys(unknown)),
    )
    _complete(plan, question)
    return plan


# A quality asked for, and the score part that measures it.
_PART_WORDS = {
    "valuation": r"cheap\w*|undervalued|value\s+stocks?|good\s+value|low\s+p/?e",
    "balance sheet": r"(?:low|little|no|less|minimal|(?:hardly|barely|scarcely)\s+any|almost\s+no|not\s+much|without\s+(?:much\s+)?)\s*debt|debt[\s-]free|safe\w*|balance\s+sheets?",
    "profitability": r"profitable|profitability|high\s+margins?|quality",
    "momentum": r"momentum|trending",
}


# "Low debt" is a matter of degree, which the score part says; these are not.
_HARDLY_ANY_DEBT = re.compile(
    r"\b(?:(?:little|no|zero|minimal|(?:hardly|barely|scarcely)\s+any|almost\s+no|not\s+much"
    r"|without\s+(?:much\s+|any\s+)?)\s*debt|debt[\s-]free)\b",
    re.I,
)
_DIVIDEND = re.compile(r"\bdividends?\b", re.I)
_RATED = re.compile(
    r"\b(?:rated?|rating(?:\s+(?:of|is))?)\s+(?:as\s+)?(?:an?\s+)?(buy|hold|sell)s?\b(?!\s+(?:mean|(?:or|and)\s+(?:buy|hold|sell))\b)"
    r"|\b(buy|hold|sell)[\s-]+rat(?:ed|ings?)\b(?!\s+mean)",
    re.I,
)
_A_LIST = re.compile(
    r"\b(?:stocks?|compan(?:y|ies)|shares|names|watch\s?list|anything|everything|nothing|any\s+of)\b",
    re.I,
)
# About the ratings' past, or how they came to be: not a list of who has one today.
_NOT_TODAY = re.compile(
    r"\bhow\s+(?:often|many|did|do|have|well|accurate)\b|\b(?:was|were|been|used\s+to|turn(?:ed)?\s+out|past|previous\w*"
    r"|last|since|went|gone|became|turn(?:ed|s)?|chang\w*|mov(?:e|ed)|upgrad\w*|downgrad\w*|alerts?|histor\w*|track\s+record)\b",
    re.I,
)


def rating_asked_for(question: str, names: Names) -> str:
    """The rating a question wants a list of: "Buy" for "Which companies are rated Buy and have
    hardly any debt?". Nothing when it names a company, or asks for a figure no list is made by."""
    found = _RATED.search(question)
    if (
        found is None
        or not _A_LIST.search(question)
        or _NOT_TODAY.search(question)
        or _A_MEANING.search(question)
        or _IN_FILINGS.search(question)
        or _POINTS_BACK.search(question)
        or names.mentioned(question)
    ):
        return ""
    parts = _parts_in(question)
    if not parts and (_figures_in(question, names)[0] or _MOST.search(question)):
        return ""
    return (found.group(1) or found.group(2)).capitalize()


_ONE = r"[A-Za-z][\w.&'’\-]*(?:\s+[A-Za-z&][\w.&'’\-]*){0,3}?"
_ENDS = r"(?=\s*(?:[,;:?.!]|$))"
_EITHER = tuple(
    re.compile(p, re.I)
    for p in (
        rf"(?:^|[,:;?]\s*)({_ONE})\s+(?:or|vs\.?|versus)\s+({_ONE}){_ENDS}",
        rf"\bbetween\s+({_ONE})\s+(?:and|or)\s+({_ONE}){_ENDS}",
    )
)


def _either(question: str, names: Names) -> list[tuple[str, int | None]]:
    """The two sides of "Coke or Pepsi, which should I buy?", in order. A side written as a name
    that nobody here knows has no company. Nothing unless the other side is one."""
    out: list[tuple[str, int | None]] = []
    for match in (m for p in _EITHER for m in p.finditer(question)):
        sides = [x.strip() for x in match.groups()]
        here = [names.mentioned(x) for x in sides]
        # "Should I buy Apple" is Apple, with the words before it.
        known = [names.find(x) or (h[0] if h else None) for x, h in zip(sides, here, strict=True)]
        if not any(here):
            continue
        for text, cik in zip(sides, known, strict=True):
            if cik is not None:
                out.append((text, cik))
            elif text[0].isupper() and not nameless(text):
                out.append((text[:60], None))
    return out


def _parts_in(question: str) -> list[str]:
    return [p for p, words in _PART_WORDS.items() if re.search(rf"\b(?:{words})\b", question, re.I)]


def _sector_in(question: str, names: Names) -> str | None:
    """The one sector a question names in everyday words."""
    said = [
        sector
        for sector, words in _SECTOR_WORDS.items()
        if re.search(rf"\b(?:{words})\b", question, re.I)
        or re.search(rf"\b{re.escape(sector)}\b", question, re.I)
    ]
    return said[0] if len(said) == 1 and said[0] in names.sectors() else None


def _complete(plan: Plan, question: str) -> None:
    """Fill what a lookup needs and the planner left out, and drop what can't run."""
    if plan.kind != "data":
        return
    if plan.unknown and not plan.ciks and plan.scope == "named":
        # Only a company nobody here knows: searching every other one would answer another
        # question.
        plan.lookups = []
        return
    if not plan.lookups:
        plan.lookups = (
            ["overview", "report_section", "search_filings"] if plan.ciks else ["search_filings"]
        )
    if "search_filings" in plan.lookups and not plan.terms:
        plan.terms = _terms_of(question)
        if not plan.terms:
            plan.lookups.remove("search_filings")
    if "report_section" in plan.lookups and not plan.sections:
        plan.sections = ["business", "results", "risks"]
    add_balances(plan, question)
    if "history" in plan.lookups and not plan.items:
        plan.items = ["revenue", "net_income"]
    if "rank" in plan.lookups and not plan.measures:
        plan.measures = ["score_percentile"]
    if plan.scope == "watchlist" and not {"watchlist", "search_filings", "rank"} & set(
        plan.lookups
    ):
        plan.lookups.insert(0, "watchlist")


_LISTED = re.compile(r"\b(?:stocks?|compan(?:y|ies)|shares|names)\b", re.I)
_RANKED = re.compile(r"\b(?:best|worst|top|safest|strongest|weakest|riskiest)\b", re.I)
_A_MEANING = re.compile(
    r"^\s*(?:what\s+(?:is|are|does)|what['’]s|explain|define)\s+(?:an?\s+|the\s+meaning\s+of\s+)"
    r"|^\s*what\s+does\b.*\bmean\b",
    re.I,
)


_PE = r"(?:p/?e|price[- ]to[- ]earnings)(?:\s+ratios?)?"
ASKS_FOR_PE = re.compile(rf"(?<![\w/]){_PE}(?![\w/])", re.I)
# The figures a question can name in its own words, and the lookup that has each. The narrower
# name comes first: a match is taken out before the next is tried, so "profit margin" isn't
# profit as well.
_FIGURES: tuple[tuple[str, tuple[str, ...], str], ...] = (
    ("overview", (), rf"{_PE}|scores?"),
    ("metrics", ("interest_coverage",), r"interest\s+coverage"),
    ("metrics", ("free_cash_flow_yield",), r"(?:free\s+cash\s+flow|fcf)\s+yields?"),
    ("metrics", ("earnings_yield",), r"earnings\s+yields?"),
    ("metrics", ("return_on_invested_capital",), r"roic|returns?\s+on\s+(?:invested\s+)?capital"),
    ("metrics", ("return_on_equity",), r"roe|returns?\s+on\s+equity"),
    ("history", ("total_debt",), r"total\s+(?:debt|borrowings?)|(?:long[- ]term\s+)?borrowings?"),
    ("metrics", ("net_debt_to_ebitda",),
     r"(?:net\s+)?debt(?:\s*(?:to|/)\s*ebitda)?(?:\s+(?:levels?|loads?|ratios?))?|leverage"),
    ("metrics", ("net_share_issuance",), r"share\s+counts?|buy-?backs?|dilution"),
    ("metrics", ("asset_growth",), r"asset\s+growth"),
    ("history", ("net_income",), r"net\s+margins?"),
    ("metrics", ("operating_margin",), r"(?<!gross\s)(?:(?:operating|profit)\s+)?margins?"),
    ("history", ("operating_cash_flow", "capital_spending"), r"free\s+cash\s+flows?|fcf"),
    ("history", ("operating_cash_flow",), r"(?:operating\s+)?cash\s+flows?|cash\s+from\s+operations"),
    ("history", ("cash", "cash_only"),
     r"cash(?:\s+(?:balances?|piles?|holdings?|reserves?|position|on\s+hand|and\s+(?:cash\s+equivalents|investments)))?"),
    ("history", ("diluted_eps",), r"eps|earnings\s+per\s+share"),
    ("history", ("operating_income",), r"operating\s+(?:income|profits?)"),
    ("history", ("interest_expense",), r"interest\s+(?:expenses?|costs?|payments?)"),
    ("history", ("capital_spending",), r"cap-?ex|capital\s+(?:spending|expenditures?)"),
    ("history", ("stock_based_pay",), r"(?:stock|share)[- ]based\s+(?:pay|compensation)"),
    ("history", ("dividends_paid",), r"dividends?(?:\s+paid)?"),
    ("history", ("revenue",), r"revenues?|(?:net\s+)?sales"),
    ("history", ("net_income",), r"net\s+(?:income|profits?)|profits?|earnings"),
    ("prices", (),
     r"(?:share|stock|closing)\s+prices?|(?:stock|shares)\s+(?:done|moved|performed|performance)"),
)  # fmt: skip
# Words that go with asking for a figure. Any other says the question is about something else too.
_ASKING = re.compile(
    r"\b(?:compared?|comparing|comparison|versus|high(?:er|est)?|low(?:er|est)?|most|least|more|less"
    r"|much|many|big(?:ger|gest)?|large(?:st|r)?|small(?:er|est)?|gr(?:ow|ows|own|ew|owth)|changed?"
    r"|moved?|done|trend(?:s|ed)?|years?|quarters?|quarterly|yearly|annual(?:ly)?|months?|last|past"
    r"|current(?:ly)?|today|now|recent(?:ly)?|between|levels?|ratios?|figures?|numbers?|five|three"
    r"|time|give|list|please|look|looks|like|stock|stocks|shares?)\b",
    re.I,
)
_IN_FILINGS = re.compile(
    r"\b(?:say(?:s|ing)?|said|mention\w*|warn\w*|discuss\w*|talk\w*|describ\w*)\b", re.I
)
_MOST = re.compile(r"\b(?:most|highest|biggest|largest|least|lowest|smallest)\b", re.I)
_LEAST = re.compile(r"\b(?:least|lowest|smallest)\b", re.I)


_OWED = r"(?<!net\s)(?<!no\s)(?<!low\s)\bdebts?\b(?!\s*(?:to|/|-)\s*(?:ebitda|equity))"
_OVER_TIME = re.compile(
    r"\b(?:years?|yearly|annual(?:ly)?|quarters?|quarterly|over\s+time|history|chang\w+|gr[eo]w\w*"
    r"|ris(?:e|en|ing)|rose|fall\w*|fell|trend\w*|paid\s+(?:down|off)|pay(?:ing)?\s+(?:down|off)"
    r"|since|compared\s+(?:to|with)\s+last)\b",
    re.I,
)


def balances_in(question: str, *, now: bool = False) -> list[str]:
    """What a question asks a company owes or holds, as amounts filed period by period: total
    debt when it is named or asked about over time (or at all, with `now`), and cash."""
    if _IN_FILINGS.search(question):
        return []
    out = []
    if re.search(r"\b(?:total\s+(?:debt|borrowings?)|borrowings?)\b", question, re.I) or (
        re.search(_OWED, question, re.I) and (now or _OVER_TIME.search(question))
    ):
        out.append("total_debt")
    if re.search(r"\bcash\b(?!\s*(?:flows?|from|returns?|dividends?|generat\w+))", question, re.I):
        out += ["cash", "cash_only"]
    return out


def add_balances(plan: Plan, question: str, *, now: bool = False) -> None:
    """Look up what the companies named owe and hold when the question asks for it and the
    planner left it out."""
    if plan.kind != "data" or not plan.ciks or len(plan.ciks) > FEW_BALANCES:
        return
    wanted = [x for x in balances_in(question, now=now) if x not in plan.items]
    if wanted:
        if "history" not in plan.lookups:
            plan.items = []  # named without the lookup that reads them
            plan.lookups.insert(0, "history")
        plan.items = [*wanted, *plan.items][:5]


FEW_BALANCES = 4


def _figures_in(question: str, names: Names) -> tuple[dict[str, list[str]], bool]:
    """The figures a question names, by the lookup that has them, and whether it is about
    anything more than those."""
    rest = question
    for start, end, _ in sorted(names.spans(question), reverse=True):
        rest = f"{rest[:start]} {rest[end:]}"
    found: dict[str, list[str]] = {}
    for lookup, wanted, words in _FIGURES:
        rest, count = re.subn(rf"(?<![\w/])(?:{words})(?![\w/])", " ", rest, flags=re.I)
        if count:
            found.setdefault(lookup, []).extend(wanted)
    held = [x for x in balances_in(question) if x not in found.get("history", [])]
    if held:
        found["history"] = held + found.get("history", [])
    more = _IN_FILINGS.search(rest) is not None or bool(_terms_of(_ASKING.sub(" ", rest)))
    return found, more


def _ask_for(draft: PlanDraft, figures: dict[str, list[str]], more: bool) -> None:
    """Look up the figures named, and search as well when the question is about more."""
    draft.lookups = list(figures)
    if more:
        others = ("overview", "report_section", "search_filings")
        draft.lookups += [x for x in others if x not in figures]
    draft.measures = figures.get("metrics", [])
    draft.items = figures.get("history", [])


def fallback(
    question: str, names: Names, *, in_play: Sequence[int] = (), shown: int | None = None
) -> Plan:
    """The plan when the planner's answer can't be read, from the question's own words."""
    draft = PlanDraft(kind="advice" if may_ask_for_advice(question) else "data")
    on_the_list = re.search(r"\bwatch\s?list\b", question, re.I) is not None
    figures, more = _figures_in(question, names)
    if re.search(
        r"\b(?:years|yearly|annual(?:ly)?|(?:last|fiscal|full|each|every|per|by)[- ]year)\b",
        question,
        re.I,
    ):
        draft.by = "year"
    if names.mentioned(question):
        if draft.kind == "data" and figures:
            _ask_for(draft, figures, more)
    elif _LISTED.search(question) and (_parts_in(question) or _RANKED.search(question)):
        draft.kind = "advice"
        draft.scope = "watchlist" if on_the_list else "index"
    elif (
        draft.kind == "data"
        and figures.get("metrics")
        and _MOST.search(question)
        and (_LISTED.search(question) or on_the_list)
        and not _IN_FILINGS.search(question)
        and not _POINTS_BACK.search(question)
    ):
        draft.lookups, draft.measures = ["rank"], figures["metrics"][:1]
        draft.order = "lowest" if _LEAST.search(question) else "highest"
        draft.sector = _sector_in(question, names)
        draft.scope = "watchlist" if on_the_list else "sector" if draft.sector else "index"
    elif on_the_list and draft.kind == "data":
        draft.scope, draft.lookups = "watchlist", ["watchlist"]
        if figures.get("metrics"):
            draft.lookups, draft.measures = ["metrics", "watchlist"], figures["metrics"]
    elif _A_MEANING.search(question):
        draft.kind = "general"
    elif draft.kind == "data" and figures and (in_play or shown is not None):
        # "And its debt?": the company before, or the one open on screen.
        _ask_for(draft, figures, more)
    return resolve(draft, question, names, in_play=in_play, shown=shown)
