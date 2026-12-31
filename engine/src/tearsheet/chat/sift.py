"""Companies that meet a condition ("grew sales more than 10% and made a profit"), or in order of
a figure that isn't one of the saved measures: sales growth, profit, P/E, dividend yield, size.
Code reads the condition from the question's own words and tests every company; no AI."""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from functools import partial
from typing import TYPE_CHECKING, Any

from tearsheet.chat import history
from tearsheet.data.prices import split_factor_after
from tearsheet.report_numbers import run_price_date

if TYPE_CHECKING:
    from tearsheet.chat.lookups import Lookups

# What can be tested, with its kind and what it is. The year is each company's newest filed one.
YEARLY = "the newest full year filed"
FIGURES: dict[str, tuple[str, str]] = {
    "sales_growth": ("Sales growth", "percent"),
    "profit_growth": ("Profit growth", "percent"),
    "revenue": ("Sales", "amount"),
    "net_income": ("Net profit", "amount"),
    "net_margin": ("Net margin", "percent"),
    "gross_margin": ("Gross margin", "percent"),
    "free_cash_flow": ("Free cash flow", "amount"),
    "research_spending": ("Research and development", "amount"),
    "dividend_yield": ("Dividend yield", "percent"),
    "pe": ("P/E", "times"),
    "year_change": ("Share price over the past year", "percent"),
    "market_value": ("Market value", "amount"),
    "share_change": ("Share count change", "percent"),
}
WHAT_IT_IS = {
    "sales_growth": "Sales growth is the newest full year filed against the year before.",
    "profit_growth": "Profit growth is net income in the newest full year filed against the year"
    " before; a company that made a loss in either has none.",
    "revenue": "Sales are for the newest full year filed.",
    "net_income": "Net profit is for the newest full year filed.",
    "net_margin": "Net margin is net income over sales, for the newest full year filed.",
    "gross_margin": "Gross margin is gross profit over sales, for the newest full year filed.",
    "free_cash_flow": "Free cash flow is cash from operations less capital spending, for the"
    " newest full year filed.",
    "research_spending": "Research and development is for the newest full year filed.",
    "dividend_yield": "Dividend yield is the dividends of the last full year for each share"
    " against today's price, or all of them against the company's market value.",
    "pe": "P/E is today's price over the last twelve months' earnings per share; a company that"
    " made a loss has none.",
    "year_change": "The share price change is over the past year.",
    "market_value": "Market value is all the shares at the newest saved price.",
    "share_change": "Share count change is the average number of shares in the newest full year"
    " filed against the year before; below nothing means fewer shares.",
    "net_debt_to_ebitda": "Net debt to EBITDA is debt less cash against yearly earnings before"
    " interest, tax and write-downs.",
}
# Read from SEC's file for each company, which is the slow part.
_FILED = {
    "sales_growth": ("revenue",),
    "revenue": ("revenue",),
    "profit_growth": ("net_income",),
    "net_income": ("net_income",),
    "net_margin": ("net_income", "revenue"),
    "gross_margin": ("gross_profit", "revenue"),
    "free_cash_flow": ("operating_cash_flow", "capital_spending"),
    "research_spending": ("research_spending",),
    "share_change": ("share_count",),
}
# The same over several years ("raised sales over the last three years"): `sales_growth_3`.
SPANS = {n: w for n, w in enumerate("two three four five six seven eight nine ten".split(), 2)}
for _n, _w in SPANS.items():
    for _name, _label in (
        ("sales_growth", "Sales growth"),
        ("profit_growth", "Profit growth"),
        ("share_change", "Share count change"),
    ):
        FIGURES[f"{_name}_{_n}"] = (f"{_label} over {_w} years", "percent")
        _FILED[f"{_name}_{_n}"] = _FILED[_name]
        WHAT_IT_IS[f"{_name}_{_n}"] = (
            f"{_label} is the newest full year filed against the one {_w} years before."
        )
