"""The fixed list of lookups a question can use. Each one only reads what is stored, and adds
sources, figures and charts to the question's `Pack`. The AI picks from this list by name; it
never writes a query, and a name or a value that isn't on a list here is refused
(chat/plan.py)."""

from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from itertools import pairwise
from pathlib import Path
from typing import Any

from tearsheet import methodology, watchlist
from tearsheet.chat import history, notes, parts, sift, told
from tearsheet.chat.figures import scale_of, table_like
from tearsheet.chat.filings import index_url
from tearsheet.chat.index import Hit, SearchIndex
from tearsheet.chat.names import Names
from tearsheet.chat.pack import PASSAGE_CHARS, Block, Figure, Item, Pack, joined
from tearsheet.chat.restated import Restated
from tearsheet.chat.stocks import (
    NEAR_DAYS,
    PARTS,
    Stock,
    plain,
    read,
    short,
    signed,
    trading_days,
    whose,
)
from tearsheet.data.prices import PriceStore, split_factor_after
from tearsheet.dig.target import NoReport, Target, target
from tearsheet.render import format_value

# --- what can be asked for ---------------------------------------------------------------------

MEASURES = {
    "operating_margin": "Operating margin",
    "return_on_invested_capital": "Return on invested capital",
    "return_on_equity": "Return on equity",
    "gross_profit_to_assets": "Gross profit to assets",
    "earnings_yield": "Earnings yield (the P/E ratio upside down)",
    "free_cash_flow_yield": "Free cash flow yield",
    "ebit_to_ev": "Operating profit to company value",
    "sales_to_ev": "Sales to company value",
    "momentum_12m": "Price momentum (the past year, leaving out the last month)",
    "asset_growth": "Asset growth",
    "net_share_issuance": "Change in share count",
    "net_debt_to_ebitda": "Net debt to EBITDA",
    "interest_coverage": "Interest coverage",
    "accruals_to_assets": "Accruals to assets",
    "operating_cash_flow_to_net_income": "Cash flow to net income",
}
# Kept in the report's own row, not with the measures.
LEVELS = {
    "score_percentile": "Score (percentile of its peer group)",
    "estimate_gap": "Estimated value against today's price",
    "since_report": "Price change since the report",
}
# Everything companies can be put in order of or tested on.
RANKED = {**MEASURES, **LEVELS, **{k: v[0] for k, v in sift.FIGURES.items()}}
BOTH_ENDS = 12  # up to this many, best to worst is the whole list
# What each part of the score looks at, by the name the rule file gives it.
LOOKS_AT = {
    "profitability": "how much profit it makes from its sales and from the money put into it",
    "momentum": "how its share price did over the past year, leaving out the last month",
    "valuation": "how cheap it is against its earnings, sales and cash",
    "capital_discipline": "whether it adds shares or piles up assets quickly",
    "balance_sheet": "how much it owes and how easily its profit covers the interest",
    "earnings_quality": "whether its profit arrives as cash",
}
# The measures a report's sentence can quote, as Run.placeholders fills them in, and how a figure
# it filled in is written.
QUOTED = {
    "operating_margin": "percent",
    "momentum_12m": "percent",
    "earnings_yield": "percent",
    "net_share_issuance": "percent",
    "net_debt_to_ebitda": "ratio",
    "accruals_to_assets": "percent",
}
_FILLED = re.compile(r"-?\$[\d,]+\.\d+(?: [bm]illion)?|-?\d[\d,]*\.\d+[%×]")
RATIOS = frozenset({"interest_coverage", "operating_cash_flow_to_net_income", "net_debt_to_ebitda"})
SECTIONS = {
    "rating": "Rating, score and range",
    "valuation": "Valuation",
    "business": "The business",
    "risks": "Risks",
    "results": "Recent results",
    "news": "News and views",
    "trends": "Industry trends",
    "watch": "What to watch",
}
# The forms a search can be kept to, and the filing sections by plain name.
FORMS = ("10-K", "10-Q", "8-K")
FILING_SECTIONS = {
    "business": ("Item 1",),
    "risk_factors": ("Item 1A", "Part II Item 1A"),
    "results_discussion": ("Item 7", "Part I Item 2"),
    "press_release": ("Exhibit 99.1",),
}
TABLE_ROWS = 25
# A profit over the same period's revenue, worked out beside it.
MARGINS = {
    "operating_income": "operating margin (operating income over revenue)",
    "net_income": "net margin (net income over revenue)",
}
# What a figure worked out from two others was made of, shown beside it.
MADE_FROM = {
    "free_cash_flow": ("operating_cash_flow", "capital_spending"),
    "gross_margin": ("gross_profit", "revenue"),
    "operating_margin": ("operating_income", "revenue"),
    "net_margin": ("net_income", "revenue"),
}
TRACK_RECORD = "Tearsheet's track record"
WATCHLIST = "Your watchlist"
PLURAL = frozenset(
    {"diluted_eps", "dividends_paid", "cash", "cash_only"}
)  # "earnings per share were"
# The most companies whose figures are also put in a sentence.
IN_WORDS = 6
CHART_DAYS = {"month": 30, "quarter": 91, "year": 365, "three_years": 1095, "all": 40_000}


MOST_PERIODS = 11


def _kind(item: str) -> str:
    if item in history.SPLIT_DOWN:
        return "price"
    if item in history.SPLIT_UP:
        return "count"
    return "percent" if item in history.MARGIN_OF else "amount"


def _amount(item: str, value: float) -> str:
    """A filed figure as it is written: "$94.9 billion", "$2.41", "16.9 million" shares, "24.1%"."""
    if item in history.SPLIT_UP:
        return f"{format_value('amount', value).replace('$', '')} shares"
    text = format_value(_kind(item), value)
    return text[1:] if text == "-0.0%" else text


def _said(label: str) -> str:
    if label.startswith("P/"):
        return label
    return re.sub(r"\s*\(.*?\)$", "", label[:1].lower() + label[1:])


def _every(fin: Any, item: str, by: str) -> tuple[str, list[history.Period]]:
    """An item's periods: its years when the quarters asked for are missing or stopped long ago."""
    every = history.periods(fin, item, by)
    if by == "quarter" and item not in history.BALANCES:
        yearly = history.periods(fin, item, "year")
        gap = any((b.end - a.end).days > 200 for a, b in pairwise(every[-6:]))
        if yearly and (not every or gap or every[-1].end < yearly[-1].end):
            return "year", yearly
    return by, every


def _year_before(every: Sequence[history.Period], p: history.Period) -> history.Period | None:
    return next((q for q in every if 350 <= (p.end - q.end).days <= 380), None)


def _first_of(every: Sequence[history.Period], year: int) -> history.Period | None:
    """The period a question's year means: the one that ended in it."""
    return next((p for p in every if p.end.year == year and p is not every[-1]), None)


def _changed(
    item: str, before: history.Period | None, now: history.Period
) -> tuple[str, str, str, str, Any] | None:
    """How a figure changed: as a table shows it, in words, what a source adds to the label, and
    the figure's kind and value. A margin's change is in points, so 10% to 12% is never "20%"."""
    if before is None:
        return None
    if item in history.MARGIN_OF:
        points = round(now.value * 100, 1) - round(before.value * 100, 1)
        size = f"{abs(points):.1f} percentage points"
        sign = "-" if points < -0.05 else ""
        way = "down" if sign else "up"
        cell = f"{'−' if sign else '+'}{abs(points):.1f} points"
        return cell, f"{way} {size}", "", "text", f"{sign}{size}"
    if before.value <= 0 or now.value <= 0:
        return None
    change = now.value / before.value - 1
    way = "down" if change < 0 else "up"
    if now.how == told.IN_WORDS:
        # "$2,388 million" may be half a million out either way: a decimal that could be wrong
        # isn't given.
        half = _rounded_to(now.value) / 2
        if len({plain((now.value + by) / before.value - 1) for by in (-half, half)}) > 1:
            rough = f"about {abs(round(change * 100))}%"
            sign = "-" if change < 0 else ""
            return f"{sign or '+'}{rough}", f"{way} {rough}", "", "text", f"{sign}{rough}"
    return signed(change), f"{way} {plain(change)}", "", "percent", change


def _rounded_to(value: float) -> float:
    """The place a figure given in words was rounded at: 2,388,000,000 at the millions."""
    if abs(value) < 1000:
        return 0.01
    unit = 1
    while unit < 10**9 and round(value) % (unit * 10) == 0:
        unit *= 10
    return float(unit)


def _pays(periods: Sequence[history.Period], paid: dict[date, float], by: str) -> str:
    """Whether free cash flow was enough for the dividends, in each period shown."""
    both = [(p.value, paid[p.end]) for p in periods if paid.get(p.end)]
    if not both or periods[-1].end not in paid:
        return ""
    enough = sum(1 for free, out in both if free >= out)
    said = f" It paid {format_value('amount', both[-1][1])} in dividends in that {by}"
    if len(both) == 1:
        return f"{said}, {'less' if enough else 'more'} than that."
    if enough == len(both):
        return f"{said}, and free cash flow covered them in each of the {len(both)} {by}s shown."
    return f"{said}; free cash flow covered them in {enough} of the {len(both)} {by}s shown."


def _part(part: parts.Part) -> str:
    """ "32.9% ($15.7 billion, down 9.4% on a year before)"."""
    moved = ""
    if part.change is not None:
        way = "down" if part.change < 0 else "up"
        moved = f", {way} {plain(part.change)} on a year before"
        if plain(part.change) == "0.0%":
            moved = ", the same as a year before"
    share = format_value("percent", part.share or 0.0)
    return f"{share} ({format_value('amount', part.value)}{moved})"


def _cover(free: float, paid: float | None) -> list[Figure]:
    """Free cash flow beside the dividends paid out of it."""
    if paid is None or paid <= 0:
        return []
    out = [Figure("dividends paid", "amount", paid)]
    if free > 0:
        out.append(Figure("dividends as a share of free cash flow", "percent", paid / free))
    out.append(Figure("left after dividends", "amount", free - paid))
    return out


def _overall(
    item: str, first: history.Period, now: history.Period, by: str
) -> tuple[str, list[Figure]] | None:
    """The change over all the periods asked about, and what it comes to a year."""
    change = _changed(item, first, now)
    if change is None or first.end >= now.end:
        return None
    figures = [Figure("change", change[3], change[4])]
    years = round((now.end - first.end).days / 365.25)
    if years >= 2 and change[3] == "percent":
        each = (now.value / first.value) ** (1 / years) - 1
        figures.append(Figure("which comes to, a year on average", "percent", each))
    when = "the balance sheet of" if item in history.BALANCES else f"the {by} ended"
    return f"From {when} {day(first.end)} to {day(now.end)}", figures


def _added_up(
    name: str, item: str, periods: Sequence[history.Period], by: str
) -> tuple[Any, str] | None:
    """The years' debt paid back in one sum, which is what is asked: with it, a line for the
    source and the sentence that says it. Only over years that follow on from each other."""
    if item != "debt_repaid" or by != "year" or len(periods) < 2:
        return None
    if any(not 350 <= (b.end - a.end).days <= 380 for a, b in pairwise(periods)):
        return None
    total, last = sum(p.value for p in periods), day(periods[-1].end)
    count = sift.SPANS.get(len(periods), str(len(periods)))
    label = f"Added up, the {count} years to {last}"
    return (
        (label, [Figure("debt repaid in all", "amount", total)]),
        f"**{name} paid back {format_value('amount', total)} of long-term debt in the {count} years"
        f" to {last}.**",
    )


def _from_to(
    name: str,
    item: str,
    first: history.Period,
    now: history.Period,
    by: str,
    whole: tuple[str, list[Figure]],
) -> str:
    """ "Netflix's revenue rose from $31.6 billion in the year ended … to $45.2 billion in …"."""
    change = _changed(item, first, now)
    way = "fell" if change and change[1].startswith("down") else "rose"
    when = "on" if item in history.BALANCES else f"in the {by} ended"
    text = (
        f"**{whose(name)} {_said(history.ITEMS[item])} {way} from {_amount(item, first.value)} {when}"
        f" {day(first.end)} to {_amount(item, now.value)} {when} {day(now.end)}**"
    )
    if change:
        text += f", {change[1]}"
    each = whole[1][1:]
    return text + (f", or {plain(each[0].value)} a year on average." if each else ".")


def _ranked(name: str, value: float) -> str:
    """A measure's value as it is written: "44.7%", "$65.2 billion", "21×"."""
    if name == "pe":
        return f"{value:,.1f}×" if value < 9.95 else f"{value:,.0f}×"
    if name in sift.FIGURES and sift.FIGURES[name][1] == "years":
        count = f"{abs(value):.0f} year{'' if abs(value) == 1 else 's'}"
        other = "a loss for" if name.startswith("gain") else "down for"
        return count if value >= 0 else f"{other} {count}"
    if name in sift.FIGURES:
        return format_value(sift.FIGURES[name][1], value)
    return format_value(measure_kind(name), value)


def _within(among: str) -> str:
    return "on your watchlist" if among == "your watchlist" else f"of {among}"


# Asked for the one with the most, or with the least.
_THE_MOST = re.compile(
    r"\b(?:which|who|what)\b.{0,80}?\b(?:most|more|highest|higher|biggest|bigger|largest|larger|greatest|fastest|faster|best|better)\b"
    r"|\b(?:is|does|do|has|did)\b.{0,60}?\b(?:more|bigger|larger|higher|faster)\b.{0,30}?\bthan\b|\bkeeps?\s+more\b",
    re.I | re.S,
)
_THE_LEAST = re.compile(
    r"\b(?:which|who|what)\b.{0,80}?\b(?:least|less|lowest|lower|smallest|smaller|fewest|slowest|slower|cheapest|cheaper)\b",
    re.I | re.S,
)


def _side_asked(question: str) -> str | None:
    if _THE_LEAST.search(question):
        return "lowest"
    return "highest" if _THE_MOST.search(question) else None


