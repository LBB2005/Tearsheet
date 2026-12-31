"""A company's figures as it filed them with SEC, by quarter and by year, from the stored
company-facts file. No estimate: a period with no filed figure is left out. A fourth quarter is
not filed on its own; it is the year less the first nine months, and says so."""

from __future__ import annotations

import json
import math
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from tearsheet.data.prices import split_factor_after
from tearsheet.data.sec import merge_company_facts
from tearsheet.normalize import (
    AVERAGE,
    BASIC_SHARES_TAGS,
    FLOW,
    PER_SHARE_ITEMS,
    REIT_REVENUE,
    Financials,
    Value,
    _is_annual,
    _is_quarter,
    _refiled,
    _split_ratio,
)
from tearsheet.rawstore import RawStore

FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"
# What a company owes and holds on a day: the balance sheet at the end of each period. Each is
# worked out by the rules' own reader, so a year here is the figure the measures were made from.
BALANCES = {
    "total_debt": "Total debt",
    "cash": "Cash and short-term investments",
    "cash_only": "Cash and cash equivalents",
    "goodwill": "Goodwill",
    "inventory": "Inventory",
    "total_assets": "Total assets",
}
STOPPED = 370  # days with no figure on any balance sheet: one filed yearly is never this old
_FINISHED = ("InventoryFinishedGoodsNetOfReserves", "InventoryFinishedGoods")
_UNFINISHED = (
    "InventoryRawMaterialsNetOfReserves", "InventoryRawMaterials", "InventoryWorkInProcessNetOfReserves",
    "InventoryWorkInProcess", "InventoryRawMaterialsAndSuppliesNetOfReserves",
    "InventoryRawMaterialsAndSupplies", "InventoryPartsAndComponentsNetOfReserves",
    "OtherInventoryNetOfReserves", "OtherInventorySupplies",
)  # fmt: skip
# Those read straight from one line of the balance sheet.
ONE_LINE = {"goodwill": "Goodwill", "inventory": "InventoryNet", "total_assets": "Assets"}
WHAT_COUNTS = {
    "total_debt": "Borrowings and finance leases together; operating leases are not in it.",
    "cash": "Cash with the investments that can be sold within a year.",
    "cash_only": "Cash alone, without any investments.",
    "goodwill": "What was paid for companies it bought, above the value of what they owned.",
    "inventory": "Goods made or bought and not yet sold, with the materials for them.",
    "total_assets": "Everything it owns or is owed, at the value in its accounts.",
}
# Lines the ratings make no use of, so the rules' reader has no name for them. The first tag with
# the newest figure is read.
MORE_LINES: dict[str, tuple[str, ...]] = {
    "gross_profit": ("GrossProfit",),
    "research_spending": (
        "ResearchAndDevelopmentExpense",
        "ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost",
        "ResearchAndDevelopmentExpenseSoftwareExcludingAcquiredInProcessCost",
    ),
    "buybacks": ("PaymentsForRepurchaseOfCommonStock", "PaymentsForRepurchaseOfEquity"),
    "loan_losses": (
        "ProvisionForLoanLeaseAndOtherLosses",
        "ProvisionForLoanAndLeaseLosses",
        "ProvisionForLoanLossesExpensed",
    ),
    # Some banks (Bank of America) file it only in two parts: for the loans they have made, and
    # for those they have promised.
    "_loans_made": (
        "FinancingReceivableExcludingAccruedInterestCreditLossExpenseReversal",
        "FinancingReceivableCreditLossExpenseReversal",
    ),
    "_loans_promised": ("OffBalanceSheetCreditLossLiabilityCreditLossExpenseReversal",),
    "share_count": (*AVERAGE["diluted_shares"], *BASIC_SHARES_TAGS),
    # One of these is the whole of it; two in the same year are two parts of it (`_repaid`).
    "debt_repaid": (
        "RepaymentsOfDebt",
        "RepaymentsOfLongTermDebt",
        "RepaymentsOfOtherLongTermDebt",
        "RepaymentsOfLongTermDebtAndCapitalSecurities",
        "RepaymentsOfDebtAndCapitalLeaseObligations",
        "RepaymentsOfSeniorDebt",
        "RepaymentsOfUnsecuredDebt",
        "RepaymentsOfNotesPayable",
        "RepaymentsOfSecuredDebt",
        "RepaymentsOfConvertibleDebt",
        "RepaymentsOfOtherDebt",
        "RepaymentsOfBankDebt",
        "RepaymentsOfSubordinatedDebt",
        "RepaymentsOfDebtMaturingInMoreThanThreeMonths",
    ),
}
# Worked out from two filed lines of the same period: a profit over the sales it came from.
MARGIN_OF = {
    "gross_margin": "gross_profit",
    "operating_margin": "operating_income",
    "net_margin": "net_income",
}
# In shares of the day, so a split since a figure was filed has to be allowed for.
SPLIT_DOWN, SPLIT_UP = frozenset(PER_SHARE_ITEMS), frozenset({"share_count"})
THREE_FOR_TWO = 0.02
MOST_FOR_ONE = 20  # above it, a filing's own slip rather than a split
# Averages: the quarters' don't add up to the year's.
_NOT_SUMS = SPLIT_DOWN | SPLIT_UP
# The items that can be asked for, in plain words: filed income and cash-flow lines, those worked
# out from them, and the balances above.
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
    "debt_repaid": "Debt repaid",
    "gross_profit": "Gross profit",
    "research_spending": "Research and development",
    "free_cash_flow": "Free cash flow",
    "buybacks": "Spending on buying back its own shares",
    "share_count": "Share count (the average over the period)",
    "loan_losses": "Money set aside for bad loans",
    "gross_margin": "Gross margin",
    "operating_margin": "Operating margin",
    "net_margin": "Net margin",
    **BALANCES,
}
WHAT_IT_IS = {
    "free_cash_flow": "Cash from operations less capital spending.",
    "debt_repaid": "The cash flow statement's line for paying back long-term debt. Short-term"
    " borrowing and credit lines paid back aren't in it, and debt is often paid back with new"
    " borrowing, so what is owed can fall by less.",
    "share_count": "In today's shares, with those that options and the like could add.",
    "loan_losses": "The filings call it the provision for credit losses.",
    "gross_margin": "Gross profit over revenue.",
    "operating_margin": "Operating income over revenue.",
    "net_margin": "Net income over revenue.",
}