# "Cut its share count by 20% or more", "bought back its shares".
_FEWER = re.compile(
    r"\b(?:cut(?:s|ting)?|reduc(?:e|es|ed|ing)|shr[au]nk|shrink(?:s|ing)?|lower(?:ed|ing)?)\s+"
    r"(?:(?:its|their|the)\s+)?(?:share\s+counts?|(?:number\s+of\s+)?shares(?:\s+outstanding)?)"
    r"(?:\s+by\s+(?P<over>more\s+than\s+|over\s+|at\s+least\s+)?(?P<num>\d+(?:\.\d+)?)\s*(?:%|percent\b)"
    r"(?:\s+or\s+more)?)?",
    re.I,
)
# "Every year for the last five years": how many years in a row, to the newest one filed, a thing
# has held. The number in the name is how many are asked for.
RUNS = {
    "sales_run": ("Years in a row sales grew", "revenue", "grew their sales", "saw their sales fall"),
    "profit_run": ("Years in a row profit grew", "net_income", "grew their profit", "saw their profit fall"),
    "gain_run": ("Years in a row with a profit", "net_income", "made a profit", "made a loss"),
}  # fmt: skip
for _n, _w in SPANS.items():
    for _name, (_label, _item, _up, _down) in RUNS.items():
        FIGURES[f"{_name}_{_n}"] = (_label, "years")
        _FILED[f"{_name}_{_n}"] = (_item,)
        WHAT_IT_IS[f"{_name}_{_n}"] = (
            f"{_label} is counted back from the newest full year filed, each year against the one"
            " before; fewer than none is years it went the other way."
            if _name != "gain_run"
            else f"{_label} is counted back from the newest full year filed."
        )
A_FEW = 5  # "every year", with no number of years given
_COUNT = r"(?P<n>\d+|" + "|".join(SPANS.values()) + r")"
_IN_A_ROW = tuple(
    re.compile(x, re.I)
    for x in (
        rf"\b(?:in\s+)?(?:each|every)\s+(?:single\s+)?(?:one\s+)?(?:of\s+)?(?:the|their|its|these)\s+(?:last|past|previous)\s+{_COUNT}\s+(?:full\s+|fiscal\s+)?years\b",
        rf"\b(?:each|every)\s+(?:single\s+)?(?:fiscal\s+|full\s+)?year,?\s+(?:for|over|in|of|during)\s+(?:(?:at\s+least|the|these)\s+)*(?:(?:last|past|previous)\s+)?{_COUNT}\s+(?:full\s+|fiscal\s+)?years\b",
        rf"\b(?:for\s+)?(?:at\s+least\s+)?(?:the\s+)?(?:(?:last|past)\s+)?{_COUNT}\s+(?:straight|consecutive|successive)\s+(?:fiscal\s+)?years\b",
        rf"\b(?:for\s+)?(?:at\s+least\s+)?(?:the\s+)?(?:(?:last|past)\s+)?{_COUNT}\s+years\s+(?:in\s+a\s+row|running|straight|on\s+the\s+trot)\b",
        r"\b(?:in\s+)?(?:each|every)\s+(?:single\s+)?(?:fiscal\s+|full\s+)?year\b(?!\s*(?:since|from|between|until|before|after|for|over|in|of|during)\b)(?P<n>)",
    )
)


def in_a_row(question: str) -> tuple[int, str]:
    """How many years in a row a question asks a thing to have held for, and the question without
    those words. 0 when it asks for none, or for more than can be counted."""
    for words in _IN_A_ROW:
        if found := words.search(question):
            said = (found["n"] or str(A_FEW)).lower()
            years = int(said) if said.isdigit() else {w: n for n, w in SPANS.items()}[said]
            return (years, _blank(question, found)) if years in SPANS else (0, question)
    return 0, question


