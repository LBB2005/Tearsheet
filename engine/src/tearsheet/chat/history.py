"""A company's figures as it filed them with SEC, by quarter and by year, from the stored
company-facts file. No estimate: a period with no filed figure is left out. A fourth quarter is
not filed on its own; it is the year less the first nine months, and says so."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from tearsheet.data.sec import merge_company_facts
from tearsheet.normalize import PER_SHARE_ITEMS, Financials, _is_annual, _is_quarter
from tearsheet.rawstore import RawStore

FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"
# What a company owes and holds on a day: the balance sheet at the end of each period. Each is
# worked out by the rules' own reader, so a year here is the figure the measures were made from.
BALANCES = {
    "total_debt": "Total debt",
    "cash": "Cash and short-term investments",
    "cash_only": "Cash and cash equivalents",
}
WHAT_COUNTS = {
    "total_debt": "Borrowings and finance leases together; operating leases are not in it.",
    "cash": "Cash with the investments that can be sold within a year.",
    "cash_only": "Cash alone, without any investments.",
}
# The items that can be asked for, in plain words: filed income and cash-flow lines, and the
# balances above.
ITEMS = {
    "revenue": "Revenue",
    "operating_income": "Operating income",
    "net_income": "Net income",
    "diluted_eps": "Earnings per share (diluted)",
    "operating_cash_flow": "Cash from operations",
    "capital_spending": "Capital spending",
    "stock_based_pay": "Pay in shares",
    "dividends_paid": "Dividends paid",
    "interest_expense": "Interest expense",
    **BALANCES,
}


@dataclass(frozen=True)
class Period:
    start: date
    end: date
    value: float
    filed: date
    accession: str
    worked_out: bool = False


def _stored(conn: sqlite3.Connection, raw_dir: Path, cik: int) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT raw_hash FROM fetch_log WHERE request_key = ? ORDER BY fetched_at DESC LIMIT 1",
        (FACTS_URL.format(cik=cik),),
    ).fetchone()
    if row is None:
        return None
    try:
        found = json.loads(RawStore.read(raw_dir, row[0]))
    except (OSError, ValueError):
        return None
    return found if isinstance(found, dict) else None


def facts_of(
    conn: sqlite3.Connection,
    raw_dir: Path,
    cik: int,
    *,
    today: date,
    older: Sequence[int] = (),
    reit: bool = False,
) -> Financials | None:
    """The newest stored company-facts file, read as of today, with the figures the company
    filed under its older SEC numbers."""
    facts = _stored(conn, raw_dir, cik)
    for old in older:
        before = _stored(conn, raw_dir, old)
        if before is not None:
            facts = merge_company_facts(facts, before) if facts is not None else before
    if facts is None:
        return None
    try:
        return Financials(facts, as_of=today, reit=reit)
    except (ValueError, KeyError, TypeError, AttributeError):
        return None


def _nine_months(start: date, end: date) -> bool:
    return 260 <= (end - start).days <= 285


def quarters(fin: Financials, item: str) -> list[Period]:
    """An item's quarters, oldest first, all from one tag: the one with the newest quarter."""
    return _quarters_of(fin, fin._candidates(fin._flow_tags(item)), item)


def _quarters_of(fin: Financials, tags: Sequence[str], item: str = "") -> list[Period]:
    best: list[Period] = []
    for tag in tags:
        facts = [f for f in fin._facts(tag) if f.start]
        found = {
            f.end: Period(f.start, f.end, f.value, f.filed, f.accn)
            for f in facts
            if _is_quarter(f.start, f.end)
        }
        if item not in PER_SHARE_ITEMS:  # quarters' per-share figures don't add up to the year's
            for year in (f for f in facts if _is_annual(f.start, f.end)):
                part = next(
                    (
                        f
                        for f in facts
                        if abs((f.start - year.start).days) <= 7 and _nine_months(f.start, f.end)
                    ),
                    None,
                )
                if part is not None and year.end not in found:
                    found[year.end] = Period(
                        part.end, year.end, year.value - part.value, year.filed, year.accn, True
                    )
        ordered = [found[end] for end in sorted(found)]
        if ordered and (not best or ordered[-1].end > best[-1].end):
            best = ordered
    return best