@dataclass(frozen=True)
class Period:
    start: date
    end: date
    value: float
    filed: date
    accession: str
    worked_out: bool = False
    how: str = "the year less its first nine months"


class Filed(Financials):
    """The rules' reader with the splits it has no need of: one from before the last few years,
    and three new shares for two. A share count filed again for the same period shows them."""

    def __init__(self, facts: dict[str, Any], *, as_of: date, **how: Any):
        super().__init__(facts, as_of=as_of, **how)
        # Years read from a filing's own statement, for a line the company gives a name of its own.
        self.from_text: dict[str, list[Period]] = {}
        # Quarters after the last one in SEC's figures, from a statement in a newer filing.
        self.newer: dict[str, list[Period]] = {}
        # Those already known, as the change between two filings.
        base = super()._split_factor
        self._older: list[tuple[date, date, float]] = []
        named = facts.get("facts", {}).get("us-gaap") or {}
        told = []
        for tag in (*AVERAGE["diluted_shares"], *BASIC_SHARES_TAGS):
            rows = ((named.get(tag) or {}).get("units") or {}).get("shares") or []
            for first, last, ratio in _refiled(rows, as_of):
                told.append((first, last, ratio / (base(first, as_of) / base(last, as_of))))
        # The filings closest together first: a pair further apart can hold two splits.
        for first, last, ratio in sorted(told, key=lambda x: (x[1] - x[0], x[1])):
            near = [x for x in self._older if max(first, x[0]) < min(last, x[1])]
            if near and abs(ratio / math.prod(x[2] for x in near) - 1) <= THREE_FOR_TWO:
                continue
            for a, b, size in near:
                if first <= a and b <= last:
                    ratio /= size
            size = 1.5 if abs(ratio / 1.5 - 1) <= THREE_FOR_TWO else _split_ratio(ratio)
            if size is None or size == 1.0 or not 1 / MOST_FOR_ONE <= size <= MOST_FOR_ONE:
                continue
            # Every pair that shows one split holds the day it came in.
            for n, (a, b, known) in enumerate(self._older):
                if abs(size / known - 1) <= THREE_FOR_TWO and max(first, a) < min(last, b):
                    self._older[n] = (max(first, a), min(last, b), known)
                    break
            else:
                self._older.append((first, last, size))

    def _split_factor(self, filed: date, up_to: date) -> float:
        factor = super()._split_factor(filed, up_to)
        for first, last, size in self._older:
            if filed <= first and last <= up_to:
                factor *= size
        return factor