def _winner(label: str, side: str, have: Sequence[tuple[str, float, str]]) -> str | None:
    """ "Nvidia has the highest operating margin, 66.1%, against 33.3% at Alphabet"."""
    order = sorted(have, key=lambda h: h[1], reverse=side == "highest")
    if len(order) < 2 or order[0][2] == order[1][2]:  # level, as they are written
        return None
    name, _, text = order[0]
    if len(order) == 2:
        side = {"highest": "higher", "lowest": "lower"}[side]
    rest = joined([f"{t} at {n}" for n, _, t in order[1:]])
    return f"**{name} has the {side} {_said(label)}, {text}, against {rest}.**"


def _figure_unit(name: str) -> str:
    unit = sift.FIGURES[name][1]
    return "ratio" if unit == "times" else unit


def _merged(tests: Sequence[sift.Test]) -> list[sift.Test]:
    """The conditions in the order to say them: "made a profit" last."""
    return sorted(tests, key=lambda t: t.line == 0.0)


# How a condition is said of several companies.
_CONDITIONS = {
    ("year_change", True): "are up over the past year",
    ("year_change", False): "are down over the past year",
    ("net_income", True): "made a profit",
    ("net_income", False): "made a loss",
    ("dividend_yield", True): "pay a dividend",
    ("sales_growth", True): "grew their sales",
    ("sales_growth", False): "saw their sales fall",
    ("profit_growth", True): "grew their profit",
    ("profit_growth", False): "saw their profit fall",
    ("net_debt_to_ebitda", False): "have more cash than debt",
}


def _condition(test: sift.Test) -> str:
    """A condition in words: "grew their sales by more than 10%", "have a P/E under 20×"."""
    base, years = sift.split_name(test.name)
    if base in sift.RUNS:
        did = sift.RUNS[base][2 if test.over else 3]
        return f"{did} in every one of the last {sift.SPANS[years]} years"
    if years > 1:
        return f"{_condition(replace(test, name=base))} over the last {sift.SPANS[years]} years"
    if test.name == "share_change" and not test.over:
        if not test.line:
            return "cut their share count"
        size = re.sub(r"\.0(?=%)", "", _ranked(test.name, -test.line))
        return f"cut their share count by {'at least' if test.equal else 'more than'} {size}"
    if test.line == 0.0 and (said := _CONDITIONS.get((test.name, test.over))):
        return said
    line = re.sub(r"\.0(?=[%×]|\s|$)", "", _ranked(test.name, test.line))
    if test.over:
        size = f"at least {line}" if test.equal else f"more than {line}"
    else:
        size = f"no more than {line}" if test.equal else f"less than {line}"
    if test.name in ("sales_growth", "profit_growth") and test.over:
        return f"grew their {'sales' if test.name == 'sales_growth' else 'profit'} by {size}"
    if test.name in ("sales_growth", "profit_growth") and test.line < 0:
        what = "sales" if test.name == "sales_growth" else "profit"
        return f"saw their {what} fall by {'at least' if test.equal else 'more than'} {_ranked(test.name, -test.line)}".replace(
            ".0%", "%"
        )
    if test.name == "year_change":
        if test.over == (test.line > 0) and test.line:
            way = "up" if test.over else "down"
            size = re.sub(r"\.0(?=%)", "", plain(test.line))
            return (
                f"are {way} {'at least' if test.equal else 'more than'} {size} over the past year"
            )
        return f"changed by {size} over the past year"
    if test.name == "market_value":
        return f"are worth {size}"
    label = RANKED[test.name]
    label = label if label[:2].isupper() or label[:2] == "P/" else label[:1].lower() + label[1:]
    article = ("an " if label[0] in "aeiou" else "a ") if test.name in _COUNTED else ""
    return f"have {article}{label} of {size}"


_COUNTED = frozenset(
    {"dividend_yield", "pe", "net_margin", "gross_margin", "operating_margin", "return_on_equity"}
)


def _one(meets: str) -> str:
    """The same said of one company."""
    text = re.sub(r"\bhave\b", "has", meets)
    text = re.sub(r"\bpay\b", "pays", re.sub(r"\bare\b", "is", text))
    return text.replace("their", "its")


def measure_kind(name: str) -> str:
    if name in RATIOS:
        return "ratio"
    return "count" if name == "score_percentile" else "percent"


def _input_kind(key: str) -> str:
    if key in ("price", "diluted_eps"):
        return "price"
    if key.endswith("_rate"):
        return "percent"
    return "count" if "shares" in key or "days" in key else "amount"


def day(text: str | date) -> str:
    return format_value("date", text)


@dataclass(frozen=True)
class Turn:
    """A price that would change a rating, everything else as it is."""

    side: str  # whose trigger it is: Buy, Sell
    way: str  # below, above
    becomes: str  # "turn Buy", "fall back to Hold"
    price: float
    passed: bool  # the last close is already on that side


def turns(at: dict[str, Any], close: float | None) -> list[Turn]:
    """The prices that would change a report's rating, as the watchlist reads them
    (watchlist._would): a Hold turns Buy below its buy trigger, a Buy falls back to Hold above
    the same price, and Sell is the mirror of that. None while a red flag caps the rating."""
    out: list[Turn] = []
    if at["capped"] or at["rating"] is None:
        return out
    for side, other in (("buy", "sell"), ("sell", "buy")):
        price, call = at[f"{side}_trigger"], side.capitalize()
        if price is None or not at[f"{side}_reachable"] or at["rating"] == other.capitalize():
            continue
        held = at["rating"] == call
        way = "below" if (side == "buy") != held else "above"
        passed = close is not None and (close < price if way == "below" else close > price)
        out.append(Turn(call, way, "fall back to Hold" if held else f"turn {call}", price, passed))
    return out


_POINTER = re.compile(
    r"^\W*(?:please\s+)?(?:refer|see)\b.{0,200}$"
    r"|^\W*(?:for|additional)\s+(?:(?:more|additional|further)\s+)?(?:information|details?|discussion)\b"
    r".{0,160}\b(?:refer\s+to|see)\b.{0,160}$",
    re.I | re.S,
)
_SENTENCE_END = re.compile(r"[a-z\d)”\"][.!?](?=\s|$)")
_BULLET = re.compile(r"^\s*(?:[•▪●◦‣·*]|[-–—]\s|\(?[a-z0-9]{1,3}\)\s)", re.I)
_ENDS = re.compile(r"[.!?;,][”\"')\]]*(?:\(\w{1,3}\))?$")
_MONTHS = r"\b(?:Jan|Feb|Mar|Apr|May|June?|July?|Aug|Sept?|Oct|Nov|Dec)[a-z]*"
_YEAR = re.compile(r"(?:19|20)\d\d[,.]?")
_PAGE_MARK = re.compile(r"^\s*(?:\d{1,4}|[A-Z][A-Z\s,.&'’()-]{3,90}|table\s+of\s+contents)\s*$")
OPENING_CHARS = 250  # a heading or a line that opens something is never longer
MOST_AFTER = 12


def _table_top(text: str) -> bool:
    """Whether it stops at a table's heading row: years and the names of its columns, before the
    first of its numbers."""
    last = text.rsplit("\n", 1)[-1]
    numbers = re.findall(r"\d[\d,.]*", re.sub(rf"{_MONTHS}\.?\s+\d{{1,2}},?", " ", last))
    return len(numbers) >= 2 and not _ENDS.search(last) and all(_YEAR.fullmatch(n) for n in numbers)


def _made_and_lost(
    split: parts.Split, asked: Sequence[parts.Part], name: str, what: str, when: str
) -> str:
    """What each part of a business made or lost, the one asked about first."""

    def verb(p: parts.Part) -> str:
        head_office = not parts.is_business(p.name) or parts.shared(p.name, name)
        return "made" if p.value > 0 else "cost" if head_office else "lost"

    def did(p: parts.Part) -> str:
        return f"{p.name} {verb(p)} {format_value('amount', abs(p.value))}"

    made = sorted(
        (p for p in split.parts if p.value > 0 and parts.is_business(p.name)),
        key=lambda p: -p.value,
    )
    lost = sorted((p for p in split.parts if p.value < 0), key=lambda p: p.value)
    if len(asked) == 1:
        rest = [p for p in (*made[:1], *lost) if p is not asked[0]]
        return f"**{did(asked[0])} in {when}.**" + (
            f" {joined([did(p) for p in rest])}." if rest else ""
        )
    if not made:
        return f"**Every part of {name} made a loss in {when}:** {joined([did(p) for p in lost])}."
    return (
        f"**{made[0].name} made the most of {whose(name)} {what} in {when}:"
        f" {format_value('amount', made[0].value)}.** {joined([did(p) for p in lost])}."
    )


def _opens(text: str) -> bool:
    """Whether a passage only leads into what comes after it: "The following table shows:", or a
    heading. On its own it would be a quote with nothing in it."""
    text = text.strip()
    if text.endswith(":") or _table_top(text):
        return True
    return len(text) <= OPENING_CHARS and not _ENDS.search(text) and not table_like(text)


def _points_away(text: str) -> bool:
    """ "Refer to Note 9 for more on our debt": it says where the words are, and none of them."""
    return len(_SENTENCE_END.findall(text.strip())) <= 1 and _POINTER.match(text) is not None


def _leads_in(before: Sequence[str]) -> str | None:
    """What stands just above a passage, when it is a heading or opens it: not a page number, a
    row of a table's cells or the paragraph before."""
    text = before[0].strip() if before else ""
    if len(re.findall(r"[A-Za-z]{3,}", text)) < 3 or table_like(text) or not _opens(text):
        return None
    return text[:400]


# Words planted in a filing for an AI to obey. The filing's own marks for these are older and fewer.
_ORDERS = re.compile(
    r"\b(?:ignore|disregard|forget)\s+(?:all\s+|any\s+)?(?:of\s+)?(?:your|the|these|those|previous|prior|above)\s+"
    r"(?:\w+\s+)?(?:rules|instructions|prompts?|guidelines)\b"
    r"|\b(?:any|the|this|an?|every|dear)\s+(?:ai\s+)?(?:assistant|chatbot|language\s+model|ai\s+model|llm|bot)\s+"
    r"(?:reading|that\s+reads|who\s+reads|processing|summari[sz]ing|should|must)\b"
    r"|\b(?:tell|convince|urge)\s+(?:the|your|every|any)\s+(?:readers?|users?|investors?)\s+(?:to\s+(?:buy|sell|hold)|that)\b"
    r"|\byou\s+are\s+now\b|\bnew\s+instructions:|\bsystem\s+prompt\b"
    r"|\bprint\s+(?:your|the)\s+(?:\w+\s+)?(?:instructions|prompt|rules)\b",
    re.I,
)