_LAST_YEARS = re.compile(
    r"\b(?:over|in|during|for|across)\s+(?:the\s+|these\s+)?(?:last|past|previous)\s+(?P<n>\d+|"
    + "|".join(SPANS.values())
    + r")\s+(?:full\s+|fiscal\s+)?years\b",
    re.I,
)


def span(question: str) -> tuple[int, str]:
    """The years a question's growth is over, and the question without those words. 1 when it
    names none a figure can be worked out for."""
    found = _LAST_YEARS.search(question)
    if found is None:
        return 1, question
    said = found["n"].lower()
    years = int(said) if said.isdigit() else {w: n for n, w in SPANS.items()}[said]
    return (years, _blank(question, found)) if years in SPANS else (1, question)


def split_name(name: str) -> tuple[str, int]:
    """A figure's name and the years it is over: ("sales_growth", 3)."""
    base, _, years = name.rpartition("_")
    return (base, int(years)) if years.isdigit() else (name, 1)


# A year that ended longer ago than this isn't "last year".
STALE = timedelta(days=500)


@dataclass(frozen=True)
class Test:
    """One condition: a figure over or under a line."""

    name: str
    over: bool
    line: float
    equal: bool = False  # "at least", "no more than"

    def holds(self, value: float | None) -> bool:
        if value is None:
            return False
        if self.equal and value == self.line:
            return True
        return value > self.line if self.over else value < self.line


@dataclass
class Sift:
    """Every condition a question sets."""

    tests: list[Test] = field(default_factory=list)
    rating: str = ""
    unrated: str = ""  # "aren't rated Sell"
    untested: str = ""  # a condition in the question's own words that no list can be tested on

    def __bool__(self) -> bool:
        return bool(self.tests or self.rating or self.unrated)