def _stored(
    conn: sqlite3.Connection, raw_dir: Path, cik: int, only: frozenset[str] | set[str] = frozenset()
) -> dict[str, Any] | None:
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
    if not isinstance(found, dict):
        return None
    if only:
        lines = (found.get("facts") or {}).get("us-gaap") or {}
        found["facts"] = {"us-gaap": {t: v for t, v in lines.items() if t in only}}
    return found


def facts_of(
    conn: sqlite3.Connection,
    raw_dir: Path,
    cik: int,
    *,
    today: date,
    older: Sequence[int] = (),
    reit: bool = False,
    splits: dict[date, float] | None = None,
    only: Sequence[str] = (),
) -> Financials | None:
    """The newest stored company-facts file, read as of today, with the figures the company
    filed under its older SEC numbers. `only` keeps the lines these items are read from, which
    is quicker when hundreds of companies are read."""
    only = [*only, *(("_loans_made", "_loans_promised") if "loan_losses" in only else ())]
    kept = {t for i in only for t in (*MORE_LINES.get(i, ()), *FLOW.get(i, ()))}
    kept |= set(REIT_REVENUE) if "revenue" in only else set()
    facts = _stored(conn, raw_dir, cik, kept)
    for old in older:
        before = _stored(conn, raw_dir, old, kept)
        if before is not None:
            facts = merge_company_facts(facts, before) if facts is not None else before
    if facts is None:
        return None
    known = splits or {}
    try:
        return Filed(
            facts,
            as_of=today,
            reit=reit,
            split_factor=lambda after, up_to: split_factor_after(known, after, up_to=up_to),
        )
    except (ValueError, KeyError, TypeError, AttributeError):
        return None


def _nine_months(start: date, end: date) -> bool:
    return 260 <= (end - start).days <= 285


def _tags(fin: Financials, item: str) -> tuple[str, ...]:
    return MORE_LINES.get(item) or fin._flow_tags(item)


def quarters(fin: Financials, item: str) -> list[Period]:
    """An item's quarters, oldest first, all from one tag: the one with the newest quarter."""
    found = _quarters_of(fin, fin._candidates(_tags(fin, item)), item)
    return [*found, *getattr(fin, "newer", {}).get(item, ())]


# Cash flows are filed for the year so far, so a second or third quarter is what that grew by.
_SO_FAR = (
    ((165, 195), (80, 100), "the first six months less the first three"),
    ((250, 285), (165, 195), "the first nine months less the first six"),
)


def _from_the_year_so_far(facts: Sequence[Any], found: dict[date, Period]) -> None:
    for whole, part, how in _SO_FAR:
        for f in facts:
            if f.end in found or not whole[0] <= (f.end - f.start).days <= whole[1]:
                continue
            first = next(
                (
                    g
                    for g in facts
                    if abs((g.start - f.start).days) <= 7
                    and part[0] <= (g.end - g.start).days <= part[1]
                ),
                None,
            )
            if first is not None:
                found[f.end] = Period(
                    first.end, f.end, f.value - first.value, f.filed, f.accn, True, how
                )