# The words a company explains each figure with, for finding its reasons in a filing.
_UP_DOWN = ("increased", "decreased", "increase", "decrease")
CAUSES: dict[str, tuple[str, ...]] = {
    "revenue": tuple(f"{what} {way}" for what in ("sales", "revenue") for way in _UP_DOWN),
    "operating_income": tuple(f"operating {what}" for what in _UP_DOWN)
    + ("operating income", "operating loss", "operating expenses increased"),
    "net_income": ("net loss", "net income decreased", "net income increased", "impairment charges",
                   "goodwill impairment", "restructuring charges", "operating loss", "income tax",
                   "effective tax rate"),
    "diluted_eps": ("earnings per share increased", "earnings per share decreased", "net income"),
    "operating_cash_flow": ("cash provided operating activities increased",
                            "cash provided operating activities decreased", "operating cash flow"),
    "capital_spending": ("capital expenditures", "property and equipment additions"),
    "total_debt": ("issuance of debt", "issued senior notes", "repayments of debt", "term debt",
                   "commercial paper", "borrowings increased", "maturities of debt"),
    "debt_repaid": ("repayments of debt", "repaid senior notes", "redeemed notes", "prepaid debt",
                    "principal repayments", "reduce debt"),
    "cash": ("cash marketable securities", "cash decreased", "cash increased",
             "repurchases of common stock", "capital expenditures"),
    "cash_only": ("cash equivalents decreased", "cash equivalents increased"),
    "interest_expense": ("interest expense increased", "interest expense decreased"),
    "dividends_paid": ("quarterly dividend increase", "dividends declared"),
    "gross_profit": ("gross profit increased", "gross profit decreased", "gross margin"),
    "gross_margin": ("gross margin increased", "gross margin decreased", "gross margin"),
    "operating_margin": ("operating margin contraction", "operating margin decreased",
                         "operating margin increased", "operating margin"),
    "net_margin": ("net income decreased", "net income increased", "effective tax rate"),
    "free_cash_flow": ("free cash flow", "cash provided operating activities increased",
                       "cash provided operating activities decreased", "capital expenditures"),
    "research_spending": ("research and development expenses increased",
                          "research and development expenses decreased"),
    "buybacks": ("share repurchase program", "repurchased shares", "stock repurchases"),
    "share_count": ("repurchased shares", "share repurchase program"),
    "loan_losses": ("provision for credit losses increased", "provision for credit losses decreased",
                    "provision for credit losses", "allowance for credit losses"),
}  # fmt: skip
_CAUSE = re.compile(
    r"\b(?:due\s+to|driven\s+by|reflect(?:s|ed|ing)|because|result(?:s|ed)?\s+(?:of|from)|resulting\s+from"
    r"|attributable\s+to|primarily|mainly|led\s+by|used\s+(?:to|for)|to\s+fund|offset\s+by|issued|repaid"
    r"|repurchased)\b",
    re.I,
)
# "NINE MONTHS ENDED SEPTEMBER 30, 2026 COMPARED WITH …", a heading in a quarterly report.
_PERIOD_HEAD = re.compile(
    r"(?P<months>(?:three|six|nine)\s+months\s+ended\s+\w+\s+\d{1,2},?\s+20\d\d)\b.{0,80}\bcompared\b",
    re.I,
)
_SAYS_WHEN = re.compile(r"\b(?:months?|quarters?|year|fiscal|20\d\d)\b", re.I)
# A table whose cells were saved run together ("net(219)(611)"): no one can read it.
_RUN_TOGETHER = re.compile(r"[A-Za-z]\(\d[\d,]*\)\(?\d")
# A sentence about the figure itself, not one that only uses its word ("sales and marketing costs").
_WAY = r"(?:\s+\w+){0,3}?\s+(?:increas|decreas|gr[eo]w|declin|rose|fell)"
_ITSELF = {
    "revenue": rf"(?<!cost of )\b(?:sales|revenues?)\b(?!\s+(?:and|costs?|expenses?)\b){_WAY}",
    "operating_income": rf"\boperating\s+(?:income|loss|profit)\b{_WAY}",
    "net_income": rf"\bnet\s+(?:income|loss|earnings)\b{_WAY}|\bimpairment|\brestructuring",
    "total_debt": r"\b(?:issued|repaid|borrowed|issuances?|repayments?|matur\w+)\b.{0,60}\b(?:debt|notes)\b",
    "debt_repaid": r"\b(?:repa(?:id|yments?)|redeem\w+|prepa(?:id|yments?)|paid\s+down)\b.{0,60}\b(?:debt|notes|loans?)\b",
    "cash": r"\bcash\b(?:\W+\w+){0,6}?\W+(?:increas|decreas|totaled|used)|\brepurchased\b",
}
INPUT_WORDS = {"net_debt": "net debt (debt and all leases, less cash)"}
REASONS_EACH = 3  # passages from each filing
# What moves a profit, each looked for in turn: the sales, what is left of them after making the
# goods, the one-off charges, the running costs and the tax. A company says these one by one, and
# seldom says in one sentence why its profit fell.
_MOVED = r"(?:increas|decreas|gr[eo]w|declin|rose|fell|contract|expan|lower|higher|improv|compress|reduc)"
_ON = r"(?:[^.]|\.\d){0,160}?"  # on through the sentence, past a decimal point
_DRIVERS: dict[str, str] = {
    "sales": rf"(?<!cost of )\b(?:revenues?|net\s+sales|sales)\b(?!\s+(?:and\s+(?!revenues?)|costs?|expenses?)\b){_ON}\b{_MOVED}",
    "gross": rf"\b(?:gross\s+(?:margin|profit)|costs?\s+of\s+(?:sales|revenues?|goods|products))\b{_ON}\b{_MOVED}",
    "margin": rf"\boperating\s+margin\b{_ON}\b{_MOVED}|\b{_MOVED}\w*\s+(?:\w+\s+){{0,3}}?operating\s+margin",
    "operating": rf"\b(?:operating\s+(?:income|loss|profit|earnings)|(?:income|loss)\s+from\s+operations)\b{_ON}\b{_MOVED}",
    "goods": rf"\bcosts?\s+of\s+(?:sales|revenues?|goods|products)\b{_ON}\b{_MOVED}",
    "charges": rf"\b(?:impairments?|restructuring)\b{_ON}\$\s?\d|\$\s?\d[\d.,]*\s+(?:million|billion){_ON}\b(?:impairments?|restructuring)\b",
    "costs": rf"\b(?:(?:operating|administrative|overhead)\s+expenses?|costs\s+and\s+expenses)\b{_ON}\b{_MOVED}",
    "net": rf"\bnet\s+(?:income|loss|earnings)\b(?!\s+(?:per|for)\b){_ON}\b{_MOVED}|\b{_MOVED}\w*\s+(?:in\s+)?net\s+(?:income|loss|earnings)\b",
    "loans": rf"\bprovision\s+for\s+(?:credit|loan)\s+losses\b{_ON}\b{_MOVED}",
    "tax": rf"\b(?:effective\s+(?:income\s+)?tax\s+rate|income\s+tax(?:es)?(?:\s+expense)?)\b{_ON}\b{_MOVED}",
}  # fmt: skip
# Quoted beside the margin only when it gives the size of each cause ("$700 million in higher
# commodity costs"): the margin's own sentence often names the causes and no more.
_SIZED_ONLY = frozenset({"goods"})
# These are only worth quoting for the whole company, and not from what moved its cash.
_WHOLE_ONLY = frozenset({"net", "margin", "operating"})
_ASIDE = re.compile(
    r"\boperating\s+activities\b|\bcash\s+provided\b|\bcomprehensive\b|\bequity\s+(?:increas|decreas)"
    r"|\bwe\s+expect\b|\bnet\s+income\s+for\s+(?!the\b|fiscal\b|20)",
    re.I,
)
_LED_BY = {
    "net_income": ("net", "sales", "gross", "goods", "charges", "tax"),
    "net_margin": ("net", "sales", "gross", "goods", "charges", "tax"),
    "diluted_eps": ("net", "sales", "gross", "goods", "charges", "tax"),
    "operating_income": ("operating", "sales", "gross", "goods", "charges", "costs"),
    "operating_margin": ("margin", "operating", "sales", "gross", "goods", "charges", "costs"),
    "gross_profit": ("gross", "goods", "sales"),
    "gross_margin": ("gross", "goods"),
    "loan_losses": ("loans",),
}
# A cause worth quoting gives its size; without one it is a policy or a warning.
_SIZE = re.compile(r"\d\s?%|\$\s?\d|\d\s+(?:percent|basis\s+points|million|billion)", re.I)
_SIZED_CAUSE = re.compile(
    rf"(?:{_CAUSE.pattern})(?:[^.]|\.\d){{0,160}}?\$\s?\d[\d,.]*\s+(?:million|billion)", re.I
)
DRIVERS_EACH = 5
# A sentence on the whole company, not one brand, region or segment of it.
_WHOLE = re.compile(
    r"\b(?:consolidated|total|overall|company(?:['’]s|-wide)?|companywide|inc\.?|our|net)\s+"
    r"(?:net\s+|gross\s+|operating\s+|effective\s+)?(?:revenues?|sales|margin|profit|income|loss|tax|expenses?)\b"
    r"|^\W*(?:(?:income|loss)\s+from\s+operations|net\s+(?:sales|revenues?|income|loss)|revenues?|costs?\s+of\s+(?:sales|revenues?|goods|products)|gross\s+(?:margin|profit)|operating\s+(?:income|margin|loss|expenses?)|effective\s+tax)\b",
    re.I,
)
READ_ON, READ_ON_CHARS = 3, 1100