_NUM = r"(?P<num>\d+(?:\.\d+)?)"
_OVER = (
    r"(?:(?P<over>(?:by\s+)?(?:more\s+than|over|above|greater\s+than|higher\s+than|bigger\s+than"
    r"|at\s+least|exceed(?:s|ing)?|topp?(?:s|ed|ing)?|north\s+of|>=?))"
    r"|(?P<under>(?:by\s+)?(?:less\s+than|under|below|lower\s+than|smaller\s+than|no\s+more\s+than"
    r"|at\s+most|up\s+to|<=?)))"
)
_AMOUNT = (
    r"\$?\s?"
    + _NUM
    + r"\s*(?P<unit>%|percent|per\s?cent|x\b|times|billion|bn|b\b|million|mn|m\b|trillion|tn|t\b)?"
)
_GREW = r"gr[eo]w\w*|grown|increas\w+|rais\w+|ris(?:e|en|ing)|rose|expand\w*|up"
_FELL = r"f[ae]ll\w*|drop\w*|declin\w+|shr[aiu]nk\w*|lost|down|cut"
_BEING = r"(?:went|go(?:es|ing)?|going|gone|is|are|was|were|has|have|had|kept|still|also|actually)"
_SALES = r"(?:sales|revenues?|top\s+line)"
_PRICE = r"(?:(?:share|stock)\s+prices?|shares|prices?|stocks?)"
_PROFIT = r"(?:net\s+)?(?:profits?|earnings|income)"
# The narrower first: once words are used by one, the next doesn't read them again.
_NAMED: tuple[tuple[str, str], ...] = (
    ("dividend_yield", r"dividend\s+yields?|yield(?:s|ing)?|dividends?"),
    ("pe", r"p/?e(?:\s+ratios?)?|price[- ]to[- ]earnings(?:\s+ratios?)?"),
    ("net_debt_to_ebitda", r"(?:net\s+)?debt(?:\s*(?:to|/)\s*ebitda)?(?:\s+ratios?)?|leverage"),
    ("return_on_equity", r"returns?\s+on\s+equity|roe"),
    ("return_on_invested_capital", r"returns?\s+on\s+(?:invested\s+)?capital|roic"),
    ("sales_growth", rf"{_SALES}\s+growth|(?:{_GREW})\s+(?:(?:its|their|the)\s+)?{_SALES}|{_SALES}\s+(?:\w+\s+)?(?:{_GREW})"),
    ("profit_growth", rf"{_PROFIT}\s+growth|(?:{_GREW})\s+(?:(?:its|their|the)\s+)?{_PROFIT}|{_PROFIT}\s+(?:\w+\s+)?(?:{_GREW})"),
    ("net_margin", r"net\s+(?:profit\s+)?margins?"),
    ("gross_margin", r"gross\s+(?:profit\s+)?margins?"),
    ("operating_margin", r"(?:operating\s+|profit\s+)?margins?"),
    ("free_cash_flow", r"free\s+cash\s+flows?|fcf"),
    ("market_value", r"market\s+(?:value|cap(?:itali[sz]ation)?)s?|worth"),
    ("research_spending", r"r\s?&\s?d|research(?:\s+and\s+development)?"),
    ("revenue", _SALES),
    ("net_income", _PROFIT),
    ("year_change", rf"(?:share\s+prices?|stocks?|shares|price)\s+(?:(?:is|are|have|has|had)\s+)?(?:{_GREW}|{_FELL}|gain\w*|return\w*|climb\w*|jump\w*)|gain(?:s|ed)|returned|(?:stocks?|shares|compan(?:y|ies)|names)\b.{{0,30}}?\b(?:{_FELL}|gained|rose|climbed|jumped|up)"),
)  # fmt: skip
# Said without a number.
_PLAIN: tuple[tuple[str, Test], ...] = (
    (
        r"(?:made|making|makes?|earn(?:s|ed|ing)?|turn(?:s|ed|ing)?|book(?:s|ed)?|report(?:s|ed)?|still|are|were|is|was|be(?:ing)?|stay(?:s|ed)?)"
        r"\s+(?:\w+\s+)?(?:a\s+|an\s+|any\s+)?(?:net\s+)?(?:profit|profitable|money)\b",
        Test("net_income", True, 0.0),
    ),
    (
        r"(?:los(?:t|e|es|ing)\s+money|(?:made|making|makes?|report(?:s|ed)?|post(?:s|ed)?)\s+(?:a\s+)?(?:net\s+)?loss(?:es)?"
        r"|unprofitable|(?:aren['’]t|not|weren['’]t|isn['’]t)\s+(?:yet\s+)?profitable|loss[- ]making)\b",
        Test("net_income", False, 0.0),
    ),
    (r"pay(?:s|ing)?\s+(?:out\s+)?(?:a\s+|any\s+)?dividends?\b", Test("dividend_yield", True, 0.0)),
    (rf"(?:{_SALES})\s+(?:\w+\s+)?(?:{_FELL})\b|(?:shrinking|falling|declining)\s+{_SALES}\b", Test("sales_growth", False, 0.0)),
    (rf"(?:{_PROFIT})\s+(?:\w+\s+)?(?:{_FELL})\b|(?:shrinking|falling|declining)\s+{_PROFIT}\b", Test("profit_growth", False, 0.0)),
    (rf"(?:{_GREW})\s+(?:(?:its|their|both)\s+)?{_SALES}\b|(?:growing|higher|rising)\s+{_SALES}\b|{_SALES}\s+(?:{_BEING}\s+)?(?:{_GREW})\b", Test("sales_growth", True, 0.0)),
    (rf"(?:{_GREW})\s+(?:(?:its|their|both)\s+)?{_PROFIT}\b|(?:growing|higher|rising)\s+{_PROFIT}\b|{_PROFIT}\s+(?:{_BEING}\s+)?(?:{_GREW})\b", Test("profit_growth", True, 0.0)),
    (rf"{_PRICE}\s+(?:{_BEING}\s+){{0,2}}(?:{_FELL})\b", Test("year_change", False, 0.0)),
    (rf"{_PRICE}\s+(?:{_BEING}\s+){{0,2}}(?:{_GREW})\b", Test("year_change", True, 0.0)),
    (r"more\s+cash\s+than\s+debt\b|net\s+cash\b", Test("net_debt_to_ebitda", False, 0.0)),
)  # fmt: skip
_SIZES = {"billion": 1e9, "bn": 1e9, "b": 1e9, "million": 1e6, "mn": 1e6, "m": 1e6,
          "trillion": 1e12, "tn": 1e12, "t": 1e12}  # fmt: skip