def _quarters_of(fin: Financials, tags: Sequence[str], item: str = "") -> list[Period]:
    best: list[Period] = []
    for tag in tags:
        facts = [f for f in fin._facts(tag) if f.start]
        found = {
            f.end: Period(f.start, f.end, f.value, f.filed, f.accn)
            for f in facts
            if _is_quarter(f.start, f.end)
        }
        if item not in _NOT_SUMS:  # quarters' per-share figures don't add up to the year's
            _from_the_year_so_far(facts, found)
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


def _annual(fin: Financials, item: str) -> list[Value]:
    """The fiscal years of one tag, oldest first: for the lines above, as the rules' reader does
    for its own."""
    if item not in MORE_LINES:
        return fin.annual(item)
    best: list[Value] = []
    for tag in fin._candidates(MORE_LINES[item]):
        mine = [
            Value(item, f.value, tag, f.end, f.filed, f.start, f.accn)
            for f in fin._facts(tag)
            if f.start and _is_annual(f.start, f.end)
        ]
        if mine and (not best or mine[-1].end > best[-1].end):
            best = mine
    return best


def years(fin: Financials, item: str) -> list[Period]:
    """An item's fiscal years, oldest first. Some companies (Amazon) also file the twelve months
    up to every quarter: those are left out, so no two years overlap."""
    if told := getattr(fin, "from_text", {}).get(item):
        return list(told)
    filed = _annual(fin, item)
    found = [
        Period(v.start, v.end, v.value, v.filed, v.accn)
        for v in sorted(filed, key=lambda v: v.end, reverse=True)
        if v.start
    ]
    if not found:
        return []
    # A fiscal year starts on the day the newest nine months to date were counted from.
    tag = filed[-1].tag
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


def taxed(fin: Financials, by: str) -> dict[date, tuple[float, float]]:
    """Profit before tax, and the share of it paid in tax, by period. Only where the two and the
    net income fit together: some companies file only the profit made at home on this line. None
    for a period without a profit, where the share means nothing."""
    read = quarters if by == "quarter" else years
    before = {p.end: p.value for p in read(fin, "pretax_income")}
    net = {p.end: p.value for p in read(fin, "net_income")}
    out = {}
    for p in read(fin, "income_tax"):
        whole = before.get(p.end, 0.0)
        if whole <= 0 or p.value < 0 or net.get(p.end, 0.0) <= 0:
            continue
        if abs(whole - p.value - net[p.end]) <= NEARLY * whole:
            out[p.end] = (whole, p.value / whole)
    return out


def owed(fin: Financials, held: list[Period]) -> dict[date, tuple[float, float]]:
    """Total debt split into borrowings and finance leases, for the days whose leases are filed on
    a line of their own."""
    leases = _leases(fin)
    out = {}
    for p in held:
        lines = fin._debt_lines(p.end)
        if lines is None or lines.end != p.end or p.value - lines.value <= 0:
            continue
        # The part due within a year is often inside the debt line (Delta), so what is left of the
        # total can be less than all the leases: those are filed too, at least once a year.
        near = [d for d in leases if timedelta(0) <= p.end - d <= timedelta(days=380)]
        leased = max(p.value - lines.value, leases[max(near)] if near else 0.0)
        if leased < p.value:
            out[p.end] = (p.value - leased, leased)
    return out


_ALONE = "CashAndCashEquivalentsAtCarryingValue"
_WITH_HELD = "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"


def _cash_on(fin: Financials, tag: str) -> dict[date, float]:
    return {f.end: f.value for f in fin._facts(tag) if not f.start}