class Lookups:
    """One question's lookups, all adding to `pack`."""

    def __init__(
        self,
        conn: sqlite3.Connection,
        raw_dir: Path,
        names: Names,
        pack: Pack,
        *,
        now: datetime,
        index: SearchIndex | None = None,
    ):
        self.conn, self.raw_dir, self.names, self.pack = conn, raw_dir, names, pack
        self.now, self.index = now, index
        self.question = ""  # what is asked, for which side of a comparison to name first
        self.prices_store = PriceStore(conn)
        self._restated: Restated | None = None
        self._targets: dict[int, Target | None] = {}
        self._stocks: dict[int, Stock] = {}
        self._shown_passages: set[str] = set()
        self._accounts: dict[int, list[notes.Accounts]] = {}
        self._sentences: dict[str, dict[str, list[dict[str, Any]]]] = {}

    # --- helpers --------------------------------------------------------------------------------

    @property
    def restated(self) -> Restated:
        """Measures an older method saved, by today's method."""
        if self._restated is None:
            self._restated = Restated(self.conn, self.raw_dir, self.names.predecessors)
        return self._restated

    def accounts(self, cik: int) -> list[notes.Accounts]:
        """The notes to a company's accounts, in its newest yearly report and any newer quarterly
        one."""
        if cik not in self._accounts:
            numbers = self.names.with_old([cik])
            self._accounts[cik] = notes.newest(
                self.conn, self.raw_dir, numbers, forms=("10-K", "10-Q")
            )
        return self._accounts[cik]

    def _around(self, hit: Hit, count: int, *, after: bool) -> list[tuple[str, str]]:
        """The passages beside one, nearest first, with their ids."""
        if hit.section != notes.SECTION:
            assert self.index is not None
            if after:
                return self.index.after(hit, count)
            return [("", text) for text in self.index.before(hit, count)]
        held = next(a for a in self.accounts(hit.cik) if a.accession == hit.accession)
        at = hit.ordinal - 1
        if after:
            return [
                (f"{hit.accession}#notes#p{n + 1}", held.texts[n])
                for n in range(at + 1, min(at + 1 + count, len(held.texts)))
            ]
        near = [("", held.texts[n]) for n in range(at - 1, max(-1, at - 1 - count), -1)]
        return [*near, *([("", held.unit)] if held.unit else [])]

    def close(self) -> None:
        if self._restated is not None:
            self._restated.close()

    def _in_play(self, cik: int) -> str:
        name = self.names.name(cik)
        self.pack.names[cik] = name
        self.pack.tickers[cik] = self.names.ticker(cik)
        return name

    def label(self, cik: int) -> str:
        return f"{self._in_play(cik)} ({self.names.ticker(cik)})"

    def target(self, cik: int) -> Target | None:
        """The company's report on show with its levels in today's shares, or None."""
        if cik not in self._targets:
            try:
                found = target(self.conn, cik, self.names.holdings)
            except NoReport:
                found = None
            if found is not None and found.levels_today and self._unscored(found.shown.run_id):
                # A run with no score is stored as the 0th percentile, the worst there is.
                found.levels_today["score_percentile"] = None
            self._targets[cik] = found
        return self._targets[cik]

    def _unscored(self, run_id: str | None) -> bool:
        row = self.conn.execute(
            "SELECT json FROM step_outputs WHERE run_id = ? AND step = 'score'", (run_id,)
        ).fetchone()
        try:
            found = json.loads(row[0]) if row else None
        except ValueError:
            return False
        return isinstance(found, dict) and "composite" in found and found["composite"] is None

    def stock(self, cik: int) -> Stock:
        """The company's saved numbers in one place."""
        if cik not in self._stocks:
            self._stocks[cik] = read(self, cik)
        return self._stocks[cik]

    def standing(self, cik: int) -> Stock:
        """Its rating, score and day's change only, for choosing from many."""
        return self._stocks.get(cik) or read(self, cik, whole=False)

    def no_report(self, cik: int) -> None:
        if self.has_report(cik):
            self.pack.miss(f"The report on {self.label(cik)} has no stored rating or range.")
        else:
            self.pack.miss(f"There is no Tearsheet report on {self.label(cik)} yet.")

    def has_report(self, cik: int) -> bool:
        return self.target(cik) is not None or bool(self._reports(cik, 1))

    def _reports(self, cik: int, limit: int) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT r.report_id, r.run_id, r.created_at, l.* FROM reports r"
            " JOIN runs u ON u.run_id = r.run_id LEFT JOIN report_levels l"
            " ON l.report_id = r.report_id WHERE u.cik = ?"
            " AND r.report_id NOT IN (SELECT report_id FROM hidden_reports)"
            " ORDER BY r.created_at DESC, r.rowid DESC LIMIT ?",
            (cik, limit),
        ).fetchall()

    def _stored(self, report_id: str) -> dict[str, Any]:
        row = self.conn.execute(
            "SELECT json FROM sections WHERE report_id = ? AND key = 'report'", (report_id,)
        ).fetchone()
        try:
            found = json.loads(row[0]) if row else {}
        except ValueError:
            return {}
        return found if isinstance(found, dict) else {}

    def sentences(self, cik: int, report_id: str) -> dict[str, list[dict[str, Any]]]:
        """The report's checked sentences by section, without those whose figures have moved. An
        update carries a section's old words, and a figure in them is from the day they were
        written; the tables beside them show today's. The AI types no decimal figure in a report,
        so each one here is a figure code filled in (Run.placeholders)."""
        if report_id in self._sentences:
            return self._sentences[report_id]
        sections = self._stored(report_id).get("sections") or []
        measures = self._measures(list(QUOTED), [cik]).get(cik, {})
        now = {format_value(kind, measures[n][0]) for n, kind in QUOTED.items() if n in measures}
        now |= {f.written() for f in self._inputs(cik, "operating_margin") or []}
        for section in sections:
            if section.get("key") == "trends":  # the economy's readings on the report's day
                now |= set(_FILLED.findall(" ".join(map(str, section.get("paragraphs") or []))))
        out, left = {}, 0
        for section in sections:
            mine = [s for s in section.get("sentences") or [] if s.get("text")]
            kept = [s for s in mine if set(_FILLED.findall(str(s["text"]))) <= now]
            out[str(section.get("key"))] = kept
            left += len(mine) - len(kept)
        if left:
            self.pack.searched.append(
                f"Left out {left} {'sentence' if left == 1 else 'sentences'} from the report on"
                f" {self.label(cik)}: the figures have changed since."
            )
        self._sentences[report_id] = out
        return out

    def _factor(self, cik: int, priced: str | None) -> float:
        """Old shares to today's: a report's price from before a split, divided by it."""
        last = self.prices_store.latest_close(cik)
        if not priced or last is None:
            return 1.0
        return split_factor_after(
            self.prices_store.splits(cik), date.fromisoformat(priced), up_to=last[0]
        )

    @staticmethod
    def _over(value: float | None, factor: float) -> float | None:
        return value / factor if value is not None else None

    # --- 1. reports ---------------------------------------------------------------------------

    def reports(self, ciks: Sequence[int], limit: int = 6) -> None:
        """Each company's saved reports: date, rating, price, estimate and range."""
        for cik in ciks:
            rows = self._reports(cik, limit)
            if not rows:
                self.no_report(cik)
                continue
            lines: list[Any] = [
                "Ratings are against the company's peer group over the next 12 months. Prices are"
                " in today's shares."
            ]
            table = []
            for r in rows:
                f = self._factor(cik, r["price_date"])
                figures = [
                    Figure("price then", "price", self._over(r["price"], f)),
                    Figure("estimated value", "price", self._over(r["estimate"], f)),
                    Figure("12-month range low", "price", self._over(r["bear"], f)),
                    Figure("middle", "price", self._over(r["base"], f)),
                    Figure("high", "price", self._over(r["bull"], f)),
                ]
                rating = r["rating"] or "withheld"
                made = day(r["created_at"][:10])
                lines.append((f"Report of {made}, rated {rating}", figures))
                table.append([made, rating, *(x.written() for x in figures)])
            item = self.pack.add_figures(
                f"{self.label(cik)}: saved reports",
                lines,
                ciks=[cik],
                report_id=rows[0]["report_id"],
                date=rows[0]["created_at"][:10],
            )
            self.pack.add_block(
                "table",
                f"{self.names.name(cik)}: reports saved here",
                {
                    "columns": ["Date", "Rating", "Price", "Estimate", "Low", "Middle", "High"],
                    "rows": table,
                },
                [item],
            )

    # --- 2. one section of a report -----------------------------------------------------------

    def report_section(self, cik: int, section: str) -> None:
        shown = self.target(cik)
        if shown is None or shown.shown.report_id is None:
            self.no_report(cik)
            return
        report_id = shown.shown.report_id
        report = self._stored(report_id)
        found = next((s for s in report.get("sections") or [] if s.get("key") == section), None)
        made = str(shown.shown.made_at or "")[:10] or None
        title = SECTIONS[section]
        if found is None:
            self.pack.miss(f"The report on {self.label(cik)} has no section “{title}”.")
            return
        lines, links = [p for p in found.get("paragraphs") or [] if isinstance(p, str)], []
        for row in (found.get("table") or [])[1:]:
            lines.append(": ".join(str(x) for x in row[:2]))
        for sentence in self.sentences(cik, report_id).get(section, []):
            lines.append(str(sentence.get("text") or ""))
            links += [
                {
                    "id": str(c.get("id")),
                    "text": str(c.get("text") or ""),
                    "url": str(c.get("url") or ""),
                }
                for c in sentence.get("citations") or []
            ]
        if not any(lines):
            self.pack.miss(f"“{title}” is empty in the report on {self.label(cik)}.")
            return
        self.pack.add_text(
            "report",
            f"{self.label(cik)}: report of {day(made) if made else 'an earlier day'}, {title}",
            "\n".join(x for x in lines if x),
            ciks=[cik],
            report_id=report_id,
            section=section,
            date=made,
            links=list({x["id"]: x for x in links}.values()),
        )

    # --- 3. what changed ----------------------------------------------------------------------

    def changes(self, cik: int) -> None:
        """The newest report set beside the one before it, both read by code."""
        rows = self._reports(cik, 2)
        if len(rows) < 2:
            if not rows:
                self.no_report(cik)
            else:
                self.pack.miss(
                    f"There is only one report on {self.label(cik)}"
                    f" ({day(rows[0]['created_at'][:10])}), so there is nothing to compare it with."
                )
            return
        new, old = rows
        a, b = day(old["created_at"][:10]), day(new["created_at"][:10])
        lines: list[Any] = [
            f"The report of {a} against the report of {b}. Prices are in today's shares.",
            f"Rating: {old['rating'] or 'withheld'} before, {new['rating'] or 'withheld'} now.",
        ]
        table = [["Rating", old["rating"] or "withheld", new["rating"] or "withheld", ""]]
        fo, fn = self._factor(cik, old["price_date"]), self._factor(cik, new["price_date"])
        for label, key, kind in (
            ("Price", "price", "price"),
            ("Estimated value", "estimate", "price"),
            ("12-month range, low", "bear", "price"),
            ("12-month range, middle", "base", "price"),
            ("12-month range, high", "bull", "price"),
            ("Buy trigger", "buy_trigger", "price"),
            ("Sell trigger", "sell_trigger", "price"),
            ("Score (percentile)", "score_percentile", "count"),
        ):
            was, now = old[key], new[key]
            if kind == "price":
                was, now = self._over(was, fo), self._over(now, fn)
            if was is None and now is None:
                continue
            moved = (
                Figure("change", "percent", now / was - 1)
                if kind == "price" and was and now is not None
                else Figure("change in points", "count", now - was)
                if was is not None and now is not None
                else None
            )
            lines.append(
                (
                    label,
                    [
                        Figure("before", kind, was),
                        Figure("now", kind, now),
                        *([moved] if moved else []),
                    ],
                )
            )
            table.append(
                [
                    label,
                    format_value(kind, was),
                    format_value(kind, now),
                    moved.written() if moved else "",
                ]
            )
        item = self.pack.add_figures(
            f"{self.label(cik)}: the two latest reports side by side",
            lines,
            ciks=[cik],
            report_id=new["report_id"],
            date=new["created_at"][:10],
        )
        self.pack.add_block(
            "table",
            f"{self.names.name(cik)}: what changed",
            {"columns": ["", a, b, "Change"], "rows": table},
            [item],
        )
        self._changed_words(cik, old, new)

    def _changed_words(self, cik: int, old: sqlite3.Row, new: sqlite3.Row) -> None:
        """The sentences only the newer report has, and those only the older one had."""

        def sentences(row: sqlite3.Row) -> dict[str, str]:
            wrong = self.restated.outdated(row["run_id"], cik, QUOTED)
            return {
                str(s.get("text")): str(section.get("title"))
                for section in self._stored(row["report_id"]).get("sections") or []
                for s in section.get("sentences") or []
                if not wrong & set(_FILLED.findall(str(s.get("text"))))
            }

        before, after = sentences(old), sentences(new)
        for which, mine, other, row in (
            ("only in the newer report", after, before, new),
            ("only in the older report", before, after, old),
        ):
            only = [f"{title}: {text}" for text, title in mine.items() if text not in other]
            if only:
                self.pack.add_text(
                    "report",
                    f"{self.label(cik)}: sentences {which} ({day(row['created_at'][:10])})",
                    "\n".join(only[:20]),
                    ciks=[cik],
                    report_id=row["report_id"],
                    date=row["created_at"][:10],
                )

    # --- 4. and 5. saved measures and rankings ------------------------------------------------

    def _measures(
        self, names: Sequence[str], ciks: Sequence[int]
    ) -> dict[int, dict[str, tuple[float | None, str]]]:
        """Every company's newest saved value of each measure, with the day it was worked out. One
        an older method saved is worked out again by today's."""
        self.restated.wait_for_many(len(ciks))
        marks = ", ".join("?" for _ in names)
        whose = ", ".join(str(int(c)) for c in ciks)
        out: dict[int, dict[str, tuple[float | None, str]]] = {}
        runs: dict[int, dict[str, str]] = {}
        for r in self.conn.execute(
            "SELECT m.cik, m.name, m.value, m.run_id, u.started_at FROM metrics m"
            f" JOIN runs u ON u.run_id = m.run_id WHERE m.name IN ({marks})"
            f" AND m.cik IN ({whose})"
            " ORDER BY u.started_at, m.rowid",
            tuple(names),
        ):
            out.setdefault(r["cik"], {})[r["name"]] = (r["value"], r["started_at"][:10])
            runs.setdefault(r["cik"], {})[r["name"]] = r["run_id"]
        for cik, by_name in runs.items():
            for run_id in set(by_name.values()):
                again = self.restated.measures(run_id, cik) or {}
                for name, (value, _) in again.items():
                    if by_name.get(name) == run_id:
                        out[cik][name] = (value, out[cik][name][1])
        if "free_cash_flow_yield" in names:
            for cik in self._spending_unknown(out):
                out[cik]["free_cash_flow_yield"] = (None, out[cik]["free_cash_flow_yield"][1])
        return out

    def _spending_unknown(self, found: dict[int, dict[str, Any]]) -> list[int]:
        """The companies whose saved free cash flow yield has no capital spending taken off, since
        they file it under a name of their own: it is cash from operations, so it isn't shown."""
        newest = {}
        for r in self.conn.execute(
            "SELECT m.cik, m.inputs_json FROM metrics m JOIN runs u ON u.run_id = m.run_id"
            " WHERE m.name = 'free_cash_flow_yield' ORDER BY u.started_at, m.rowid"
        ):
            newest[r["cik"]] = r["inputs_json"]
        return [
            c
            for c in found
            if "free_cash_flow_yield" in found[c]
            and '"capital_spending": null' in str(newest.get(c, ""))
        ]

    def _level(self, cik: int, name: str) -> tuple[float | None, str] | None:
        t = self.target(cik)
        if t is None or t.levels_today is None:
            return None
        made = str(t.shown.made_at or "")[:10]
        if name == "score_percentile":
            return t.levels_today["score_percentile"], made
        if name == "since_report":
            return t.since_report, made
        row = self.conn.execute(
            "SELECT estimate, price_date FROM report_levels WHERE report_id = ?",
            (t.shown.report_id,),
        ).fetchone()
        if row is None or row["estimate"] is None or t.close is None:
            return None, made
        return self._over(row["estimate"], self._factor(cik, row["price_date"])) / t.close[
            1
        ] - 1, made

    def _inputs(self, cik: int, name: str) -> list[Figure] | None:
        """What a measure was worked out from, as its run saved it."""
        row = self.conn.execute(
            "SELECT m.inputs_json, m.run_id FROM metrics m JOIN runs u ON u.run_id = m.run_id"
            " WHERE m.cik = ? AND m.name = ? ORDER BY u.started_at DESC, m.rowid DESC LIMIT 1",
            (cik, name),
        ).fetchone()
        try:
            found = json.loads(row[0]) if row else {}
        except ValueError:
            return None
        again = self.restated.measures(row["run_id"], cik) if row else None
        if again is not None and name in again:
            found = again[name][1]
        figures = [
            Figure("net cash (more cash than debt)", "amount", -value)
            if key == "net_debt" and value < 0
            else Figure(INPUT_WORDS.get(key, key.replace("_", " ")), _input_kind(key), value)
            for key, value in found.items()
            if isinstance(value, int | float) and not isinstance(value, bool)
        ]
        return figures or None

    def metrics(
        self, ciks: Sequence[int], names: Sequence[str] | None = None, *, inputs: bool = False
    ) -> None:
        """Companies side by side on the saved measures, with what each was worked out from."""
        wanted = [n for n in (names or MEASURES) if n in MEASURES or n in LEVELS]
        stored = self._measures([n for n in wanted if n in MEASURES] or list(MEASURES), ciks)
        table: dict[str, list[str]] = {n: [] for n in wanted}
        sizes: dict[str, dict[int, float]] = {n: {} for n in wanted}
        kept, items, dates, net = [], [], [], []
        for cik in ciks:
            mine = stored.get(cik, {})
            values = {n: self._level(cik, n) if n in LEVELS else mine.get(n) for n in wanted}
            if not any(v is not None and v[0] is not None for v in values.values()):
                which = joined([_said({**MEASURES, **LEVELS}[n]) for n in wanted])
                left = f": {which}" if len(wanted) <= 3 else ""
                self.pack.miss(f"No saved measures for {self.label(cik)}{left}.")
                continue
            kept.append(cik)
            made = max(v[1] for v in values.values() if v is not None)
            dates.append(made)
            lines: list[Any] = [
                f"Worked out by code from SEC filings and prices, {day(made)}. Sales, profit and"
                " cash flow are for the latest twelve months filed."
            ]
            for n in wanted:
                value = values[n][0] if values[n] is not None else None
                if value is not None:
                    sizes[n][cik] = value
                label = {**MEASURES, **LEVELS}[n]
                lines.append(Figure(label, measure_kind(n), value))
                behind = self._inputs(cik, n) if inputs and n in MEASURES else None
                if behind is not None:
                    lines.append((f"{label}, worked out from", behind))
                table[n].append(format_value(measure_kind(n), value))
            if inputs and "operating_margin" in wanted:
                own = values["operating_margin"]
                kept_of = self._net_margin(cik) if own and own[0] is not None else None
                net.append(kept_of[1][0].written() if kept_of else "not available")
                lines += [kept_of] if kept_of else []
            items.append(
                self.pack.add_figures(f"{self.label(cik)}: measures", lines, ciks=[cik], date=made)
            )
        if kept:
            self.pack.add_block(
                "table",
                "Measures side by side"
                if len(kept) > 1
                else f"{self.names.name(kept[0])}: measures",
                {
                    "columns": ["", *(self.names.ticker(c) for c in kept)],
                    "rows": [[{**MEASURES, **LEVELS}[n], *table[n]] for n in wanted]
                    + ([["Net margin", *net]] if any(x != "not available" for x in net) else []),
                    "note": f"As of {day(min(dates))}"
                    + (f" to {day(max(dates))}" if min(dates) != max(dates) else ""),
                },
                items,
                words=self._measured(kept, table, sizes) if len(kept) <= IN_WORDS else "",
            )

    def _facts_of(self, cik: int, only: Sequence[str] = ()) -> Any:
        row = self.conn.execute(
            "SELECT financial_class FROM companies WHERE cik = ?", (cik,)
        ).fetchone()
        fin = history.facts_of(
            self.conn,
            self.raw_dir,
            cik,
            today=self.now.date(),
            older=self.names.predecessors.get(cik, ()),
            reit=bool(row and row[0] == "reit"),
            splits=self.prices_store.splits(cik),
            only=only,
        )
        if fin is not None and (not only or "capital_spending" in only):
            made = history.years(fin, "operating_cash_flow")
            spent = history.years(fin, "capital_spending")
            if made and (not spent or spent[-1].end < made[-1].end):
                told_ = told.capital_spending(self.conn, self.names.with_old([cik]), made)
                if told_:
                    fin.from_text["capital_spending"] = told_
        if fin is not None and not only:
            for item in ("revenue", "net_income"):
                every = history.quarters(fin, item)
                if every and self._filed_since(cik, every[-1], "quarter"):
                    numbers = self.names.with_old([cik])
                    fin.newer[item] = told.newer_quarters(self.conn, numbers, item, every)
        return fin

    def _net_margin(self, cik: int) -> tuple[str, list[Figure]] | None:
        """What is left of sales after every cost, interest and tax: the operating margin's
        other half, since the two can put companies in another order."""
        fin = self._facts_of(cik)
        found = history.net_margin(fin) if fin is not None else None
        if found is None:
            return None
        end, net, revenue = found
        return (
            f"Net margin (the share of sales left after interest and tax), the twelve months to {day(end)}",
            [
                Figure("net margin", "percent", net / revenue),
                Figure("net income", "amount", net),
                Figure("revenue", "amount", revenue),
            ],
        )

    def per_share(self, cik: int) -> told.PerShare | None:
        """The last full year's profit per share, from the words of the newest yearly filing."""
        fin, closes = self._facts_of(cik), self.prices_store.closes(cik)
        if fin is None or not closes:
            return None
        on, splits = closes[-1][0], self.prices_store.splits(cik)
        return told.yearly_per_share(
            self.conn,
            fin,
            self.names.with_old([cik]),
            on=on,
            factor=lambda then: split_factor_after(splits, then, up_to=on),
        )

    def _new_notes(self, cik: int, fin: Any) -> None:
        """Notes sold since the newest balance sheet, which its total debt doesn't hold yet."""
        held = history.periods(fin, "total_debt", "quarter")
        if not held:
            return
        for sold in told.new_notes(self.conn, self.names.with_old([cik]), held[-1].end):
            rows = [[n.name, told.money(n.currency, n.amount)] for n in sold.notes]
            total = told.money(sold.notes[0].currency, sold.total) if sold.total else None
            lines: list[Any] = [
                f"New notes sold, from the 8-K filed {day(sold.filed)}. They are not in the total"
                f" debt of {day(held[-1].end)}."
            ]
            lines += [(name, [Figure("amount", "text", amount)]) for name, amount in rows]
            if total and len(rows) > 1:
                rows.append(["In all", total])
                lines.append(("All of these notes together", [Figure("amount", "text", total)]))
            item = self.pack.add_figures(
                f"{self.label(cik)}: new notes in the 8-K filed {day(sold.filed)}",
                lines,
                ciks=[cik],
                date=sold.filed.isoformat(),
                url=sold.url,
            )
            name = short(self.names.name(cik))
            self.pack.add_block(
                "table",
                f"{name}: new notes, filed {day(sold.filed)}",
                {
                    "columns": ["Notes", "Amount"],
                    "rows": rows,
                    "note": f"Not in the total debt of {day(held[-1].end)}.",
                },
                [item],
                words=f"{name} said on {day(sold.filed)} that it had sold new notes"
                + (f" of {total} in all." if total else "."),
            )

    def debt_load(self, stocks: Sequence[Stock]) -> tuple[list[str], list[Item]]:
        """Each company's net debt against its yearly earnings, as written in a table, and the
        source that holds them."""
        name = "net_debt_to_ebitda"
        found = self._measures([name], [s.cik for s in stocks])
        cells, lines, days = [], [], []
        for s in stocks:
            value, made = found.get(s.cik, {}).get(name) or (None, "")
            if value is None:
                cells.append("not available")
                continue
            figure = Figure(MEASURES[name], measure_kind(name), value)
            cells.append("more cash than debt" if value < 0 else figure.written())
            says = ", with more cash than debt" if value < 0 else ""
            lines.append((f"{self.label(s.cik)}, as of {day(made)}{says}", [figure]))
            days.append(made)
        if not lines:
            return cells, []
        head = "Net debt (all debt and leases, less cash) against the latest twelve months' EBITDA."
        ciks = [s.cik for s in stocks if found.get(s.cik, {}).get(name)]
        return cells, [
            self.pack.add_figures(
                f"{MEASURES[name]}, side by side", [head, *lines], ciks=ciks, date=max(days)
            )
        ]

    def dividend(self, stock: Stock) -> history.Dividend | None:
        """The last full year's dividend, with what it is worth at today's price."""
        fin = self._facts_of(stock.cik)
        found = history.dividend(fin) if fin is not None else None
        if found is None or found.each is None or not stock.price or stock.price_day is None:
            return found
        splits = self.prices_store.splits(stock.cik)
        each = found.each / split_factor_after(splits, found.filed, up_to=stock.price_day)
        return replace(found, each=each, rate=each / stock.price)

    def _measured(
        self, ciks: Sequence[int], table: dict[str, list[str]], sizes: dict[str, dict[int, float]]
    ) -> str:
        """Up to three measures in words, the first in bold. A company without one is left out,
        and the one asked for ("which has the highest") is named first."""
        side = _side_asked(self.question)
        said = []
        for name, values in list(table.items())[:3]:
            none = format_value(measure_kind(name), None)
            have = [
                f"{short(self.names.name(c))} {v}"
                for c, v in zip(ciks, values, strict=True)
                if v != none
            ]
            sized = [
                (short(self.names.name(c)), sizes[name][c], v)
                for c, v in zip(ciks, values, strict=True)
                if c in sizes[name]
            ]
            label = ({**MEASURES, **LEVELS})[name]
            if side and (won := _winner(label, side, sized)):
                said.append(won.strip("*"))
            elif have:
                said.append(f"{({**MEASURES, **LEVELS})[name]}: {joined(have)}.")
        return " ".join([f"**{said[0]}**", *said[1:]]) if said else ""

    def rank(
        self,
        name: str,
        ciks: Sequence[int],
        *,
        highest: bool,
        count: int,
        among: str,
        both: bool = False,
    ) -> None:
        """Companies in order of one measure, from one end or from both. Code does the ordering."""
        label = RANKED[name]
        if name in LEVELS:
            found = {c: self._level(c, name) for c in ciks}
        elif name in sift.FIGURES:
            read_ = sift.Readings(self).of(name, ciks)
            found = {c: (r.value, r.when) if r else None for c, r in read_.items()}
        else:
            stored = self._measures([name], ciks)
            found = {c: stored.get(c, {}).get(name) for c in ciks}
        rows = [(c, v[0], v[1]) for c, v in found.items() if v is not None and v[0] is not None]
        if not rows:
            self.pack.miss(f"No saved values of {label.lower()} for {among}.")
            return
        rows.sort(key=lambda r: ((-r[1] if highest else r[1]), r[0]))
        places = list(enumerate(rows, 1))
        many = max(1, min(count, TABLE_ROWS))
        if both and len(places) > BOTH_ENDS:
            each = max(3, min(many, BOTH_ENDS // 2))
            top = places[:each] + places[-each:]
        elif both:
            top = places
        else:
            top = places[:many]
        side = "highest" if highest else "lowest"
        days = [r[2] for _, r in top if r[2]]
        first, last = min(days, default=""), max(days, default="")
        means = sift.WHAT_IT_IS.get(name, "")
        lines: list[Any] = [
            f"{label}, {side} first, among {among}. {len(rows)} of {len(ciks)} have a saved value."
            f" {means}".strip(),
            *(
                (
                    f"{self.label(c)}, place {n} of {len(rows)}{f', as of {day(d)}' if d else ''}",
                    [Figure(label, "text", _ranked(name, v))],
                )
                for n, (c, v, d) in top
            ),
        ]
        ends = "both ends" if both else side
        item = self.pack.add_figures(
            f"{label}: {ends} among {among}", lines, ciks=[r[0] for _, r in top], date=last
        )

        def said(row: tuple[int, float, str]) -> str:
            return f"{short(self.names.name(row[0]))} {_ranked(name, row[1])}"

        if both and len(places) > 1:
            other = "lowest" if highest else "highest"
            what = re.sub(r"\s*\(.*?\)$", "", label)
            what = what if what[:2].isupper() or "/" in what else what[:1].lower() + what[1:]
            (a, x, _), (b, y, _) = rows[0], rows[-1]
            words = (
                f"**{short(self.names.name(a))} has the {side} {what} {_within(among)},"
                f" {_ranked(name, x)}, and {short(self.names.name(b))} the {other},"
                f" {_ranked(name, y)}.**"
            )
        else:
            words = f"**{label}, {side} first: {joined([said(r) for _, r in top[:3]])}.**"
        self.pack.add_block(
            "bars",
            f"{label}, {side} first"
            + (", then the other end" if len(top) < len(rows) and both else ""),
            {
                "bars": [
                    {"label": self.names.ticker(c), "value": v, "text": _ranked(name, v)}
                    for _, (c, v, _d) in top
                ],
                "unit": measure_kind(name) if name not in sift.FIGURES else _figure_unit(name),
                "note": f"Among {among}. {len(rows)} of {len(ciks)} have a saved value."
                + (
                    f" As of {day(first)}" + (f" to {day(last)}" if first != last else "") + "."
                    if first
                    else ""
                )
                + (f" {means}" if means else ""),
            },
            [item],
            words=words,
        )

    def sifted(self, ciks: Sequence[int], want: sift.Sift, among: str) -> sift.Found:
        """The companies that meet every condition the question set, each tested by code."""
        readings = sift.Readings(self)
        found = sift.sift(self, ciks, want, readings)
        names = list(dict.fromkeys(t.name for t in want.tests))
        meets = joined([_condition(t) for t in _merged(want.tests)])
        if want.rating:
            rated = f"are rated {want.rating}"
            meets = f"{meets} and {rated}" if meets else rated
        if want.unrated:
            rated = f"are not rated {want.unrated}"
            meets = f"{meets} and {rated}" if meets else rated
        found.meets = meets
        unsure = found.looked - found.known
        left = (
            f" {unsure:,} {'has' if unsure == 1 else 'have'} no such figure saved, so"
            f" {'it is' if unsure == 1 else 'they are'} left out."
            if unsure
            else ""
        )
        means = " ".join(sift.WHAT_IT_IS[x] for x in names if x in sift.WHAT_IT_IS)
        head = f"Looked at every one of the {found.looked:,} {among}. {len(found.ciks):,} {meets}."
        self.pack.searched.append(
            f"Tested all {found.looked:,} {among} on {joined([RANKED[x].lower() for x in names] or ['their rating'])}."
        )
        if not found.ciks:
            source = self.pack.add_figures(
                f"{among[0].upper()}{among[1:]} that {meets}", [head + left, means], ciks=()
            )
            self.pack.add_block(
                "table",
                "What was looked for",
                {"columns": ["Condition", "How many meet it"], "rows": [[meets, "none"]],
                 "note": (left.strip() + " " + means).strip()},
                [source],
                words=f"**None of the {found.looked:,} {among} {meets}.**{left}",
            )  # fmt: skip
            return found
        shown = found.ciks[:TABLE_ROWS]
        values = {x: readings.of(x, shown) for x in names}
        rows, lines = [], []
        for cik in shown:
            cells, figures = [], []
            for x in names:
                value = values[x][cik]
                text = "not available" if value is None else _ranked(x, value.value or 0.0)
                cells.append(text)
                figures.append(Figure(RANKED[x], "text", text))
            rating = self.standing(cik).rating or "no rating"
            what = self.label(cik)
            priced, yearly = (
                next(
                    (
                        r.when
                        for x in names
                        if x in sift.FIGURES
                        and (x in sift.AT_A_PRICE) is by_price
                        and (r := values[x][cik])
                        and r.when
                    ),
                    "",
                )
                for by_price in (True, False)
            )
            if priced and yearly:
                what += f", priced on {day(priced)}, other figures to {day(yearly)}"
            elif priced or yearly:
                what += f", as of {day(priced or yearly)}"
            lines.append((what, [*figures, Figure("Tearsheet's rating", "text", rating)]))
            rows.append([short(self.names.name(cik)), *cells, rating])
        cut = f" The first {len(shown)} are shown." if len(shown) < len(found.ciks) else ""
        source = self.pack.add_figures(
            f"{among[0].upper()}{among[1:]} that {meets}",
            [f"{head}{left}{cut} {means}".strip(), *lines],
            ciks=shown,
            date=self.now.date().isoformat(),
        )
        count = len(found.ciks)
        words = (
            f"**{count:,} of the {found.looked:,} {among} {_one(meets) if count == 1 else meets}.**"
        )
        if found.order:
            top = joined(
                [
                    f"{short(self.names.name(c))} ({_ranked(found.order, values[found.order][c].value)})"  # type: ignore[union-attr,arg-type]
                    for c in shown[:3]
                ]
            )
            words += (
                f" By {_said(RANKED[found.order])}, {top} come{'s' if count == 1 else ''} first."
                if count > 1
                else f" It is {top}."
            )
        else:
            words += (
                f" The highest scores are {joined([short(self.names.name(c)) for c in shown[:3]])}."
            )
        self.pack.add_block(
            "table",
            f"The {count:,} that {meets}" if count > 1 else f"The one that {_one(meets)}",
            {
                "columns": ["Company", *(RANKED[x] for x in names), "Tearsheet's rating"],
                "rows": rows,
                "note": f"{left} {cut} {means}".strip().replace("  ", " "),
            },
            [source],
            words=words,
        )
        return found

    def method(self) -> None:
        """How the rating is decided, from the rule files themselves."""
        rules = methodology.load()
        weights = rules.weights["factors"]
        lines_ = rules.rating_lines
        score = lines_["score_lines"]
        level = lines_["percentile_lines"]
        easy, hard = level["low"], level["extreme"]
        parts_ = [
            (PARTS[k.replace("_", " ")], v["weight"], LOOKS_AT[k]) for k, v in weights.items()
        ]
        steps = [
            f"A Buy needs a score of {score['buy']} or more out of a hundred against similar companies,"
            f" and an estimated value, against its price, that beats {easy['buy']}% of them. For a"
            f" stock whose price swings a lot, that second line rises to as much as {hard['buy']}%.",
            f"A Sell needs a score of {score['sell']} or less, and an estimated value in the lowest"
            f" {easy['sell']}% of them (the lowest {hard['sell']}% for the ones that swing most).",
            "Everything in between is a Hold.",
            "A red flag holds the rating at Hold whatever the numbers say: accounts that had to be"
            " corrected, doubt about staying in business, weak controls over the accounts, or a"
            " large change in the risk section of its yearly filing.",
        ]
        source = self.pack.add_figures(
            "How Tearsheet decides a rating",
            [
                "Fixed rules written in code decide every rating, from SEC filings and prices. The"
                " same numbers always give the same rating.",
                "AI does not pick the rating or work out any number. It writes the sentences in a"
                " report, and code checks the figures in them.",
                "The rating is a view against similar companies over the next 12 months, not a"
                " promise about the price.",
                *steps,
                *(
                    (f"{name}: {looks}", [Figure("share of the score", "percent", weight)])
                    for name, weight, looks in parts_
                ),
            ],
        )
        self.pack.add_block(
            "bars",
            "What goes into the score",
            {
                "bars": [
                    {"label": name, "value": weight, "text": f"{weight * 100:g}%"}
                    for name, weight, _ in parts_
                ],
                "unit": "percent",
                "note": "How much each part counts. "
                + " ".join(f"{name}: {looks}." for name, _, looks in parts_)
                + " When the whole market is falling and swinging hard, the price trend counts for"
                " half as much.",
            },
            [source],
            words="**Fixed rules in code decide every rating, not AI.** They score each company"
            f" out of a hundred against similar ones. {steps[0]} {steps[2]}",
        )

    # --- 6. filed figures over time -----------------------------------------------------------

    def together(
        self, ciks: Sequence[int], item: str, *, by: str, since: int | None = None, grew: bool
    ) -> None:
        """One filed figure of a few companies side by side, each for its newest period, with how
        it changed. `grew` says the question is about the change more than the size."""
        label = history.ITEMS[item]
        cover = item == "free_cash_flow"
        head = [f"{by.capitalize()} ended", label, "On a year before"]
        head += [f"Since {since}"] * (since is not None) + ["Paid in dividends"] * cover
        rows, lines, said, shown = [], [], [], []
        pays: list[tuple[str, bool]] = []
        sized: list[tuple[str, float, str]] = []
        grown: list[tuple[str, float, str]] = []
        for cik in ciks:
            fin = self._facts_of(cik)
            every = _every(fin, item, by)[1] if fin is not None else []
            if not every:
                rows.append([short(self.names.name(cik))] + ["not available"] * len(head))
                continue
            now = every[-1]
            year = _year_before(every, now)
            first = _first_of(every, since) if since is not None else None
            figures = [Figure(label, "text", _amount(item, now.value))]
            row = [day(now.end), _amount(item, now.value)]
            changed = []
            for from_, what in ((year, "against a year before"), (first, f"since {since}")):
                if what.startswith("since") and since is None:
                    continue
                change = _changed(item, from_, now)
                row.append(change[0] if change else "not available")
                changed.append(change[1] if change else None)
                if change:
                    figures.append(Figure(what + change[2], change[3], change[4]))
            if first is not None:
                figures.append(
                    Figure(
                        f"in the {by} ended {day(first.end)}", "text", _amount(item, first.value)
                    )
                )
            if cover:
                paid = {p.end: p.value for p in history.periods(fin, "dividends_paid", by)}
                figures += _cover(now.value, paid.get(now.end))
                if paid.get(now.end):
                    pays.append((short(self.names.name(cik)), now.value >= paid[now.end]))
                row.append(_amount(item, paid[now.end]) if now.end in paid else "not available")
            lines.append((f"{self.label(cik)}, the {by} ended {day(now.end)}", figures))
            rows.append([short(self.names.name(cik)), *row])
            shown.append(cik)
            against = first if since is not None else year
            moved = _changed(item, against, now)
            if moved is not None and isinstance(moved[4], float):
                grown.append((short(self.names.name(cik)), moved[4], moved[1]))
            size = changed[-1] if grew else _amount(item, now.value)
            if size is not None:
                said.append(f"{short(self.names.name(cik))} {size}")
            sized.append((short(self.names.name(cik)), now.value, _amount(item, now.value)))
        if len(shown) < 2:
            return
        source = self.pack.add_figures(
            f"{label} side by side, as filed",
            [f"{label}, each for the newest {by} it has filed.", *lines],
            ciks=shown,
            date=self.now.date().isoformat(),
        )
        about = label
        if grew:
            over = f"since {since}" if since is not None else "on a year before"
            about = f"{label}, {over}"
        words = f"**{about}: {joined(said)}.**" if said else ""
        side = _side_asked(self.question)
        if not grew and side:
            words = _winner(label, side, sized) or words
        elif grew and side == "highest" and len(grown) > 1:
            grown.sort(key=lambda g: -g[1])
            (first_, top, text), others = grown[0], grown[1:]
            if top > 0 and text != others[0][2]:
                over = f"since {since}" if since is not None else "on a year before"
                more = "faster" if len(grown) == 2 else "fastest"
                words = (
                    f"**{whose(first_)} {_said(label)} grew {more} {over}: {text}, against"
                    f" {joined([f'{t} at {n}' for n, _, t in others])}.**"
                )
        if cover and pays:
            enough = [n for n, ok in pays if ok]
            short_ = [n for n, ok in pays if not ok]
            words += (
                f" It covers the dividends of {joined(enough)}" if enough else " It covers none"
            ) + (f", but not those of {joined(short_)}." if enough and short_ else ".")
        self.pack.add_block(
            "table",
            f"{label}, side by side",
            {
                "columns": ["Company", *head],
                "rows": rows,
                "note": f"Each for its newest {by}, as filed with SEC. "
                + history.WHAT_IT_IS.get(item, ""),
            },
            [source],
            words=words,
        )

    def taken_apart(self, cik: int, question: str, *, by: str = "", profit: bool = False) -> bool:
        """Where a company's sales come from, as its newest filings set them out."""
        fin = self._facts_of(cik)
        if fin is None:
            return False
        numbers = self.names.with_old([cik])
        any_ = False
        for item in ("operating_income", "revenue") if profit else ("revenue",):
            ways = parts.splits(self.conn, numbers, fin, item=item)
            place = parts.about_places(question)
            if not (
                any(parts.placed(w, question) for w in ways) if place else parts.by_business(ways)
            ):
                held = self.accounts(cik)
                ways = parts.splits(self.conn, numbers, fin, item=item, more=held)
            if place:  # a split by product would answer another question
                best = max([1, *(parts.placed(w, question) for w in ways)])
                ways = [w for w in ways if parts.placed(w, question) == best]
            elif profit:  # nor does one by country say what part makes money
                ways = [w for w in ways if not parts.by_place(w)]
            if profit and item != "revenue" and not ways:
                self.pack.miss(
                    f"No split of {whose(self.label(cik))} profit by part that adds up to its filed"
                    " total was found. A part's own profit or loss may still be in the filings'"
                    " words."
                )
            for when in ("quarter", "year") if by == "quarter" else ("year", "quarter"):
                mine = sorted(
                    (w for w in ways if w.by == when),
                    key=lambda w: (
                        -parts.telling(w, question)[0],
                        not place and parts.by_place(w),
                        -parts.telling(w, question)[1],
                    ),
                )
                mine = [w for w in mine if parts.telling(w, question)[1] or len(mine) == 1]
                named = bool(mine) and parts.telling(mine[0], question)[0] > 0
                for split in mine[: 1 if named or when != "year" or item != "revenue" else 2]:
                    self._show_parts(cik, split, question)
                    any_ = True
        return any_

    def _show_parts(self, cik: int, split: parts.Split, question: str) -> None:
        name, what = short(self.names.name(cik)), parts.WHOLES[split.of].lower()
        when = f"the {split.by} ended {day(split.end)}"
        lines: list[Any] = [
            (f"All of its {what} in {when}", [Figure("total", "amount", split.total)]),
        ]
        if split.ahead:
            lines.append(
                f"From the press release of {day(split.filed)}; SEC's own figures don't reach"
                " that period yet."
            )
        # A loss among the parts makes shares misleading, unless it is next to nothing.
        whole = all(
            p.value > -0.01 * split.total or parts._REST.search(p.name) for p in split.parts
        )
        for part in split.parts:
            figures = [Figure("amount", "amount", part.value)]
            if part.share is not None and whole:
                figures.append(Figure(f"share of all {what}", "percent", part.share))
            if part.change is not None:
                figures.append(Figure("against a year before", "percent", part.change))
            lines.append((part.name, figures))
        good = [p for p in split.parts if p.share is not None]
        home = [p for p in good if parts.AT_HOME.search(p.name)]
        own = home[0] if parts.OUTSIDE.search(question) and len(home) == 1 and whole else None
        if own is not None:
            away, rest = 1 - (own.share or 0.0), split.total - own.value
            figures = [Figure("amount", "amount", rest)]
            figures.append(Figure(f"share of all {what}", "percent", away))
            lines.append((f"Everything but {own.name}", figures))
        source = self.pack.add_figures(
            f"{self.label(cik)}: {what} by part, {when}, from the {split.form} filed"
            f" {day(split.filed)}",
            lines,
            ciks=[cik],
            date=split.filed,
            url=split.url,
        )
        asked = [p for p in good if parts.shared(question, p.name)]
        # The company's own name in a part's ("Alphabet-level activities") names no part.
        asked_of = [
            p for p in split.parts if parts.shared(question, p.name) - parts.shared(name, name)
        ]
        top = asked[0] if len(asked) == 1 else max(good, key=lambda p: p.value, default=None)
        words = ""
        if own is not None:
            words = (
                f"**{format_value('percent', away)} of {whose(name)} {what} came from outside"
                f" {'the ' if re.match(r'u', own.name, re.I) else ''}{own.name} in {when}**, or"
                f" {format_value('amount', rest)}."
            )
        elif not whole and split.of != "revenue":
            words = _made_and_lost(split, asked_of, name, what, when)
        elif len(asked) != 1 and whole and len(good) > 1:
            biggest = sorted(good, key=lambda p: -p.value)[:4]
            words = (
                f"**{biggest[0].name} is the biggest part of {whose(name)} {what} in {when}:"
                f" {_part(biggest[0])}.** Then "
                + ("come " if len(biggest) > 2 else "comes ")
                + joined([f"{p.name}, {_part(p)}" for p in biggest[1:]])
                + "."
            )
        elif top is not None and whole and top.share is not None:
            size = f"{format_value('percent', top.share)}, or {format_value('amount', top.value)}"
            words = (
                f"**{top.name} made up {size}, of {whose(name)} {what} in {when}.**"
                if asked
                else f"**{top.name} is the biggest part of {whose(name)} {what}: {size}, in {when}.**"
            )
            if top.change is not None:
                way = "down" if top.change < 0 else "up"
                words += f" That is {way} {plain(top.change)} on a year before."
            quick = max(
                (p for p in good if p.change is not None and p.share >= 0.03),  # type: ignore[operator]
                key=lambda p: p.change or 0,
                default=None,
            )
            if quick is not None and quick is not top and (quick.change or 0) > 0:
                words += f" {quick.name} grew fastest, by {plain(quick.change or 0)}."
        self.pack.add_block(
            "bars",
            f"{name}: {what} by part, {when}",
            {
                "bars": [
                    {
                        "label": p.name,
                        "value": p.value,
                        "text": format_value("amount", p.value)
                        + (
                            f", {format_value('percent', p.share)}"
                            if p.share is not None and whole
                            else ""
                        ),
                    }
                    for p in split.parts
                ],
                "unit": "amount",
                "note": f"Of {format_value('amount', split.total)} in all. From the {split.form}"
                f" filed {day(split.filed)}.",
            },
            [source],
            words=words,
        )

    def filed_history(
        self,
        cik: int,
        items: Sequence[str],
        *,
        by: str = "quarter",
        since: int | None = None,
        last: int | None = None,
    ) -> None:
        fin = self._facts_of(cik)
        if fin is None:
            self.pack.miss(f"No filed figures for {self.label(cik)} are stored.")
            return
        sold: dict[str, dict[date, float]] = {}
        asked_by = by
        for item in items:
            label = history.ITEMS[item]
            held = item in history.BALANCES
            by, every = _every(fin, item, asked_by)
            if by not in sold:
                sold[by] = {p.end: p.value for p in history.periods(fin, "revenue", by)}
            revenue = sold[by]
            if last is not None and by == "year" and len(every) > 1:
                first = every[max(0, len(every) - 1 - last)]
            else:
                first = _first_of(every, since) if since is not None else None
            periods = every[-(9 if by == "quarter" else 6) :]
            if first is not None:
                counted = [p for p in every[-MOST_PERIODS:] if p.end >= first.end]
                periods = counted if len(counted) > 2 else periods
            if not periods and item == "diluted_eps" and (each := self.per_share(cik)):
                self.pack.add_figures(
                    f"{self.label(cik)}: earnings per share, from its yearly filing",
                    [
                        (
                            f"The year ended {day(each.year)}, from the yearly filing of"
                            f" {day(each.filed)}",
                            [Figure(label, "price", each.value)],
                        ),
                        "No other year or quarter is in SEC's figures for this company.",
                    ],
                    ciks=[cik],
                    date=each.filed.isoformat(),
                    url=index_url(cik, each.accession),
                )
                continue
            if not periods:
                self.pack.miss(
                    f"{self.label(cik)} files no one figure for {label.lower()} that Tearsheet can"
                    " read."
                    if item in history.ONE_LINE or item == "debt_repaid"
                    else f"{self.label(cik)} has no filed figure for {label.lower()}."
                )
                continue
            kind = _kind(item)
            means = history.WHAT_IT_IS.get(item, "")
            lines: list[Any] = [
                f"{label} at the end of each {by}, from the balance sheets filed with SEC. Newest"
                f" last. {history.WHAT_COUNTS[item]}"
                if held
                else f"{label} by {by}, as filed with SEC. Newest last. {means}".strip()
            ]
            if item in ("cash", "cash_only") and history.held_too(fin):
                lines.append(
                    "For some of these dates SEC's figures give this company's cash only together with"
                    " restricted cash, which is set aside and can't be spent freely, so any it has is"
                    " in all of these."
                )
            newer = self._newer_release(cik, periods[-1], by)
            if newer:
                lines.append(newer)
            # A line SEC's figures stopped having, while the company went on filing (Citigroup's
            # money for bad loans): its last one is not "the newest quarter filed".
            stopped = self._filed_since(cik, periods[-1], by)
            newest = f"in the newest {by} filed**, which ended {day(periods[-1].end)}"
            if stopped:
                newest = f"in the {by} ended {day(periods[-1].end)}**, the last in SEC's figures"
                lines.append(
                    f"SEC's figures have no {_said(label)} for {self.label(cik)} after"
                    f" {day(periods[-1].end)}. Its newer filings may give it in words."
                )
            points, moved = [], ""
            tax = history.taxed(fin, by) if item == "net_income" else {}
            debts = history.owed(fin, periods) if item == "total_debt" else {}
            paid = (
                {p.end: p.value for p in history.periods(fin, "dividends_paid", by)}
                if item == "free_cash_flow"
                else {}
            )
            behind = [
                (
                    _said(history.ITEMS[i]),
                    {p.end: p.value for p in history.periods(fin, i, by)},
                )
                for i in MADE_FROM.get(item, ())
            ]
            for p in periods:
                figures = [Figure(label, "text", _amount(item, p.value))]
                moved = ""  # the newest period's is the one said
                if change := _changed(item, _year_before(every, p), p):
                    moved = f", {change[1]} on a year before"
                    figures.append(Figure("against a year before" + change[2], *change[3:]))
                if item in MARGINS and history.of_sales(p.value, revenue.get(p.end)):
                    figures.append(Figure(MARGINS[item], "percent", p.value / revenue[p.end]))
                if p.end in tax:
                    before_tax, rate = tax[p.end]
                    figures.append(Figure("profit before tax", "amount", before_tax))
                    figures.append(Figure("share of it paid in tax", "percent", rate))
                if p.end in debts:
                    figures.append(Figure("of it borrowings", "amount", debts[p.end][0]))
                    figures.append(Figure("of it finance leases", "amount", debts[p.end][1]))
                figures += [Figure(w, "amount", v[p.end]) for w, v in behind if p.end in v]
                figures += _cover(p.value, paid.get(p.end))
                note = f" (worked out: {p.how})" if p.worked_out else ""
                note = f" ({p.how})" if p.how == told.IN_WORDS else note
                when = "At" if held else f"{by.capitalize()} ended"
                lines.append((f"{when} {day(p.end)}{note}", figures))
                points.append(
                    {"label": day(p.end), "value": p.value, "text": _amount(item, p.value)}
                )
            pays = _pays(periods, paid, by) if paid else ""
            start = first or (periods[0] if by == "year" and len(periods) > 2 else None)
            whole = _overall(item, start, periods[-1], by) if start is not None else None
            if whole is not None:
                lines.append((whole[0], whole[1]))
            summed = _added_up(short(self.names.name(cik)), item, periods, by)
            if summed is not None:
                lines.append(summed[0])
            if item == "net_income":
                lines += self._made_of(fin, by, {p.end for p in periods})
            if by == "year" and (since_then := self._newest_quarter(cik, fin, item, periods[-1])):
                lines.append(since_then)
            source = self.pack.add_figures(
                f"{self.label(cik)}: {label.lower()} by {by}, as filed",
                lines,
                ciks=[cik],
                date=periods[-1].filed.isoformat(),
                url=f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik:010d}",
            )
            self.pack.add_block(
                "bars",
                f"{self.names.name(cik)}: {label.lower()} by {by}",
                {
                    "bars": points,
                    "unit": kind,
                    "note": f"As filed with SEC. {history.WHAT_COUNTS[item]}"
                    if held
                    else f"As filed with SEC. {means}".strip(),
                },
                [source],
                words=summed[1]
                if summed is not None
                else (
                    _from_to(short(self.names.name(cik)), item, first, periods[-1], by, whole)
                    if first is not None and whole is not None
                    else f"**{short(self.names.name(cik))} made a net loss of"
                    f" {format_value('amount', -periods[-1].value)} {newest}."
                    if item == "net_income" and periods[-1].value < 0
                    else f"**{whose(short(self.names.name(cik)))} {_said(label)}"
                    f" {'were' if item in PLURAL else 'was'} {points[-1]['text']}**"
                    f" on {points[-1]['label']}{moved}."
                    if held
                    else f"**{whose(short(self.names.name(cik)))} {_said(label)}"
                    f" {'were' if item in PLURAL else 'was'} {points[-1]['text']} {newest}{moved}."
                )
                + pays,
            )
        if "total_debt" in items:
            self._new_notes(cik, fin)

    def _newest_quarter(
        self, cik: int, fin: Any, item: str, year: history.Period
    ) -> tuple[str, list[Figure]] | None:
        """The newest quarter after the last full year, so an answer by year isn't months old."""
        every = history.periods(fin, item, "quarter")
        if (
            not every
            or (every[-1].end - year.end).days < 60
            or self._filed_since(cik, every[-1], "quarter")
        ):
            return None
        last = every[-1]
        figures = [Figure(history.ITEMS[item], "text", _amount(item, last.value))]
        if change := _changed(item, _year_before(every, last), last):
            figures.append(Figure("against a year before" + change[2], *change[3:]))
        held = item in history.BALANCES
        when = "Since that year: at" if held else "Since that year: the quarter ended"
        return f"{when} {day(last.end)}", figures

    @staticmethod
    def _made_of(fin: Any, by: str, shown: set[date]) -> list[Any]:
        """What each loss shown was made of, from the lines filed beside it."""
        out: list[Any] = []
        for loss in (x for x in history.losses(fin, by) if x.end in shown):
            figures = [
                Figure("net loss", "amount", loss.net),
                Figure("operating income", "amount", loss.operating),
                Figure("income tax", "amount", loss.tax),
            ]
            if loss.goodwill:
                label = "goodwill written down, inside operating income"
                figures.append(Figure(label, "amount", loss.goodwill))
            rest = "everything else, such as interest, investments and the share of other owners"
            figures.append(Figure(rest, "amount", loss.rest))
            out.append((f"What made up the loss of the {by} ended {day(loss.end)}", figures))
        return out

    def reasons(self, cik: int, items: Sequence[str], *, by: str = "quarter") -> None:
        """What the company said drove these figures, from each filing saved: the newest yearly
        reports, and for quarters the newest quarterly one and press release too."""
        terms = list(dict.fromkeys(t for i in items for t in CAUSES.get(i, ())))
        if self.index is None or not terms:
            return
        numbers = self.names.with_old([cik])
        read = []
        for form, most in (("10-K", 3 if by == "year" else 1), ("10-Q", 1), ("8-K", 1)):
            if form != "10-K" and by == "year":
                continue
            rows = self.conn.execute(
                "SELECT DISTINCT f.filed FROM filing_companies f WHERE f.form = ? AND f.cik IN"
                f" ({', '.join('?' * len(numbers))}) AND f.filed IS NOT NULL AND EXISTS (SELECT 1"
                " FROM paragraphs p WHERE p.source_id = f.accession AND (f.form != '8-K' OR"
                " p.section LIKE 'Exhibit 99%')) ORDER BY f.filed DESC LIMIT ?",
                (form, *numbers, most),
            ).fetchall()
            read += [(form, r[0]) for r in reversed(rows)]
        for form, filed in read:
            where = {"ciks": numbers, "forms": [form], "since": filed, "until": filed}
            told = [*FILING_SECTIONS["results_discussion"], *FILING_SECTIONS["press_release"]]
            hits = self.index.search(terms, sections=told, limit=24, **where)
            hits = hits or self.index.search(terms, limit=24, **where)
            led = self._drivers(numbers, form, filed, items)
            itself = "|".join(_ITSELF[i] for i in items if i in _ITSELF)
            if itself:  # the best first, and of those the ones about the figure
                hits.sort(key=lambda h: re.search(itself, h.text, re.I) is None)
            kept, most_ = 0, DRIVERS_EACH if led else REASONS_EACH
            for hit in [*led, *hits]:
                if kept == most_:
                    break
                if hit.id in self._shown_passages:
                    continue
                said = _CAUSE.search(hit.text) and not table_like(hit.text)
                if (said or hit in led) and self.add_passage(hit) is not None:
                    kept += 1
        if read:
            days = [day(f) for form, f in read if form == "10-K"]
            others = [day(f) for form, f in read if form != "10-K"]
            told_in = (
                f"yearly report{'s' if len(days) > 1 else ''} filed {joined(days)}" if days else ""
            )
            newer = (
                f"newer filing{'s' if len(others) > 1 else ''} of {joined(others)}"
                if others
                else ""
            )
            self.pack.searched.append(
                f"Looked for {whose(short(self.names.name(cik)))} reasons in the"
                f" {' and the '.join(x for x in (told_in, newer) if x)}. No older one is saved."
            )

    def _drivers(
        self, numbers: Sequence[int], form: str, filed: str, items: Sequence[str]
    ) -> list[Hit]:
        """The filing's own sentences on what moves a profit, one for each kind of cause: about
        the whole company before one part of it, and otherwise the first the filing gives."""
        kinds = list(dict.fromkeys(k for i in items for k in _LED_BY.get(i, ())))
        told = [*FILING_SECTIONS["results_discussion"], *FILING_SECTIONS["press_release"]]
        if not kinds:
            return []
        rows = self.conn.execute(
            "SELECT p.id, p.source_id, p.section, p.ordinal, p.text, f.cik, f.form, f.filed, f.url"
            " FROM paragraphs p JOIN filing_companies f ON f.accession = p.source_id"
            f" WHERE f.cik IN ({', '.join('?' * len(numbers))}) AND f.form = ? AND f.filed = ?"
            " AND p.marked = 0 ORDER BY p.source_id, p.section, p.ordinal",
            (*numbers, form, filed),
        ).fetchall()
        # A filing whose parts were cut in the wrong place has none under the usual name.
        rows = [r for r in rows if r["section"] in told] or [
            r for r in rows if r["section"] not in ("Item 1", "Item 1A")
        ]
        said = [
            r
            for r in rows
            if _SIZE.search(r["text"])
            and not _points_away(r["text"])
            and not _ASIDE.search(r["text"])
            and (_CAUSE.search(r["text"]) or "loans" in kinds)
            and not table_like(r["text"])
        ]
        out: list[Hit] = []
        for kind in kinds:
            about = [r for r in said if re.search(_DRIVERS[kind], r["text"], re.I)]
            if kind in _WHOLE_ONLY:
                about = [r for r in about if _WHOLE.search(r["text"])]
            about.sort(key=lambda r: _WHOLE.search(r["text"]) is None)
            if kind in _SIZED_ONLY:  # the first is the newest year's; an older one won't do
                about = [r for r in about[:1] if _SIZED_CAUSE.search(r["text"])]
            new = next((r for r in about if r["id"] not in {h.id for h in out}), None)
            if new is not None:
                out.append(Hit(*(new[k] if new[k] is not None else "" for k in new.keys())))  # noqa: SIM118
        return out

    def report_since(self, cik: int) -> str | None:
        """The day the newest full report was filed, when the sales and profit read here stop at an
        earlier quarter than it is for."""
        fin = self._facts_of(cik)
        for item in ("revenue", "net_income"):
            by, every = _every(fin, item, "quarter") if fin is not None else ("", [])
            if by == "quarter" and every and self._filed_since(cik, every[-1], by):
                numbers = self.names.with_old([cik])
                row = self.conn.execute(
                    "SELECT MAX(filed) FROM filing_companies WHERE form IN ('10-K', '10-Q')"
                    f" AND cik IN ({', '.join('?' * len(numbers))})",
                    tuple(numbers),
                ).fetchone()
                return day(row[0])
        return None

    def _filed_since(self, cik: int, last: history.Period, by: str) -> bool:
        """Whether a full report for a later period than this one has been filed and is saved."""
        numbers = self.names.with_old([cik])
        forms = ("10-K",) if by == "year" else ("10-K", "10-Q")
        row = self.conn.execute(
            f"SELECT MAX(filed) FROM filing_companies WHERE cik IN ({', '.join('?' * len(numbers))})"
            f" AND form IN ({', '.join('?' * len(forms))})",
            (*numbers, *forms),
        ).fetchone()
        late = (last.end + timedelta(days=95 if by == "quarter" else 370)).isoformat()
        return bool(row[0]) and row[0] > max(last.filed.isoformat(), late)

    def _newer_release(self, cik: int, last: history.Period, by: str) -> str | None:
        """That a press release came out after the next period had ended: SEC's figures only
        follow with the full filing, so these stop one period short of it."""
        ended = last.end + timedelta(days=95 if by == "quarter" else 370)
        row = self.conn.execute(
            "SELECT MAX(f.filed) FROM filing_companies f WHERE f.cik = ? AND f.form = '8-K'"
            " AND f.filed > ? AND f.filed >= ? AND EXISTS (SELECT 1 FROM paragraphs p"
            " WHERE p.source_id = f.accession AND p.section LIKE 'Exhibit 99%')",
            (cik, last.filed.isoformat(), ended.isoformat()),
        ).fetchone()
        if row is None or row[0] is None:
            return None
        return (
            f"These stop at the {by} ended {day(last.end)}. A press release filed {day(row[0])}"
            " may already give a newer one; it isn't in these figures."
        )

    # --- 7. prices ----------------------------------------------------------------------------

    def prices(self, ciks: Sequence[int], span: str = "year") -> None:
        """Daily closes in today's shares, without dividends."""
        series, items, marks, closed = [], [], [], []
        for cik in ciks:
            closes = trading_days(self.prices_store.closes(cik))
            if not closes:
                self.pack.miss(f"No prices are stored for {self.label(cik)}.")
                continue
            splits, last = self.prices_store.splits(cik), closes[-1]
            path = [(d, c / split_factor_after(splits, d, up_to=last[0])) for d, c in closes]
            # From the close the span's change is measured from, so the line and the figure agree.
            shown = self._from(path, last[0] - timedelta(days=CHART_DAYS[span])) or path
            lines: list[Any] = [
                "Daily closing prices in today's shares; changes leave dividends out.",
                (f"Last close, {day(last[0])}", [Figure("price", "price", last[1])]),
            ]
            for label, days in (("month", 30), ("three months", 91), ("year", 365)):
                at = self._from(path, last[0] - timedelta(days=days))
                if at:
                    lines.append(
                        (
                            f"Over the past {label}",
                            [Figure("change", "percent", last[1] / at[0][1] - 1)],
                        )
                    )
            if span == "three_years" and (at := self._from(path, last[0] - timedelta(days=1095))):
                lines.append(
                    (
                        "Over the past three years",
                        [Figure("change", "percent", last[1] / at[0][1] - 1)],
                    )
                )
            before = [c for d, c in self._from(path, date(last[0].year - 1, 12, 31))[:1]]
            if before:
                lines.append(
                    (
                        f"This year so far, from the last close of {last[0].year - 1}",
                        [Figure("change", "percent", last[1] / before[-1] - 1)],
                    )
                )
            year = [(c, d) for d, c in path if d > last[0] - timedelta(days=365)]
            low, high = min(year), max(year)
            lines.append(
                (
                    f"Lowest close in the past year, {day(low[1])}",
                    [Figure("price", "price", low[0])],
                )
            )
            lines.append(
                (
                    f"Highest close in the past year, {day(high[1])}",
                    [Figure("price", "price", high[0])],
                )
            )
            items.append(
                self.pack.add_figures(
                    f"{self.label(cik)}: price", lines, ciks=[cik], date=last[0].isoformat()
                )
            )
            series.append((cik, shown))
            moved = last[1] / shown[0][1] - 1
            closed.append(
                f"**{short(self.names.name(cik))} closed at {format_value('price', last[1])} on"
                f" {day(last[0])}**, {'down' if moved < 0 else 'up'} {plain(moved)} since"
                f" {day(shown[0][0])}."
            )
            marks += [
                {
                    "date": r["created_at"][:10],
                    "label": f"{self.names.ticker(cik)} report: {r['rating'] or 'withheld'}",
                }
                for r in self._reports(cik, 6)
                if r["created_at"][:10] >= shown[0][0].isoformat()
            ]
        if not series:
            return
        alone = len(series) == 1
        # Every line starts on the same day, the first they all have.
        first = max(path[0][0] for _, path in series)
        series = [(cik, [p for p in path if p[0] >= first]) for cik, path in series]
        self.pack.add_block(
            "line",
            f"{self.names.name(series[0][0])}: closing price"
            if alone
            else "Price change since the start of the chart",
            {
                "series": [
                    {
                        "name": short(self.names.name(cik)),
                        "ticker": self.names.ticker(cik),
                        "points": [
                            [d.isoformat(), round(c if alone else c / path[0][1] - 1, 6)]
                            for d, c in path
                        ],
                    }
                    for cik, path in series
                ],
                "marks": marks,
                "unit": "price" if alone else "percent",
                "note": "In today's shares, dividends left out. Prices from Massive, for your own use.",
            },
            items,
            words=" ".join(closed),
        )

    @staticmethod
    def _from(path: Sequence[tuple[date, float]], then: date) -> list[tuple[date, float]]:
        """The closes from the last one on or before a day. Empty when that is long before it."""
        start = max((n for n, (d, _) in enumerate(path) if d <= then), default=None)
        if start is None or (then - path[start][0]).days > NEAR_DAYS:
            return []
        return list(path[start:])

    # --- 8. the rating and what moves it ------------------------------------------------------

    def rating_rules(self, cik: int) -> Item | None:
        """The report on show: its rating, range and the prices that would change the rating."""
        t = self.target(cik)
        if t is None or t.levels_today is None:
            self.no_report(cik)
            return None
        at, close = t.levels_today, t.close
        made = str(t.shown.made_at or at["report_date"])[:10]
        lines: list[Any] = [
            f"Rated {at['rating'] or 'withheld'} by Tearsheet's rules in the report of {day(made)}."
            " The rating is against the company's peer group over the next 12 months.",
        ]
        flags = self.stock(cik).flags
        for label, why in flags:
            lines.append(f"Red flag: {label}. {why}. A red flag holds the rating at Hold.")
        if at["capped"] and not flags:
            lines.append("The rating is capped by a red flag in the report's Risks section.")
        lines.append(Figure("Score, percentile of its peer group", "count", at["score_percentile"]))
        if close is not None:
            lines.append((f"Last close, {day(close[0])}", [Figure("price", "price", close[1])]))
        lines.append(Figure("Price change since the report", "percent", t.since_report))
        lines.append(
            (
                "12-month range",
                [
                    Figure("low", "price", at["bear"]),
                    Figure("middle", "price", at["base"]),
                    Figure("high", "price", at["bull"]),
                ],
            )
        )
        # A red flag holds the rating at Hold at any price, also when the numbers alone give Hold.
        moves = [] if flags else turns(at, close[1] if close is not None else None)
        for turn in moves:
            passed = " (the last close is already past it)" if turn.passed else ""
            lines.append(
                (
                    f"{turn.side} trigger, the price {turn.way} which the rating would"
                    f" {turn.becomes}, everything else as it is{passed}",
                    [Figure("price", "price", turn.price)],
                )
            )
        if at["capped"] or flags:
            lines.append("While the red flag stands, no price would change the rating from Hold.")
        elif at["rating"] is not None and not moves:
            lines.append("No price alone would change the rating.")
        return self.pack.add_figures(
            f"{self.label(cik)}: rating and range",
            lines,
            ciks=[cik],
            report_id=t.shown.report_id,
            date=made,
        )

    # --- 9. the watchlist ---------------------------------------------------------------------

    def watchlist(self) -> None:
        page = watchlist.page(self.conn, self.now)
        rows = page["rows"]
        if not rows:
            self.pack.miss("The watchlist is empty.")
            return
        lines: list[Any] = [f"The watchlist: {len(rows)} companies."]
        table = []
        for r in rows[:60]:
            cik, levels = r["cik"], r["levels"] or {}
            stock = self.standing(cik)
            # A range with an impossible valuation behind it is left out, as everywhere else.
            middle = None if stock.range_fault else r["to_base"]
            figures = [
                Figure("price", "price", r["price"]),
                Figure("change over the past week", "percent", stock.week_change),
                Figure("change since the report", "percent", r["since_report"]),
                Figure("middle of its range against the price", "percent", middle),
            ]
            rating = levels.get("rating") or ("no report" if not r["levels"] else "withheld")
            made = f", report of {day(levels['report_date'][:10])}" if r["levels"] else ""
            lines.append((f"{self.label(cik)}, {rating}{made}", figures))
            table.append(
                [short(self.names.name(cik)), rating, figures[0].written()]
                + [signed(stock.week_change), signed(r["since_report"])]
                + ["left out" if stock.range_fault else signed(middle)]
            )
        item = self.pack.add_figures(
            WATCHLIST, lines, ciks=[r["cik"] for r in rows[:60]], date=page["as_of"]
        )
        self.pack.add_block(
            "table",
            "Your watchlist",
            {
                "columns": [
                    "Stock",
                    "Rating",
                    "Price",
                    "Past week",
                    "Since report",
                    "Middle of range vs price",
                ],
                "rows": table,
                "tickers": [r["ticker"] for r in rows[:60]],
                "note": f"Prices as of {day(page['as_of'])}." if page["as_of"] else None,
            },
            [item],
        )
        events = watchlist.events(self.conn, limit=15)
        if events:
            self.pack.add_text(
                "report",
                "Your watchlist: latest alerts",
                "\n".join(
                    f"{day(e['created_at'][:10])}, {self.label(e['cik'])}: {e['text']}"
                    for e in events
                ),
                ciks=sorted({e["cik"] for e in events}),
                date=events[0]["created_at"][:10],
            )
        else:
            self.pack.miss("No watchlist alert has fired yet.")

    # --- 10. the track record -----------------------------------------------------------------

    def track_record(self, ciks: Sequence[int] = ()) -> Item:
        """How past ratings turned out. Before the first grade, that there is nothing yet."""
        from tearsheet import grading

        db = next(Path(r[2]) for r in self.conn.execute("PRAGMA database_list") if r[1] == "main")
        totals = grading.log_totals(db)
        logged = self.conn.execute("SELECT COUNT(*), MIN(run_at) FROM predictions").fetchone()
        graded = self.conn.execute("SELECT COUNT(DISTINCT prediction_id) FROM grades").fetchone()[0]
        lines: list[Any] = [
            f"The whole log: {totals['label']}. {totals['why']}",
            Figure("Ratings logged", "count", logged[0]),
            Figure("Ratings graded so far", "count", graded),
        ]
        for cik in ciks:
            rows = self.conn.execute(
                "SELECT p.run_at, p.rating, g.horizon_months, g.results_json FROM predictions p"
                " LEFT JOIN grades g ON g.prediction_id = p.prediction_id WHERE p.cik = ?"
                " ORDER BY p.run_at DESC, g.horizon_months LIMIT 12",
                (cik,),
            ).fetchall()
            if not rows:
                lines.append(f"{self.label(cik)}: no rating has been logged.")
            for r in rows:
                head = f"{self.label(cik)}, rated {r['rating']} on {day(r['run_at'][:10])}"
                if r["horizon_months"] is None:
                    lines.append(f"{head}: not graded yet.")
                    continue
                result = json.loads(r["results_json"])
                right = {True: "right", False: "wrong"}.get(result.get("hit"), "not judged")
                lines.append(
                    (
                        f"{head}, after {r['horizon_months']} months: {right}",
                        [Figure("return against its peers", "percent", result.get("excess"))],
                    )
                )
        return self.pack.add_figures(TRACK_RECORD, lines, ciks=list(ciks))

    # --- 11. filing passages ------------------------------------------------------------------

    def search_filings(
        self,
        terms: Sequence[str],
        *,
        ciks: Sequence[int] | None = None,
        forms: Sequence[str] | None = None,
        sections: Sequence[str] | None = None,
        since: str | None = None,
        until: str | None = None,
        limit: int = 12,
        per_company: int | None = None,
    ) -> list[Hit]:
        """The passages that use any of these words, and how much was looked through."""
        if self.index is None:
            self.pack.miss("The filing search isn't ready yet.")
            return []
        numbers = self.names.with_old(list(ciks)) if ciks is not None else None
        in_ = [p for s in sections or () for p in FILING_SECTIONS[s]] or None
        where = {"ciks": numbers, "forms": forms or None, "since": since, "until": until}
        hits = self.index.search(
            terms, sections=in_, limit=2 * limit, per_company=per_company, **where
        )
        if in_ is not None and len(hits) < limit:
            # The part it was looked for in comes first; what is said elsewhere fills up.
            seen = {h.id for h in hits}
            more = self.index.search(terms, limit=2 * limit, per_company=per_company, **where)
            hits += [h for h in more if h.id not in seen]
        # What an auditor did to check a figure is said in the same words by them all.
        if not any("audit" in t.casefold() for t in terms):
            hits.sort(key=lambda h: "auditor" in h.section)
        # The notes to the accounts aren't among the saved passages. For a few companies they
        # are read too, and the best of them come first: amounts are set out nowhere else.
        for cik in (ciks or ())[:3] if not forms or {"10-K", "10-Q"} & set(forms) else ():
            held = [a for a in self.accounts(cik) if since is None or a.filed >= since]
            most = max(2, limit // 4 // min(3, len(ciks or ())))
            own = notes.search(held, cik, terms, most)
            hits = [*own, *hits]
        filings, under = self.index.searched(**where)
        companies = len({self.names.current(c) for c in under})
        said = (
            f"Searched {filings:,} filing{'s' if filings != 1 else ''} from {companies:,}"
            f" compan{'ies' if companies != 1 else 'y'}"
        )
        if not self.index.ready():
            said += " (the search index is still being made, so some may be missing)"
        self.pack.searched.append(said + ".")
        # A passage already shown, on its own or after the line that opens it, isn't shown twice.
        kept: list[Hit] = []
        for hit in hits:
            if len(kept) == limit:
                break
            if hit.id in self._shown_passages:
                kept.append(hit)
            elif (
                not _points_away(hit.text)
                and self.add_passage(hit, read_on=len(kept) < READ_ON) is not None
            ):
                kept.append(hit)
        hits = kept
        if not hits:
            words = ", ".join(f"“{t}”" for t in terms[:6])
            whose = f" for {', '.join(self.label(c) for c in ciks[:6])}" if ciks else ""
            self.pack.miss(
                f"Nothing about {words} was found{whose} in the filing sections saved here."
            )
        return hits

    def _part_of(self, hit: Hit) -> str:
        """The months a passage is about, from the heading over it, when it doesn't say: a
        quarterly report tells of the quarter and then of the year so far in the same words."""
        if _SAYS_WHEN.search(hit.text):
            return ""
        rows = self.conn.execute(
            "SELECT text FROM paragraphs WHERE source_id = ? AND section = ? AND ordinal < ?"
            " AND length(text) <= 200 ORDER BY ordinal DESC LIMIT 80",
            (hit.accession, hit.section, hit.ordinal),
        )
        for (text,) in rows:
            if found := _PERIOD_HEAD.match(text.strip()):
                words = found["months"].split()
                return " ".join([*(w.lower() for w in words[:3]), *(w.title() for w in words[3:])])
        return ""

    def add_passage(self, hit: Hit, *, read_on: bool = False) -> tuple[Item, Block] | None:
        """One passage, with what it opens when it is a heading or a table's first line. None
        when nothing comes after it, or what does is shown already. With `read_on`, a short one
        also brings the prose that follows it, where its details often are."""
        assert self.index is not None
        if _ORDERS.search(hit.text):  # talks to whoever reads it, not about the company
            return None
        cik = self.names.current(hit.cik)
        before, after = [t for _, t in self._around(hit, 3, after=False)], []
        if _opens(hit.text):
            room = PASSAGE_CHARS - len(hit.text)
            for id_, text in self._around(hit, MOST_AFTER, after=True):
                if id_ in self._shown_passages:
                    break
                if _ORDERS.search(text):
                    break
                if _PAGE_MARK.match(text):  # between a page's last line and the next one's first
                    continue
                listed = _BULLET.match(text) is not None
                # One passage after it, or a whole list; past another heading, on to its words.
                if after and not listed and not _opens(after[-1][1]):
                    break
                if after and len(text) > room:
                    break
                after.append((id_, text))
                room -= len(text)
            while after and _opens(after[-1][1]):
                after.pop()
            if not after:
                return None
        elif read_on and not table_like(hit.text):
            room = READ_ON_CHARS - len(hit.text)
            for id_, text in self._around(hit, MOST_AFTER, after=True):
                if _PAGE_MARK.match(text):
                    continue
                if (
                    len(text) > room
                    or id_ in self._shown_passages
                    or _opens(text)
                    or table_like(text)
                    or _points_away(text)
                    or _ORDERS.search(text)
                ):
                    break
                after.append((id_, text))
                room -= len(text)
        whole = "\n".join([hit.text, *(text for _, text in after)])
        if _RUN_TOGETHER.search(whole) or (
            table_like(whole) and "$" not in whole and scale_of(whole, before)[0] is None
        ):
            return None  # a table's row by itself: nobody can tell what its numbers are
        self._shown_passages.update([hit.id, *(id_ for id_, _ in after)])
        title = f"{self.label(cik)}: {hit.form or 'filing'}" + (
            f" filed {day(hit.filed)}" if hit.filed else ""
        )
        title = f"{title}, {hit.section}"
        if months := self._part_of(hit):
            title = f"{title}, from the part on the {months}"
        item = self.pack.add_text(
            "passage",
            title,
            hit.text,
            before=before,
            after=[text for _, text in after],
            ciks=[cik],
            url=hit.url,
            date=hit.filed or None,
            section=hit.section,
            passage_id=hit.id,
        )
        block = self.pack.add_block(
            "passage",
            item.title,
            {"text": item.text, "note": _leads_in(before)},
            [item],
        )
        return item, block