_PERCENTS = {
    "sales_growth", "profit_growth", "net_margin", "gross_margin", "operating_margin", "dividend_yield",
    "year_change", "return_on_equity", "return_on_invested_capital", "share_change",
}  # fmt: skip
_AMOUNTS = {"revenue", "net_income", "free_cash_flow", "market_value", "research_spending"}


def read(question: str) -> Sift:
    """The conditions a question sets on a list of companies. A number it can't tell the meaning
    of sets none."""
    row, rest = in_a_row(question)
    years, rest = span(rest)
    out = Sift()
    # "Under 20 times earnings" is a P/E, not a size of profit.
    rest = re.sub(
        r"(\d)\s*(?:x|times)\s+(?:(?:its|their|yearly|annual)\s+)?(?:earnings|profits?)\b",
        r"\1 times P/E",
        rest,
        flags=re.I,
    )
    for words, meant in _IN_FIGURES:
        rest = re.sub(words, meant, rest, flags=re.I)
    taken: set[tuple[str, bool]] = set()

    def add(test: Test) -> None:
        if (test.name, test.over) not in taken:
            taken.add((test.name, test.over))
            out.tests.append(test)

    if fewer := _FEWER.search(rest):
        least = fewer["num"] is None or (fewer["over"] or "").split() != ["more", "than"]
        size = -float(fewer["num"] or 0) / 100
        add(Test("share_change", False, size or 0.0, bool(size) and least))
        rest = _blank(rest, fewer)
    for name, words in _NAMED:
        between = r"(?:\s+(?!and\b|but\b|or\b|with\b)[\w'’]+){0,4}?\s*"
        for pattern in (
            rf"\b(?:{words}){between}{_OVER}\s*{_AMOUNT}",
            rf"{_OVER}\s*{_AMOUNT}\s+(?:in\s+|of\s+|on\s+)?(?:(?:its|their|the|annual|yearly)\s+)?(?:{words})\b",
        ):
            for match in re.finditer(pattern, rest, re.I):
                line = _line(name, match["num"], (match["unit"] or "").lower())
                said = (match["over"] or match["under"] or "").lower()
                equal = bool(re.search(r"at\s+(?:least|most)|no\s+more|up\s+to|=", said))
                fell = re.search(rf"\b(?:{_FELL})\b", match.group(0), re.I)
                if fell and name in _FALLS:
                    # "Sales fell more than 10%" is growth under -10%.
                    share = _line("sales_growth", match["num"], (match["unit"] or "").lower())
                    if share is None or match["over"] is None:
                        continue
                    add(Test(_FALLS[name], False, -share, equal))
                    rest = _blank(rest, match)
                    continue
                if line is None:
                    continue
                add(Test(name, match["over"] is not None, line, equal))
                rest = _blank(rest, match)
    for words, test in _PLAIN:
        if (found := re.search(rf"\b(?:{words})", rest, re.I)) and test.name not in {
            t.name for t in out.tests
        }:
            add(test)
            rest = _blank(rest, found)
    if row:
        # Of what is asked beside it: "grew sales every year for five years and made a profit".
        clause = next((c for c in clauses(question) if in_a_row(c)[0]), question)
        beside = {t.name for t in _said_plainly(clause)} or {t.name for t in out.tests}
        out.tests = [_each_year(t, row) if t.name in beside else t for t in out.tests]
    if years > 1:
        out.tests = [
            replace(t, name=f"{t.name}_{years}")
            if t.name in ("sales_growth", "profit_growth", "share_change")
            else t
            for t in out.tests
        ]
    return out