def held_too(fin: Financials) -> bool:
    """Whether this company's cash is counted with cash it may not spend: when that is all there
    is for its newest balance sheet, or for most. One answer for its years and its quarters."""
    alone, with_held = _cash_on(fin, _ALONE), _cash_on(fin, _WITH_HELD)
    days = {
        p.end
        for read in (years, quarters)
        for p in (read(fin, "revenue") or read(fin, "net_income"))[-MOST_BALANCES:]
    }
    known = [d for d in days if d in alone or d in with_held]
    only = [d for d in known if d not in alone]
    return bool(only) and (max(known) in only or len(only) * 2 > len(known))


def _leases(fin: Financials) -> dict[date, float]:
    """All the finance leases on each day they are filed for: the whole, or its two parts."""
    whole = {f.end: f.value for f in fin._facts("FinanceLeaseLiability") if not f.start}
    now, later = (
        {f.end: f.value for f in fin._facts(f"FinanceLeaseLiability{when}") if not f.start}
        for when in ("Current", "Noncurrent")
    )
    return {**{d: now[d] + later[d] for d in now.keys() & later.keys()}, **whole}


def of_sales(profit: float, revenue: float | None) -> bool:
    """Whether a margin can be made of these. A bank that kept more than it took in has filed only
    part of its revenue on this line."""
    return revenue is not None and revenue > 0 and profit < revenue


def net_margin(fin: Financials) -> tuple[date, float, float] | None:
    """The end of the latest twelve months filed, with their net income and revenue."""
    net, revenue = fin.ttm("net_income"), fin.ttm("revenue")
    if (
        net is None
        or revenue is None
        or net.end != revenue.end
        or not of_sales(net.value, revenue.value)
    ):
        return None
    return net.end, net.value, revenue.value


@dataclass(frozen=True)
class Dividend:
    year: date
    filed: date
    total: float
    each: float | None = None  # for one share
    of_profit: float | None = None
    rate: float | None = None  # against today's price


_EACH = ("CommonStockDividendsPerShareDeclared", "CommonStockDividendsPerShareCashPaid")


def dividend(fin: Financials) -> Dividend | None:
    """The newest full year's dividend. The figure for one share is kept only when it fits the
    total paid: some companies file a quarter's under the year's dates."""
    paid = years(fin, "dividends_paid")
    if not paid or paid[-1].value <= 0:
        return None
    last = paid[-1]
    net = next((p.value for p in years(fin, "net_income") if p.end == last.end), None)
    eps = next((p.value for p in years(fin, "diluted_eps") if p.end == last.end), None)
    each = None
    if net and eps and net > 0 and eps > 0:
        for tag in _EACH:
            for f in fin._facts(tag):
                same = f.start and _is_annual(f.start, f.end) and f.end == last.end
                if same and f.value > 0 and abs(last.value / f.value / (net / eps) - 1) <= NEARLY:
                    each = f.value
    return Dividend(
        last.end, last.filed, last.value, each, last.value / net if net and net > 0 else None
    )


NEARLY = 0.1  # shares move over a year, and what is declared in it isn't all paid in it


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
    if item in ONE_LINE:
        filed = {f.end: f for f in fin._facts(ONE_LINE[item]) if not f.start}
        if item == "inventory":
            # A company that buys its goods ready to sell can file them as finished (Nike). Beside
            # a line for materials or work under way they are only a part of the whole.
            some = {d for t in _UNFINISHED for d in _cash_on(fin, t)}
            for f in (f for t in _FINISHED for f in fin._facts(t)):
                if not f.start and f.end not in some:
                    filed.setdefault(f.end, f)
        for end in ends[-MOST_BALANCES:]:
            near = min(filed, key=lambda d: abs((d - end).days), default=None)
            if near is not None and abs((near - end).days) <= WEEKS_OFF:
                f = filed[near]
                found[near] = Period(near, near, f.value, f.filed, f.accn)
        if not found or (ends[-1] - max(found)).days > STOPPED:
            return []
        return [found[end] for end in sorted(found)]
    for end in ends[-MOST_BALANCES:]:
        value = fin.latest(item, near=end)
        if value is not None and abs((value.end - end).days) <= WEEKS_OFF:
            found[value.end] = Period(value.end, value.end, value.value, value.filed, value.accn)
    if item == "cash":
        found = {d: replace(p, value=p.value - _twice(fin, d, p.value)) for d, p in found.items()}
    if item in ("cash", "cash_only"):
        found = _one_kind_of_cash(fin, found)
    return [found[end] for end in sorted(found)]