def years(fin: Financials, item: str) -> list[Period]:
    """An item's fiscal years, oldest first. Some companies (Amazon) also file the twelve months
    up to every quarter: those are left out, so no two years overlap."""
    found = [
        Period(v.start, v.end, v.value, v.filed, v.accn)
        for v in sorted(fin.annual(item), key=lambda v: v.end, reverse=True)
        if v.start
    ]
    if not found:
        return []
    # A fiscal year starts on the day the newest nine months to date were counted from.
    tag = fin.annual(item)[-1].tag
    nine = [f.start for f in fin._facts(tag) if f.start and _nine_months(f.start, f.end)]
    first = next((n for n, y in enumerate(found) if nine and _same_day(y.start, max(nine))), 0)
    kept = [found[first]]
    for year in found[first + 1 :]:
        gap = (kept[-1].start - year.end).days
        if gap >= -WEEKS_OFF and (gap <= WEEKS_OFF or _same_day(year.start, kept[-1].start)):
            kept.append(year)
    return kept[::-1]


@dataclass(frozen=True)
class Loss:
    """A period that ended in a loss, and what it was made of. `rest` is worked out: the net loss
    less operating income, plus tax."""

    end: date
    net: float
    operating: float
    tax: float
    goodwill: float

    @property
    def rest(self) -> float:
        return self.net - self.operating + self.tax


def losses(fin: Financials, by: str) -> list[Loss]:
    """The periods with a net loss whose operating income and tax were filed too."""
    read = quarters if by == "quarter" else years
    operating = {p.end: p.value for p in read(fin, "operating_income")}
    tax = {p.end: p.value for p in read(fin, "income_tax")}
    goodwill = _written_down(fin, by)
    return [
        Loss(p.end, p.value, operating[p.end], tax[p.end], goodwill.get(p.end, 0.0))
        for p in read(fin, "net_income")
        if p.value < 0 and p.end in operating and p.end in tax
    ]


def _written_down(fin: Financials, by: str) -> dict[date, float]:
    """Goodwill written down, as filed for the period itself. A company can file a quarter's under
    the wrong dates, so one the whole year's own figure has no room for is left out."""
    facts = [f for f in fin._facts("GoodwillImpairmentLoss") if f.start]
    full = {f.end: f for f in facts if _is_annual(f.start, f.end)}
    if by == "year":
        return {end: f.value for end, f in full.items() if f.value > 0}
    out = {}
    for f in facts:
        if not _is_quarter(f.start, f.end) or f.value <= 0:
            continue
        year = next((y for y in full.values() if y.start <= f.start and f.end <= y.end), None)
        if year is None or f.value <= year.value * 1.05:  # each is rounded its own way
            out[f.end] = f.value
    return out


def balances(fin: Financials, item: str, by: str) -> list[Period]:
    """What was owed or held at the end of each quarter or year, oldest first. A period whose
    balance sheet doesn't give it is left out."""
    read = quarters if by == "quarter" else years
    ends = [p.end for p in read(fin, "revenue") or read(fin, "net_income")]
    found: dict[date, Period] = {}
    for end in ends[-MOST_BALANCES:]:
        value = fin.latest(item, near=end)
        if value is not None and abs((value.end - end).days) <= WEEKS_OFF:
            found[value.end] = Period(value.end, value.end, value.value, value.filed, value.accn)
    return [found[end] for end in sorted(found)]


def periods(fin: Financials, item: str, by: str) -> list[Period]:
    if item in BALANCES:
        return balances(fin, item, by)
    return (quarters if by == "quarter" else years)(fin, item)


MOST_BALANCES = 12
WEEKS_OFF = 10  # a year of whole weeks can start or end this many days off the calendar's


def _same_day(a: date, b: date) -> bool:
    """About the same day of the year."""
    off = abs((a - b).days) % 365.25
    return min(off, 365.25 - off) <= WEEKS_OFF