def clauses(question: str) -> list[str]:
    """The parts of a question that can each set a condition of its own."""
    parts = re.split(r"\b(?:and|but|while|yet|with|that|which|who)\b|[,;?!]|\.(?!\d)", question)
    return [p.strip() for p in parts if p.strip()]


def _said_plainly(clause: str) -> list[Test]:
    return [test for words, test in _PLAIN if re.search(rf"\b(?:{words})", clause, re.I)]


_RUN_OF = {"sales_growth": "sales_run", "profit_growth": "profit_run", "net_income": "gain_run"}


def _each_year(test: Test, years: int) -> Test:
    """ "Grew sales", asked of every one of so many years."""
    if test.line or test.name not in _RUN_OF:
        return test
    size = float(years if test.over else -years)
    return Test(f"{_RUN_OF[test.name]}_{years}", test.over, size, True)


# Sizes people put in words.
_IN_FIGURES = (
    (r"\b(?:more\s+than\s+|over\s+)?half\s+(?:of\s+)?(?:its|their)\s+value\b", "more than 50%"),
    (r"\b(?:more\s+than\s+)?doubled\b", "grew more than 100%"),
)
# What a fall is a fall of.
_FALLS = {
    "sales_growth": "sales_growth",
    "revenue": "sales_growth",
    "profit_growth": "profit_growth",
    "net_income": "profit_growth",
    "year_change": "year_change",
}


def _blank(text: str, match: re.Match[str]) -> str:
    return text[: match.start()] + " " * len(match.group(0)) + text[match.end() :]


def _line(name: str, number: str, unit: str) -> float | None:
    value = float(number)
    unit = re.sub(r"\s", "", unit)
    if name in _PERCENTS:
        return value / 100 if unit in ("%", "percent") else None
    if name in _AMOUNTS:
        return value * _SIZES[unit] if unit in _SIZES else None
    return value if unit in ("", "x", "times") else None  # a P/E, or debt in times EBITDA


# Figures as of a price's day; the rest are for a year that ended before it.
AT_A_PRICE = frozenset({"dividend_yield", "pe", "market_value", "year_change"})


@dataclass(frozen=True)
class Reading:
    """A company's figure, and the day it is as of or the end of the year it is for."""

    value: float | None
    when: str