_WITH_INVESTED = "CashCashEquivalentsAndShortTermInvestments"
_INVESTED = (
    "ShortTermInvestments",
    "MarketableSecuritiesCurrent",
    "AvailableForSaleSecuritiesDebtSecuritiesCurrent",
)
_OTHER_CURRENT = (
    ("AccountsReceivableNetCurrent", "ReceivablesNetCurrent"),
    ("InventoryNet",),
)


def _twice(fin: Financials, day: date, both: float) -> float:
    """Investments counted twice in cash with investments: they can be inside the cash line
    already (Target's). The filing's own sum of the two says so, or its current assets, which
    can't be less than what is in them."""
    cash = both - (invested := _first_on(fin, _INVESTED, day))
    if not invested or all(
        abs(_first_on(fin, (tag,), day) - cash) > 1 for tag in (_ALONE, _WITH_HELD, "Cash")
    ):
        return 0.0  # they aren't in the figure at all
    if day in (whole := _cash_on(fin, _WITH_INVESTED)):
        return invested if abs(whole[day] - cash) <= abs(whole[day] - both) else 0.0
    current = _first_on(fin, ("AssetsCurrent",), day)
    rest = sum(_first_on(fin, tags, day) for tags in _OTHER_CURRENT)
    return invested if current and both + rest > current * 1.001 else 0.0


def _first_on(fin: Financials, tags: Sequence[str], day: date) -> float:
    return next((held[day] for t in tags if day in (held := _cash_on(fin, t))), 0.0)


def _one_kind_of_cash(fin: Financials, found: dict[date, Period]) -> dict[date, Period]:
    """The same days with cash counted one way on all of them. Some balance sheets are filed only
    with restricted cash in the figure (Lennar's quarters), and a change between the two kinds
    would be a change that never happened."""
    alone, with_held = _cash_on(fin, _ALONE), _cash_on(fin, _WITH_HELD)
    if not held_too(fin):
        return {d: p for d, p in found.items() if d in alone or d not in with_held}
    return {
        d: replace(p, value=p.value + with_held[d] - alone.get(d, with_held[d]))
        for d, p in found.items()
        if d in with_held
    }


def periods(fin: Financials, item: str, by: str) -> list[Period]:
    """An item's quarters or years, oldest first, in today's shares when it is a count of them or
    a figure for one."""
    if item in BALANCES:
        return balances(fin, item, by)
    if item == "free_cash_flow":
        return _free_cash(fin, by)
    if item in MARGIN_OF:
        return _margins(fin, MARGIN_OF[item], by)
    if item == "loan_losses":
        return _loan_losses(fin, by)
    if item == "debt_repaid":
        return _repaid(fin, by)
    found = (quarters if by == "quarter" else years)(fin, item)
    if item in SPLIT_DOWN:
        return [replace(p, value=p.value / fin._split_factor(p.filed, fin.as_of)) for p in found]
    if item in SPLIT_UP:
        return [
            replace(p, value=p.value * fin._split_factor(p.filed, fin.as_of))
            for p in _in_scale(fin, found, by)
        ]
    return found


def _paired(fin: Financials, a: str, b: str, by: str) -> list[tuple[Period, Period]]:
    """Two items' figures for the same periods, oldest first."""
    read = quarters if by == "quarter" else years
    others = {p.end: p for p in read(fin, b)}
    return [
        (p, others[p.end])
        for p in read(fin, a)
        if p.end in others and abs((others[p.end].start - p.start).days) <= 7
    ]


