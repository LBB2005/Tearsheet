"""What a question needs looked up. One small AI call picks from fixed lists; code turns its picks
into a `Plan`, dropping anything that isn't on a list and any company that can't be found."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from tearsheet.chat import history, sift
from tearsheet.chat.advice import (
    asked_side,
    asks_for_advice,
    may_ask_for_advice,
    nameless,
    traded,
    worried_about_one_thing,
)
from tearsheet.chat.house import OWN
from tearsheet.chat.lookups import (
    CHART_DAYS,
    FILING_SECTIONS,
    FORMS,
    RANKED,
    SECTIONS,
)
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
    "filter",
    "history",
    "segments",
    "prices",
    "rating_rules",
    "watchlist",
    "track_record",
    "method",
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
_THEIRS = re.compile(
    r"(\b(?:stocks|companies|names|shares|which|who|that)\b[^?.;]*?)\b(?:their|its|they|them)\b",
    re.I,
)
# "Is that more than Disney?": the one before belongs in the answer beside the one named.
_AGAINST_IT = re.compile(
    r"\b(?:is|was|are|were|does|do|did|has|have|how\s+(?:does|do|did|is))\s+(?:that|it|this|they|its)\b.{0,60}?"
    r"\b(?:than|compared?\s+(?:to|with)|against|versus|vs)\b",
    re.I | re.S,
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
    # A ranking asked for from both ends ("which is best and which is worst?").
    both: bool = False
    # The conditions a list has to meet, read from the question's own words.
    want: sift.Sift = field(default_factory=sift.Sift)
    # The year or the number of years a question counts from ("since 2022", "last five years").
    start: int | None = None
    last: int | None = None
    # About how a figure changed more than how big it is.
    grew: bool = False
    question: str = ""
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
        out = {
            k: v
            for k, v in vars(self).items()
            if k not in ("want", "question") and v not in (None, [], "", False)
        }
        if self.want:
            out["want"] = [f"{t.name} {'>' if t.over else '<'} {t.line:g}" for t in self.want.tests]
            out["want"] += [f"rated {self.want.rating}"] if self.want.rating else []
        return out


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
    for text in list(unknown):
        cik = names.beside(text, found)
        if cik is not None:
            unknown.remove(text)
            found += [cik] if cik not in found else []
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
    how = asks_how(question)
    wide = draft.scope in ("index", "sector", "watchlist")
    want = _wanted(question, names, wide) if not how and not unknown else sift.Sift()
    several = len(in_play) > 1 and _POINTS_BACK.search(question) is not None
    # "Stocks that lost half their value": the stocks of the list, not the one before.
    back = _POINTS_BACK.search(_THEIRS.sub(r"\1", question)) is not None
    if want and (found or (back and not several)):
        want = sift.Sift()  # one company's own figures, not a list to test
    if how:
        kind = "data"
        lookups = [*(["rating_rules"] if found else []), "method"]
    elif want and not asks_for_advice(question):
        kind = "data"
        lookups = ["filter", *(["search_filings"] if "search_filings" in lookups else [])]
    elif found and _worry_about_an_item(question):
        kind = "data"
    elif (
        asks_for_advice(question)
        or (len(found) > 1 and _ONE_OR_OTHER.match(question))
        or ("screen" in lookups and not found and not unknown)
        or only
    ):
        kind = "advice"
    elif found and (kind == "general" or worried_about_one_thing(question)):
        kind = "data"
    sector = next(
        (s for s in names.sectors() if draft.sector and s.lower() == draft.sector.strip().lower()),
        None,
    )
    scope = draft.scope if draft.scope in ("named", "watchlist", "sector", "index", "none") else ""
    if scope == "sector" and sector is None:
        scope = "named"
    if how and not found:
        scope = "none"
    elif want and kind == "data" and not several:
        sector = _sector_in(question, names) or sector
        listed_ = re.search(r"\bwatch\s?list\b", question, re.I) or scope == "watchlist"
        scope = "watchlist" if listed_ else "sector" if sector else "index"
    elif own:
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
    if (
        not found
        and not unknown
        and not how
        and kind in ("data", "advice")
        and (scope in ("named", "none", "") or (want and several))
    ):
        # "What about its margins?": the company open on screen, or the ones just talked about.
        found = [shown] if shown is not None else list(in_play)
        if not found and kind == "advice":
            scope, guessed = "index", _POINTS_BACK.search(question) is not None
    if unknown and not found and kind == "advice" and scope != "sector":
        # Only a company nobody here knows: a list of others would answer another question.
        kind, scope, lookups = "data", "named", []
    if len(found) == 1 and not unknown and kind == "data" and _AGAINST_IT.search(question):
        before = [shown] if shown is not None else list(in_play)
        if len(before) == 1 and before[0] not in found:
            found = [*before, *found]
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
        measures=_known(draft.measures, RANKED, 8),
        highest=draft.order != "lowest",
        both=_BOTH_ENDS.search(question) is not None,
        want=want,
        start=_since_year(question),
        last=_last_years(question),
        grew=_GREW.search(question) is not None,
        question=question,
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
        items=_known(draft.items, history.ITEMS, 5),
        by="year"
        if _FULL_YEAR.search(question) and not re.search(r"\bquarter", question, re.I)
        else draft.by
        if draft.by in ("quarter", "year")
        else "quarter",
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
_NOT_RATED = re.compile(
    r"(?:n['’]t|\bnot|\bnever|\bnothing|\bwithout\s+an?|\bexcept|\bexcluding|\bother\s+than|\bavoid\w*)\s+(?:\w+\s+){0,2}?"
    r"(?:(?:rated?|rating(?:\s+(?:of|is))?)\s+(?:as\s+)?(?:an?\s+)?(?:buy|hold|sell)|(?:buy|hold|sell)[\s-]+rat(?:ed|ings?))\b",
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


_PRICE_MOVED = re.compile(
    r"\b(?:over|in|during)\s+the\s+(?:past|last)?\s*(?:year|(?:12|twelve)\s+months)\b"
    r"|\b(?:went|gone|moved)\s+(?:up|down)\b",
    re.I,
)


def rating_asked_for(question: str, names: Names) -> str:
    """The rating a question wants a list of: "Buy" for "Which companies are rated Buy and have
    hardly any debt?". Nothing when it names a company, or asks for a figure no list is made by."""
    found = _RATED.search(question)
    if (
        found is None
        or _NOT_RATED.search(question)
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
    if "method" in plan.lookups or "filter" in plan.lookups and plan.want:
        if "search_filings" in plan.lookups and not plan.terms:
            plan.lookups.remove("search_filings")
        return
    plan.lookups = [x for x in plan.lookups if x != "filter"]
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
    add_named(plan, question)
    if len(plan.ciks) == 1 and _WHAT_IT_DOES.search(question) and "segments" not in plan.lookups:
        plan.lookups = [*plan.lookups[: MAX_LOOKUPS - 1], "segments"]
    if plan.ciks and len(plan.ciks) <= 3 and _BY_PART.search(question):
        if "segments" not in plan.lookups:
            plan.lookups = ["segments", *plan.lookups][:MAX_LOOKUPS]
        plan.lookups.sort(key=lambda x: x != "segments")
    if "history" in plan.lookups and not plan.items:
        plan.items = ["revenue", "net_income"]
    if "rank" in plan.lookups and not plan.measures:
        plan.measures = ["score_percentile"]
    if "metrics" in plan.lookups and plan.measures:
        # Figures only a ranking works out; a named company's come with its history and overview.
        plan.measures = [
            m for m in plan.measures if m not in sift.FIGURES or "rank" in plan.lookups
        ]
        if not plan.measures:
            plan.lookups.remove("metrics")
            plan.lookups = plan.lookups or ["overview"]
    if (plan.start or plan.last) and "history" in plan.lookups:
        years = plan.last or date.today().year - (plan.start or 0)
        plan.by = "year" if years >= 2 else plan.by
    if plan.scope == "watchlist" and not {"watchlist", "search_filings", "rank"} & set(
        plan.lookups
    ):
        plan.lookups.insert(0, "watchlist")


_HOW = re.compile(
    r"\bhow\s+(?:do|does|did|are|is|can|would)\s+(?:you|it|this|the\s+app|tearsheet|(?:the\s+|your\s+|these\s+|those\s+)?(?:ratings?|scores?))\b"
    r"(?=.*\b(?:decid\w*|rat(?:e|es|ed|ing|ings)|scor\w+|work(?:ed|s)?\s+(?:it\s+|this\s+|them\s+)?out|calculat\w*|com(?:e|es)\s+up|pick\w*|choos\w*|judg\w*|determin\w*|mak(?:e|es)|made|set|figur\w+|know|tell)\b)"
    r"(?=.*\b(?:buy|sell|hold|ratings?|scores?|rate|stocks?)\b)"
    r"|\b(?:is|are)\s+(?:it|this|that|the\s+(?:ratings?|scores?)|your\s+(?:ratings?|scores?)|these|they)\s+(?:all\s+)?(?:just\s+|only\s+|really\s+)?(?:an?\s+)?(?:ai|chatgpt|claude|guess\w*|made\s+up|random)\b"
    r"|\bwhat\s+(?:makes|counts\s+as|does\s+it\s+take\s+(?:for|to))\b.{0,40}\b(?:a|an|be)\s+(?:a\s+|an\s+)?(?:buy|sell|hold)\b"
    r"|\b(?:how|what)\b.{0,30}\b(?:rating|score|scoring)\s+(?:system|method|rules?|works?|based\s+on|mean)\b",
    re.I,
)


def asks_how(question: str) -> bool:
    """Whether a question is about how ratings are decided, not about what to do."""
    return _HOW.search(question) is not None and not re.search(
        r"\b(?:i|we)\s+(?:should|buy|sell)\b|\bshould\s+i\b|\bhow\s+(?:often|many|accurate)\b",
        question,
        re.I,
    )


def _wanted(question: str, names: Names, wide: bool) -> sift.Sift:
    """The conditions a question sets on a list of companies. `wide` says it was read as one."""
    a_list = (
        wide or _LISTED.search(question) or _A_LIST.search(question) or _sector_in(question, names)
    )
    if not a_list or _A_MEANING.search(question):
        return sift.Sift()
    want = sift.read(question)
    if _of_the_past(question, want):
        # What can be tested still is, and the answer says what was left out of it.
        every = sift.clauses(question)
        parts = _about_companies(every)
        past = [p for p in parts if _of_the_past(p, sift.read(p))]
        if not past and len(parts) == len(every):
            return sift.Sift()
        want = sift.read(" and ".join(p for p in parts if p not in past))
        want.untested = " and ".join(_AS_A_LIST.sub("", p) for p in past)
        if not want.tests:
            return want
    rated = _RATED.search(question)
    now = sift.span(question)[1].replace("last", "")
    if any(t.name == "year_change" for t in want.tests):  # the price's past, not the rating's
        now = _PRICE_MOVED.sub(" ", now)
    if rated is not None and not _NOT_TODAY.search(now):
        rating = (rated.group(1) or rated.group(2)).capitalize()
        if _NOT_RATED.search(question):
            want.unrated = rating
        elif want:
            want.rating = rating
    return want


_AS_A_LIST = re.compile(
    r"^.*?\b(?:stocks|compan(?:y|ies)|shares|names)\s+(?:(?:that|which|who|to\s+have)\s+)?(?:(?:have|has|had)\s+)?",
    re.I,
)


def _of_the_past(question: str, want: sift.Sift) -> bool:
    """Whether it asks about a time none of the conditions read from it are for."""
    row, rest = sift.in_a_row(question)
    years, rest = sift.span(rest)
    if _HISTORICAL.search(rest):
        return True
    return (row or years) > 1 and not any(sift.split_name(t.name)[1] > 1 for t in want.tests)


# "I retire next year": what someone says of their own life sets no condition on companies.
_OF_ONESELF = re.compile(r"^\s*(?:i|i['’]\w+|we|my|our)\b", re.I)


def _about_companies(parts: list[str]) -> list[str]:
    return [p for p in parts if not _OF_ONESELF.match(p) or _LISTED.search(p) or _A_LIST.search(p)]


# About another time than now or the last full year, which no saved list can answer.
_HISTORICAL = re.compile(
    r"\b(?:each|every)\s+year\b|\bfor\s+(?:\w+\s+)?(?:\w+\s+)?years\b|\b(?:last|past)\s+(?:\d+|two|three|four|five|ten|few|several)\s+years\b"
    r"|\bsince\s+(?:19|20)\d\d\b|\bnext\s+(?:year|quarter)\b|\bin\s+(?:19|20)\d\d\b|\b(?:last|past|latest|this)\s+quarter\b",
    re.I,
)
_BOTH_ENDS = re.compile(
    r"\b(?:best|highest|strongest|top|most|biggest|cheapest|safest)\b.*\b(?:worst|lowest|weakest|bottom|least|smallest|priciest|riskiest)\b"
    r"|\b(?:worst|lowest|weakest|bottom|least|smallest)\b.*\b(?:best|highest|strongest|top|most|biggest)\b",
    re.I,
)
_GREW = re.compile(
    r"\bgr(?:ow\w*|ew)\b|\b(?:faster|fastest|slower|slowest|quicker|quickest)\b|\bincreas\w+|\brais\w+",
    re.I,
)
_NUMBERS = {
    w: n for n, w in enumerate("one two three four five six seven eight nine ten".split(), 1)
}


def _since_year(question: str) -> int | None:
    """The year a question counts from: "since 2022", "between 2021 and 2024", "from 2020"."""
    found = re.search(
        r"\b(?:since|from|after|starting(?:\s+in)?|between|versus|vs\.?|compared\s+(?:to|with))\s+(?:the\s+)?"
        r"(?:(?:end|start|beginning)\s+of\s+)?(?:fiscal\s+|fy\s?)?(20[012]\d)\b",
        question,
        re.I,
    ) or re.search(r"\b(?:in|during)\s+(20[012]\d)\b.*\b(?:since|after\s+that)\b", question, re.I)
    if found is None and (covid := _COVID.search(question)):
        return 2019 if covid["when"].lower() in ("before", "pre") else 2020
    return int(found.group(1)) if found else None


_COVID = re.compile(
    r"\b(?P<when>since|after|from|post|before|pre)[\s-]+(?:the\s+)?(?:start\s+of\s+)?(?:the\s+)?"
    r"(?:covid(?:-19)?|pandemic|coronavirus|lockdowns?)\b",
    re.I,
)
_FEW_YEARS = re.compile(
    r"\b(?:last|past|previous|recent)\s+(?:few|several|couple\s+of)\s+(?:fiscal\s+)?years\b"
    r"|\b(?:in|over)\s+(?:the\s+)?(?:recent\s+)?years\b|\brecent\s+years\b",
    re.I,
)


def _last_years(question: str) -> int | None:
    found = re.search(
        r"\b(?:last|past|previous)\s+(\d{1,2}|"
        + "|".join(_NUMBERS)
        + r")\s+(?:fiscal\s+|full\s+)?years?\b"
        r"|\b(\d{1,2}|" + "|".join(_NUMBERS) + r")\s+years?\s+ago\b",
        question,
        re.I,
    )
    if found is None:
        return 5 if _FEW_YEARS.search(question) else None
    said = (found.group(1) or found.group(2)).lower()
    count = _NUMBERS.get(said) or int(said)
    return count if 2 <= count <= 10 else None


# Figures as filed that a question can name, for when the planner left one out.
_NAMED: tuple[tuple[str, str], ...] = (
    ("goodwill", r"goodwill"),
    ("inventory", r"inventor(?:y|ies)|stockpiles?"),
    ("total_assets", r"total\s+assets"),
    ("free_cash_flow", r"free\s+cash\s+flows?(?!\s+yield)|\bfcf\b(?!\s+yield)"),
    ("buybacks", r"buy-?backs?|b(?:uy|uys|uying|ought)\s+back|repurchas\w+"),
    ("share_count", r"share\s+counts?|(?:number|amount)\s+of\s+shares|shares\s+outstanding|(?:fewer|more)\s+shares\b"),
    ("loan_losses", r"bad\s+(?:loans?|debts?)|(?:loan|credit)\s+loss(?:es)?|provisions?\s+for|provisions?\b(?=.*\bloans?\b)|loan\s+provisions?"),
    ("research_spending", r"r\s?&\s?d\b|research\s+(?:and|&)\s+development|research\s+(?:spend\w*|budget|costs?)|spen\w+\s+(?:\w+\s+){0,2}?(?:on|in)\s+research"),
    ("gross_margin", r"gross\s+(?:profit\s+)?margins?"),
    ("gross_profit", r"gross\s+profits?(?!\s+margin)"),
    ("net_margin", r"net\s+(?:profit\s+)?margins?"),
)  # fmt: skip
_A_MARGIN = re.compile(r"(?<!gross\s)(?<!net\s)(?:operating\s+|profit\s+)?\bmargins?\b", re.I)


_FULL_YEAR = re.compile(
    r"\b(?:last|this|past|previous|prior|full|fiscal|each|every|per|a)\s+(?:full\s+|fiscal\s+)?year\b(?!\s+(?:ago|earlier|before))"
    r"|\b(?:yearly|annual(?:ly)?)\b",
    re.I,
)
_WORRY = re.compile(
    r"\b(?:worr(?:y|ied|ying|isome|ies)|concern(?:ed|ing)?|alarm(?:ed|ing)?|scar(?:y|ed)|bad\s+sign)\b",
    re.I,
)
_TRADE = re.compile(r"\b(?:buy|sell|hold|invest|own|get\s+(?:in|out)|cut|trim)\w*\b", re.I)


def _worry_about_an_item(question: str) -> bool:
    """ "It has a lot of inventory. Should that worry me?" asks about the inventory."""
    items = [
        *(words for _, words in _NAMED),
        *(words for lookup, _, words in _FIGURES if lookup in ("history", "metrics")),
    ]
    named = any(re.search(rf"\b(?:{words})\b", question, re.I) for words in items)
    return named and _WORRY.search(question) is not None and not _TRADE.search(question)


_WHAT_IT_DOES = re.compile(
    r"\bwhat\s+(?:does|do)\s+.{1,40}?\s+(?:\w+\s+)?(?:do|make|sell)\b\s*(?:\?|for\s+(?:money|a\s+living)\b|$)"
    r"|\bwhat\s+(?:kind|sort|type)\s+of\s+(?:a\s+)?(?:company|business)\b|\bhow\s+(?:does|do)\s+.{1,40}?\s+make\s+money\b",
    re.I,
)
_BY_PART = re.compile(
    r"\b(?:los(?:e|es|ing|t)|mak(?:e|es|ing)|made|earn(?:s|ed|ing)?)\s+(?:\w+\s+)?money\s+(?:on|from|off|in|with|out\s+of)\b|"
    r"\b(?:which|what)\s+(?:part|side|half|business|unit|area|bit)s?\s+(?:of|is|are|makes?|loses?|grew|brings?|does)\b"
    r"|\b(?:segments?|divisions?|business\s+(?:lines?|units?)|breakdown|break\s+down|product\s+lines?|by\s+(?:product|region|country|geograph\w+))\b"
    r"|\b(?:share|percent(?:age)?|part|portion|proportion|fraction|how\s+much|%|most|majority|half)\s+of\s+(?!all\b)(?:[\w.&'’]+\s+){0,3}?(?:sales|revenues?|profits?|income|business|money)\s+(?:comes?|came|is|are|was|from|does|do|did)\b"
    r"|\b(?:makes?|made|earns?|gets?)\s+(?:(?:most|all|half|much)\s+of\s+)?(?:its|their|the)\s+money\b"
    r"|\bwhere\s+(?:does|do|did)\b.{0,40}\b(?:money|sales|revenues?|profits?)\s+come\s+from\b"
    r"|\b(?:sales|revenues?|profits?|money|income)\s+(?:comes?|came|coming)\s+from\b",
    re.I,
)


def figures_in(text: str) -> list[str]:
    """The filed figures (history.ITEMS) a piece of text names, at most three."""
    wanted = [i for i, words in _NAMED if re.search(rf"\b(?:{words})", text, re.I)]
    for lookup, items, words in _FIGURES:
        if lookup == "history" and re.search(rf"\b(?:{words})", text, re.I):
            wanted += items
    if _A_MARGIN.search(text):
        wanted.append("operating_margin")
    if re.search(r"\b(?:debt|borrowings?)\b", text, re.I):
        wanted.append("total_debt")
    return list(dict.fromkeys(wanted))[:3]


def add_named(plan: Plan, question: str) -> None:
    """The filed figures the question names, first, whatever the planner chose."""
    if plan.kind != "data" or not plan.ciks or len(plan.ciks) > SIX or _IN_FILINGS.search(question):
        return
    wanted = [i for i, words in _NAMED if re.search(rf"\b(?:{words})", question, re.I)]
    if _DEBT_PAID.search(question):
        wanted += ["debt_repaid", "total_debt"]
    over_time = plan.start or plan.last or _OVER_TIME.search(question)
    if _A_MARGIN.search(question) and (
        over_time or ("history" in plan.lookups and "operating_margin" not in plan.measures)
    ):
        wanted.append("operating_margin")
        if not re.search(r"\boperating\s+(?:income|profits?)\b", question, re.I):
            plan.items = [i for i in plan.items if i != "operating_income"]
    if "net_margin" in wanted and not re.search(r"\bnet\s+(?:income|profits?)\b", question, re.I):
        plan.items = [i for i in plan.items if i != "net_income"]
    if "free_cash_flow" in wanted:
        plan.items = [i for i in plan.items if i not in ("operating_cash_flow", "capital_spending")]
        if len(plan.ciks) > 1:  # "does it cover the dividend?" is said beside each
            plan.items = [i for i in plan.items if i != "dividends_paid"]
    if not wanted:
        return
    if {"buybacks", "share_count", "debt_repaid"} & set(wanted) and not re.search(
        r"\bquarter", question, re.I
    ):
        plan.by = "year"  # bought in lumps, so a quarter says little
    if "history" not in plan.lookups:
        plan.items = []
        plan.lookups = ["history", *plan.lookups][:MAX_LOOKUPS]
    plan.items = list(dict.fromkeys([*wanted, *plan.items]))[:5]


SIX = 6
_PAID = r"(?:repa(?:id|y\w*)|(?:paid|pay|pays|paying)\s+(?:\w+\s+){0,2}?(?:off|down|back))"
_DEBT_PAID = re.compile(
    rf"\b{_PAID}\b.{{0,40}}\b(?:debts?|borrowings?|loans)\b|\b(?:debts?|borrowings?|loans)\b.{{0,40}}\b{_PAID}\b",
    re.I,
)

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
     r"(?<!losing\s)(?<!lose\s)(?<!loses\s)(?<!burning\s)(?<!making\s)cash(?:\s+(?:balances?|piles?|holdings?|reserves?|position|on\s+hand|and\s+(?:cash\s+equivalents|investments)))?"),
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
    r"|ris(?:e|en|ing)|rose|fall\w*|fell|trend\w*|paid\s+(?:down|off|back)|pay(?:ing)?\s+(?:down|off|back)|repa(?:id|y\w*)"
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
    if re.search(
        r"(?<!losing\s)(?<!lose\s)(?<!loses\s)(?<!burning\s)(?<!making\s)\bcash\b(?!\s*(?:flows?|from|returns?|dividends?|generat\w+))",
        question,
        re.I,
    ):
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