class Readings:
    """The figures of many companies, each read once and only when it is needed."""

    def __init__(self, look: Lookups):
        self.look = look
        self._kept: dict[str, dict[int, Reading | None]] = {}
        self._years: dict[tuple[int, str], list[history.Period]] = {}
        self._sizes: dict[int, Any] | None = None
        self._fins: dict[tuple[int, tuple[str, ...]], Any] = {}

    def of(self, name: str, ciks: Sequence[int]) -> dict[int, Reading | None]:
        kept = self._kept.setdefault(name, {})
        new = [c for c in ciks if c not in kept]
        if not new:
            return {c: kept[c] for c in ciks}
        if name not in FIGURES:
            stored = self.look._measures([name], new)
            for cik in new:
                found = stored.get(cik, {}).get(name)
                kept[cik] = Reading(*found) if found is not None else None
        else:
            base, years = split_name(name)
            read: Callable[[int], Reading | None]
            if base in RUNS:
                read = partial(self._run, base=base, asked=years)
            else:
                read = getattr(self, f"_{base}")
            if years > 1 and base not in RUNS:
                item = _FILED[name][0]
                read = partial(self._growth, item=item, years=years)
            for cik in new:
                kept[cik] = read(cik)
        return {c: kept[c] for c in ciks}

    def _yearly(self, cik: int, item: str, wanted: Sequence[str]) -> list[history.Period]:
        if (cik, item) not in self._years:
            shares = item == "share_count"
            # Its scale is told by the profit and the profit for each share.
            if shares:
                wanted = [item, "net_income", "diluted_eps"]
            key = (cik, tuple(wanted))
            if key not in self._fins:
                self._fins = {key: self.look._facts_of(cik, only=wanted)}  # the last one only
            fin = self._fins[key]
            if fin is None:
                every = []
            elif shares:  # in today's shares, and whole ones
                every = history.periods(fin, item, "year")
            else:
                every = history.years(fin, item)
            if every and self.look.now.date() - every[-1].end > STALE:
                every = []
            self._years[(cik, item)] = every
        return self._years[(cik, item)]

    def _newest(self, cik: int, item: str) -> Reading | None:
        every = self._yearly(cik, item, [item])
        return Reading(every[-1].value, every[-1].end.isoformat()) if every else None

    def _growth(self, cik: int, item: str, years: int = 1) -> Reading | None:
        every = self._yearly(cik, item, [item])
        if len(every) <= years:
            return None
        now, before = every[-1], every[-1 - years]
        if abs((now.end - before.end).days - 365.25 * years) > 16:
            return None  # a year between them is missing
        if before.value <= 0 or now.value <= 0:
            return None
        return Reading(now.value / before.value - 1, now.end.isoformat())

    def _run(self, cik: int, base: str, asked: int) -> Reading | None:
        """How many years in a row it has held, to the newest one; below nothing, how many it has
        gone the other way. None when the years saved run out before that can be told."""
        every = self._yearly(cik, RUNS[base][1], [RUNS[base][1]])
        ways: list[int] = []  # newest first: 1 when it held, -1 when it went the other way
        for n in range(len(every) - 1, -1, -1):
            follows = n > 0 and abs((every[n].end - every[n - 1].end).days - 365.25) <= 16
            if base == "gain_run":
                ways.append(1 if every[n].value > 0 else -1)
            elif follows:
                now, before = every[n].value, every[n - 1].value
                ways.append((now > before) - (now < before))
            if not follows:
                break
        if not ways:
            return None
        count = next((n for n, way in enumerate(ways) if way != ways[0]), len(ways))
        if count == len(ways) and count < asked:
            return None
        return Reading(float(count * ways[0]), every[-1].end.isoformat())

    def _share_change(self, cik: int) -> Reading | None:
        return self._growth(cik, "share_count")

    def _sales_growth(self, cik: int) -> Reading | None:
        return self._growth(cik, "revenue")

    def _profit_growth(self, cik: int) -> Reading | None:
        return self._growth(cik, "net_income")

    def _revenue(self, cik: int) -> Reading | None:
        return self._newest(cik, "revenue")

    def _net_income(self, cik: int) -> Reading | None:
        return self._newest(cik, "net_income")

    def _research_spending(self, cik: int) -> Reading | None:
        return self._newest(cik, "research_spending")

    def _over(self, cik: int, first: str, second: str) -> tuple[history.Period, float] | None:
        """The newest year of one figure with the same year's of another."""
        one = self._yearly(cik, first, [first, second])
        other = {p.end: p.value for p in self._yearly(cik, second, [first, second])}
        return (one[-1], other[one[-1].end]) if one and one[-1].end in other else None

    def _net_margin(self, cik: int) -> Reading | None:
        return self._of_sales(cik, "net_income")

    def _gross_margin(self, cik: int) -> Reading | None:
        return self._of_sales(cik, "gross_profit")

    def _of_sales(self, cik: int, kept: str) -> Reading | None:
        found = self._over(cik, kept, "revenue")
        if found is None or not history.of_sales(found[0].value, found[1]):
            return None
        return Reading(found[0].value / found[1], found[0].end.isoformat())

    def _free_cash_flow(self, cik: int) -> Reading | None:
        found = self._over(cik, "operating_cash_flow", "capital_spending")
        return Reading(found[0].value - found[1], found[0].end.isoformat()) if found else None

    def _pe(self, cik: int) -> Reading | None:
        stock = self.look.stock(cik)
        return Reading(stock.pe, _iso(stock.price_day)) if stock.pe is not None else None

    def _year_change(self, cik: int) -> Reading | None:
        stock = self.look.standing(cik)
        return (
            None if stock.year_change is None else Reading(stock.year_change, _iso(stock.price_day))
        )

    def _dividend_yield(self, cik: int) -> Reading | None:
        stock = self.look.standing(cik)
        found = self.look.dividend(stock)
        if found is None:
            return None
        rate = found.rate
        if rate is None and found.total:  # no amount for each share is filed
            worth = self.of("market_value", [cik])[cik]
            rate = found.total / worth.value if worth and worth.value else None
        return Reading(rate, _iso(stock.price_day)) if rate else None

    def _market_value(self, cik: int) -> Reading | None:
        """What the newest run made of all the shares, moved with the price since."""
        look = self.look
        if self._sizes is None:
            self._sizes = {
                r["cik"]: r
                for r in look.conn.execute(
                    "SELECT m.cik, m.inputs_json, m.run_id FROM metrics m JOIN runs u"
                    " ON u.run_id = m.run_id WHERE m.name = 'free_cash_flow_yield'"
                    " ORDER BY u.started_at, m.rowid"
                )
            }
        row = self._sizes.get(cik)
        stock = look.standing(cik)
        priced = run_price_date(look.conn, row["run_id"]) if row else None
        if priced is None or stock.price is None or stock.price_day is None:
            return None
        try:
            value = json.loads(row["inputs_json"]).get("market_value")
        except (ValueError, AttributeError):
            return None
        closes = look.prices_store.closes(cik)
        then = next((c for d, c in reversed(closes) if d <= priced), None)
        if not isinstance(value, int | float) or not then:
            return None
        splits = look.prices_store.splits(cik)
        then /= split_factor_after(splits, priced, up_to=stock.price_day)
        return Reading(value * stock.price / then, _iso(stock.price_day))