def _free_cash(fin: Financials, by: str) -> list[Period]:
    return [
        replace(made, value=made.value - spent.value, filed=max(made.filed, spent.filed))
        for made, spent in _paired(fin, "operating_cash_flow", "capital_spending", by)
    ]


# A company's one line for its long-term debt. The rest are a kind of it: with none of these, the
# others may be on lines of the company's own, which SEC's figures leave out.
_ALL_OF_IT = frozenset(MORE_LINES["debt_repaid"][:5])


def _repaid(fin: Financials, by: str) -> list[Period]:
    """Debt paid back in each period. A company can change which line it files this on, and some
    file one for each kind of debt: a period with two of them has no one figure, so only what
    comes after the last of those is given."""
    lines: dict[date, dict[str, Period]] = {}
    for tag in MORE_LINES["debt_repaid"]:
        if by == "quarter":
            found = _quarters_of(fin, fin._candidates((tag,)), "debt_repaid")
        else:
            found = [
                Period(f.start, f.end, f.value, f.filed, f.accn)
                for f in fin._facts(tag)
                if f.start and _is_annual(f.start, f.end)
            ]
        for p in found:
            lines.setdefault(p.end, {})[tag] = p
    out: list[Period] = []
    for end in sorted(lines):
        paid = [p for p in lines[end].values() if p.value] or list(lines[end].values())[:1]
        if len({p.value for p in paid}) > 1 or not _ALL_OF_IT & lines[end].keys():
            out = []
        else:
            out.append(paid[0])
    newest = [p.end for item in ("net_income", "revenue") for p in periods(fin, item, by)[-1:]]
    return out if out and out[-1].end >= max(newest, default=out[-1].end) else []


def _loan_losses(fin: Financials, by: str) -> list[Period]:
    read = quarters if by == "quarter" else years
    whole, made = read(fin, "loan_losses"), read(fin, "_loans_made")
    if whole and (not made or whole[-1].end >= made[-1].end) or not made:
        return whole
    if not read(fin, "_loans_promised"):
        return made
    return [
        replace(
            a,
            value=a.value + b.value,
            filed=max(a.filed, b.filed),
            worked_out=True,
            how="for the loans made plus those promised",
        )
        for a, b in _paired(fin, "_loans_made", "_loans_promised", by)
    ]


def _margins(fin: Financials, profit: str, by: str) -> list[Period]:
    return [
        replace(kept, value=kept.value / sold.value, filed=max(kept.filed, sold.filed))
        for kept, sold in _paired(fin, profit, "revenue", by)
        if of_sales(kept.value, sold.value)
    ]


def _in_scale(fin: Financials, counts: list[Period], by: str) -> list[Period]:
    """The share counts that fit the profit for the period and for each share. A few are filed in
    thousands or millions (McDonald's: 711.1 for 711.1 million), which that shows."""
    read = quarters if by == "quarter" else years
    net = {p.end: p.value for p in read(fin, "net_income")}
    each = {p.end: p for p in read(fin, "diluted_eps")}
    out = []
    for p in counts:
        eps, kept = each.get(p.end), net.get(p.end)
        if eps is not None and kept and abs(eps.value) >= 0.1:
            # Filed at different times, the two can be on either side of a split.
            shares = kept / eps.value * fin._split_factor(eps.filed, fin.as_of)
            now = p.value * fin._split_factor(p.filed, fin.as_of)
            scale = next((x for x in (1, 1e3, 1e6) if abs(now * x / shares - 1) <= NEARLY), None)
            if scale is None:
                continue
            p = replace(p, value=p.value * scale)
        elif p.value < 1e6:
            continue
        out.append(p)
    return out


MOST_BALANCES = 12
WEEKS_OFF = 10  # a year of whole weeks can start or end this many days off the calendar's


def _same_day(a: date, b: date) -> bool:
    """About the same day of the year."""
    off = abs((a - b).days) % 365.25
    return min(off, 365.25 - off) <= WEEKS_OFF