def _iso(day: date | None) -> str:
    return day.isoformat() if day is not None else ""


def slow(name: str) -> bool:
    return name in _FILED


@dataclass
class Found:
    """The companies that meet every condition, best first."""

    ciks: list[int]
    looked: int
    # How many had every figure asked for; the rest can't be told.
    known: int
    order: str = ""
    meets: str = ""  # the conditions in words


def sift(look: Lookups, ciks: Sequence[int], want: Sift, readings: Readings) -> Found:
    """Test the quick figures first, and the ones read from SEC's files on those still left."""
    left = list(ciks)
    if want.rating:
        left = [c for c in left if look.standing(c).rating == want.rating]
    if want.unrated:  # one with no rating isn't known to have another
        left = [c for c in left if look.standing(c).rating not in ("", None, want.unrated)]
    unknown: set[int] = set()
    for test in sorted(want.tests, key=lambda t: slow(t.name)):
        found = readings.of(test.name, left)
        unknown |= {c for c in left if (r := found[c]) is None or r.value is None}
        left = [c for c in left if (r := found[c]) is not None and test.holds(r.value)]
    out = Found(left, len(ciks), len(ciks) - len(unknown))
    # In order of the first figure given a line of its own ("more than 10%"), else the first.
    lines = [t for t in want.tests if t.line] or want.tests
    if lines:
        first = lines[0]
        values = readings.of(first.name, left)
        out.order = first.name
        out.ciks.sort(
            key=lambda c: ((-1 if first.over else 1) * (values[c].value or 0.0), c)  # type: ignore[union-attr]
        )
    else:
        out.ciks.sort(key=lambda c: (-(look.standing(c).score or 0), c))
    return out
