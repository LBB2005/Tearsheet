"""Financial statement normalization (design item 22, Technical Plan §3 step 3).

Maps SEC company-facts XBRL tags to standard line items. Each item lists its tags in order of
preference; the first tag with current values is used, and the tag is kept with each value.
The company and every peer go through the same list. A change to the list raises
METHOD_CODE_VERSION.

* Flow items (revenue, profit, cash flow) are trailing 12 months: the latest fiscal year,
  plus this year to date, minus last year's same period.
* Balance items are the latest reported value; "a year ago" is the value about 12 months
  before it.
* Point in time: only facts filed on or before the run date are used, and for each period the
  latest such filing wins, so later restatements are recorded but not used for earlier dates.
  Proxy and information statements are left out: their pay-versus-performance tables tag a
  year's net income, often rounded, and being filed after the 10-K they would otherwise win.
* Splits: share counts are multiplied, and per-share values divided, by every split between
  the fact's filing date and the price date.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from tearsheet.debt import (
    ALL_LONG_TERM,
    DEBT_TAGS,
    LEASE_TAGS,
    LONG_TERM,
    debt_lines,
    finance_leases,
)

# Standard items and their tags, in order of preference. FLOW items are durations summed to
# trailing 12 months; AVERAGE items are durations read for the latest period (weighted share
# counts, per-share figures); BALANCE items are instants.
FLOW: dict[str, tuple[str, ...]] = {
    # Total revenue first: a bank's or broker's net of interest expense, then the income
    # statement's total. Revenue from contracts with customers is only part of the total for
    # a company with rent, interest, premiums or investment income (Berkshire, MetLife, REITs),
    # so it is used only where a company tags no total.
    "revenue": (
        "RevenuesNetOfInterestExpense",
        "Revenues",
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "RevenueFromContractWithCustomerIncludingAssessedTax",
        "SalesRevenueNet",
    ),
    "cost_of_revenue": (
        "CostOfRevenue",
        "CostOfGoodsAndServicesSold",
        "CostOfGoodsSold",
        "CostOfGoodsAndServiceExcludingDepreciationDepletionAndAmortization",
    ),
    "gross_profit_reported": ("GrossProfit",),
    "operating_income": ("OperatingIncomeLoss",),
    "net_income": ("NetIncomeLoss", "ProfitLoss"),
    "net_income_common": ("NetIncomeLossAvailableToCommonStockholdersBasic", "NetIncomeLoss"),
    "pretax_income": (
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments",
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesDomestic",
    ),
    "income_tax": ("IncomeTaxExpenseBenefit",),
    "interest_expense": (
        "InterestExpense",
        "InterestExpenseNonoperating",
        "InterestExpenseDebt",
        "InterestAndDebtExpense",
    ),
    # Interest for a company that files no interest expense: the cash paid, and interest expense
    # less interest income (below zero when it is a cost).
    "interest_paid": ("InterestPaidNet", "InterestPaid"),
    "net_interest": ("InterestIncomeExpenseNet", "InterestIncomeExpenseNonoperatingNet"),
    "depreciation_amortization": (
        "DepreciationDepletionAndAmortization",
        "DepreciationAmortizationAndAccretionNet",
        "DepreciationAndAmortization",
        "Depreciation",
    ),
    "operating_cash_flow": (
        "NetCashProvidedByUsedInOperatingActivities",
        "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
    ),
    "capital_spending": (
        "PaymentsToAcquirePropertyPlantAndEquipment",
        "PaymentsToAcquireProductiveAssets",
    ),
    "dividends_paid": ("PaymentsOfDividends", "PaymentsOfDividendsCommonStock"),
    "stock_based_pay": ("ShareBasedCompensation", "AllocatedShareBasedCompensationExpense"),
    "operating_lease_cost": ("OperatingLeaseCost", "OperatingLeaseExpense"),
    # Per-share; trailing 12 months the same way (the four quarters' figures add up closely).
    "diluted_eps": ("EarningsPerShareDiluted",),
}
# A REIT's rent is lease income, which is not revenue from contracts with customers. Most REITs
# tag a total; one that tags none files its rent only as lease income (Camden's "Property
# revenues" is OperatingLeaseLeaseIncome, its $15M of contract revenue is fee income), and
# contract revenue alone read $15M for $1.55B. So for a REIT with no total, revenue is the
# largest of its lease income and contract revenue for the newest period: the main line. The
# larger, not the sum: a REIT may tag its whole revenue as contract revenue, rent included
# (Alexandria). Lease income is left out for other companies: a bank's or a utility's small
# lease income is no stand-in for revenue, and other companies' totals already include it.
TOTAL_REVENUE_TAGS = ("RevenuesNetOfInterestExpense", "Revenues")
REIT_REVENUE: tuple[str, ...] = (
    *TOTAL_REVENUE_TAGS,
    "LeaseIncome",
    "OperatingLeaseLeaseIncome",
    "OperatingLeasesIncomeStatementLeaseRevenue",
    *(t for t in FLOW["revenue"] if t not in TOTAL_REVENUE_TAGS),
)
AVERAGE: dict[str, tuple[str, ...]] = {
    "diluted_shares": (
        "WeightedAverageNumberOfDilutedSharesOutstanding",
        "WeightedAverageNumberOfShareOutstandingBasicAndDiluted",
    ),
}
# A company with nothing that would add shares (no options or convertibles) may file only its
# basic average count, as Exxon does. That count is used as the diluted count only for a
# period whose basic and diluted earnings per share are filed and match.
BASIC_SHARES_TAGS = ("WeightedAverageNumberOfSharesOutstandingBasic",)
BASIC_EPS_TAGS = ("EarningsPerShareBasic",)
EPS_MATCH = 0.005  # half a cent
BALANCE: dict[str, tuple[str, ...]] = {
    "total_assets": ("Assets",),
    "common_equity": ("StockholdersEquity",),
    "total_equity": (
        "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
        "StockholdersEquity",
    ),
    "minority_interest": ("MinorityInterest",),
    "preferred_stock": ("PreferredStockValue", "PreferredStockValueOutstanding"),
    "cash_only": (
        "CashAndCashEquivalentsAtCarryingValue",
        "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
        "Cash",
    ),
    "short_term_investments": (
        "ShortTermInvestments",
        "MarketableSecuritiesCurrent",
        "AvailableForSaleSecuritiesDebtSecuritiesCurrent",
    ),
    "lease_liability_total": ("OperatingLeaseLiability",),
    "lease_liability_current": ("OperatingLeaseLiabilityCurrent",),
    "lease_liability_noncurrent": ("OperatingLeaseLiabilityNoncurrent",),
    "right_of_use_assets": ("OperatingLeaseRightOfUseAsset",),
}
DEI_BALANCE: dict[str, tuple[str, ...]] = {
    "shares_outstanding": ("EntityCommonStockSharesOutstanding",),
}
SHARE_ITEMS = {"diluted_shares", "shares_outstanding"}
# A share count filed again is taken as split when it changed by a whole number, this closely.
SPLIT_MATCH = 0.02
MAX_SPLIT = 50
UNITS_CHECKED = timedelta(days=800)
PER_SHARE_ITEMS = {"diluted_eps"}

# Share counts filed in the wrong scale: McDonald's 2025-26 reports give 711.1 diluted shares
# where they mean 711.1 million. A count is checked against net income ÷ diluted earnings per
# share for the same period, and multiplied by a thousand or a million when that brings it
# inside the band and the count as filed is outside it.
SHARE_SCALES = (1_000.0, 1_000_000.0)
SHARE_CHECK_BAND = (0.5, 2.0)
DILUTED_INCOME_TAGS = (
    "NetIncomeLossAvailableToCommonStockholdersDiluted",
    "NetIncomeLossAvailableToCommonStockholdersBasic",
    "NetIncomeLoss",
)

# Proxy and information statements (DEF 14A, DEFA14A, PRE 14C...): their pay-versus-performance
# tables tag a year's net income, often rounded (JPMorgan's 2025 proxy gives $57,000 million for
# the 10-K's $57,048 million). Their facts are left out.
PROXY_FORM_KINDS = ("14A", "14C")

YEAR = timedelta(days=365)
YEAR_TOLERANCE = timedelta(days=45)
# A tag whose newest value is this much older than the newest value of any tag for the
# item is stale (a tag the company stopped using).
STALE_TAG = timedelta(days=400)
# Balance sheet lines dated this close together are from one balance sheet (a 52-week year's
# last day and the month's).
SAME_DATE = timedelta(days=10)


def _days(start: date, end: date) -> int:
    return (end - start).days


def _is_annual(start: date, end: date) -> bool:
    return 340 <= _days(start, end) <= 390


def _is_quarter(start: date, end: date) -> bool:
    return 80 <= _days(start, end) <= 100


@dataclass(frozen=True)
class Value:
    item: str
    value: float
    tag: str
    end: date
    filed: date
    start: date | None = None
    accn: str = ""

    def scaled(self, factor: float) -> Value:
        return Value(
            self.item, self.value * factor, self.tag, self.end, self.filed, self.start, self.accn
        )


@dataclass(frozen=True)
class _Fact:
    start: date | None
    end: date
    value: float
    filed: date
    accn: str


def _is_proxy(row: dict[str, Any]) -> bool:
    """A fact from a proxy or information statement (DEF 14A, PRE 14C and the like)."""
    form = str(row.get("form") or "")
    return any(kind in form for kind in PROXY_FORM_KINDS)


def _parse_rows(rows: list[dict[str, Any]], as_of: date) -> list[_Fact]:
    """Facts filed by the run date, from reports rather than proxy statements; for each
    period, the latest such filing."""
    best: dict[tuple[date | None, date], _Fact] = {}
    for row in rows:
        filed = date.fromisoformat(row["filed"])
        if filed > as_of or row.get("val") is None or _is_proxy(row):
            continue
        start = date.fromisoformat(row["start"]) if row.get("start") else None
        end = date.fromisoformat(row["end"])
        fact = _Fact(start, end, float(row["val"]), filed, row.get("accn", ""))
        key = (start, end)
        if key not in best or (fact.filed, fact.accn) > (best[key].filed, best[key].accn):
            best[key] = fact
    return sorted(best.values(), key=lambda f: (f.end, f.start or f.end))


def _refiled(rows: list[dict[str, Any]], as_of: date) -> list[tuple[date, date, float]]:
    """(filed, filed again, new ÷ old) for each period a later report states again."""
    periods: dict[tuple[str, str], list[tuple[date, float]]] = {}
    for row in rows:
        filed = date.fromisoformat(row["filed"])
        if filed <= as_of and row.get("start") and row.get("val") and not _is_proxy(row):
            periods.setdefault((row["start"], row["end"]), []).append((filed, float(row["val"])))
    out = []
    for filings in periods.values():
        filings.sort()
        for (first, old), (again, new) in zip(filings, filings[1:], strict=False):
            if first < again:
                out.append((first, again, new / old))
    return out


def _split_ratio(ratio: float) -> float | None:
    """1 for a share count that didn't change, or the whole-number split or reverse split it
    shows; None for a change of any other size."""
    whole = round(ratio if ratio >= 1 else 1 / ratio)
    clean = float(whole) if ratio >= 1 else 1 / whole
    return clean if whole <= MAX_SPLIT and abs(ratio / clean - 1) <= SPLIT_MATCH else None


def newest_period(company_facts: dict[str, Any], *, as_of: date) -> date | None:
    """The end of the newest period in a company-facts file (by total assets or revenue),
    counting only facts filed by the run date."""
    us_gaap = (company_facts.get("facts") or {}).get("us-gaap") or {}
    newest = None
    for tag in (*BALANCE["total_assets"], *FLOW["revenue"]):
        for rows in ((us_gaap.get(tag) or {}).get("units") or {}).values():
            for row in rows:
                if (
                    not row.get("end")
                    or not row.get("filed")
                    or row["filed"] > as_of.isoformat()
                    or _is_proxy(row)
                ):
                    continue
                end = date.fromisoformat(row["end"])
                newest = end if newest is None or end > newest else newest
    return newest


class Financials:
    """One company's normalized facts as of a run date. `reit` reads a REIT's revenue the
    REIT way (REIT_REVENUE)."""

    def __init__(
        self,
        company_facts: dict[str, Any],
        *,
        as_of: date,
        split_factor: Callable[[date, date], float] | None = None,
        reit: bool = False,
    ):
        self.as_of = as_of
        self.reit = reit
        self.name = company_facts.get("entityName", "")
        # Plain-language notes on any filed value the code put right (a share count's scale).
        self.corrections: list[str] = []
        self._recorded_splits = split_factor or (lambda after, up_to: 1.0)
        self._tags: dict[str, dict[str, list[_Fact]]] = {}
        refiled: list[tuple[date, date, float]] = []
        for ns in ("us-gaap", "dei"):
            for tag, entry in (company_facts.get("facts", {}).get(ns) or {}).items():
                units = entry.get("units") or {}
                rows = next((units[u] for u in ("USD", "shares", "USD/shares") if u in units), None)
                if rows is None and units:
                    rows = next(iter(units.values()))
                self._tags[tag] = {"facts": _parse_rows(rows or [], as_of)}
                if tag in AVERAGE["diluted_shares"] + BASIC_SHARES_TAGS:
                    refiled += _refiled(rows or [], as_of)
        self._unit_changes = self._unrecorded(refiled)

    # --- choosing a tag ---------------------------------------------------------------------

    def _facts(self, tag: str) -> list[_Fact]:
        entry = self._tags.get(tag)
        return entry["facts"] if entry else []

    def _company_latest(self) -> date | None:
        """The end of the company's newest reported period (by its total assets or revenue)."""
        if not hasattr(self, "_latest_cache"):
            ends = [
                self._facts(t)[-1].end
                for t in (*BALANCE["total_assets"], *FLOW["revenue"])
                if self._facts(t)
            ]
            self._latest_cache = max(ends) if ends else None
        return self._latest_cache

    def _candidates(self, tags: tuple[str, ...]) -> list[str]:
        """Tags with values, in order of preference, leaving out stale ones: a tag whose newest
        value is much older than the company's newest period (a tag it stopped using)."""
        present = [(t, self._facts(t)[-1].end) for t in tags if self._facts(t)]
        if not present:
            return []
        newest = max(end for _, end in present)
        company = self._company_latest()
        if company is not None:
            newest = max(newest, company)
        return [t for t, end in present if newest - end <= STALE_TAG]

    def _flow_tags(self, item: str) -> tuple[str, ...]:
        if item == "revenue" and self.reit:
            return REIT_REVENUE
        return FLOW.get(item, ())

    def _pick(self, item: str, at_newest: list[Value]) -> Value:
        """Of the values for the newest period (in order of preference), the one to use: the
        first, except a REIT's revenue with no total, which is the largest (REIT_REVENUE)."""
        best = at_newest[0]
        if item == "revenue" and self.reit and best.tag not in TOTAL_REVENUE_TAGS:
            best = max(at_newest, key=lambda v: v.value)
        return best

    # --- flow items -------------------------------------------------------------------------

    def _ttm_from(
        self, tag: str, ending_by: date | None, adjust: Callable[[_Fact], float] | None = None
    ) -> Value | None:
        """The last 12 months from one tag: a full year, a year plus this year to date minus
        last year's, or four quarters. `adjust` gives the value to add for each piece (a
        per-share figure in today's share units); without it, the value as filed."""
        amount = adjust or (lambda f: f.value)
        facts = [
            f for f in self._facts(tag) if f.start and (ending_by is None or f.end <= ending_by)
        ]
        if not facts:
            return None
        end = max(f.end for f in facts)
        at_end = [f for f in facts if f.end == end]
        annual = next((f for f in at_end if _is_annual(f.start, f.end)), None)
        if annual:
            return Value("", amount(annual), tag, end, annual.filed, annual.start, annual.accn)
        # This year to date + the last full year − last year's same period.
        for ytd in sorted(at_end, key=lambda f: f.start):
            years = [
                f
                for f in facts
                if _is_annual(f.start, f.end) and abs((ytd.start - f.end).days) <= 7
            ]
            if not years:
                continue
            year = years[-1]
            prior = [
                f
                for f in facts
                if f.start
                and abs((f.start - year.start).days) <= 7
                and abs((f.end - (end - YEAR)).days) <= 10
            ]
            if prior:
                value = amount(year) + amount(ytd) - amount(prior[-1])
                return Value("", value, tag, end, max(ytd.filed, year.filed), ytd.start, ytd.accn)
        # Four quarters in a row ending at `end`.
        quarters = [f for f in facts if _is_quarter(f.start, f.end)]
        chain, cursor = [], end
        for _ in range(4):
            q = next((f for f in reversed(quarters) if abs((f.end - cursor).days) <= 7), None)
            if q is None:
                return None
            chain.append(q)
            cursor = q.start - timedelta(days=1)
        return Value(
            "",
            sum(amount(q) for q in chain),
            tag,
            end,
            max(q.filed for q in chain),
            chain[-1].start,
        )

    def _ttm_item(
        self, item: str, ending_by: date | None, adjust: Callable[[_Fact], float] | None = None
    ) -> Value | None:
        tags = self._candidates(self._flow_tags(item))
        results = [v for v in (self._ttm_from(t, ending_by, adjust) for t in tags) if v]
        if not results:
            return None
        newest = max(v.end for v in results)
        best = self._pick(item, [v for v in results if v.end == newest])
        return Value(item, best.value, best.tag, best.end, best.filed, best.start, best.accn)

    def ttm(
        self,
        item: str,
        *,
        ending_by: date | None = None,
        adjust: Callable[[_Fact], float] | None = None,
    ) -> Value | None:
        """The last 12 months of a flow item. `adjust` is for per-share items only
        (per_share_ttm)."""
        if item == "gross_profit":
            reported = self._ttm_item("gross_profit_reported", ending_by)
            revenue = self._ttm_item("revenue", ending_by)
            if reported and (revenue is None or reported.end >= revenue.end):
                return Value(
                    "gross_profit", reported.value, reported.tag, reported.end, reported.filed
                )
            cost = self._ttm_item("cost_of_revenue", ending_by)
            if revenue and cost and cost.end == revenue.end:
                return Value(
                    "gross_profit",
                    revenue.value - cost.value,
                    f"{revenue.tag} − {cost.tag}",
                    revenue.end,
                    max(revenue.filed, cost.filed),
                )
            return None
        if item == "free_cash_flow":
            ocf = self._ttm_item("operating_cash_flow", ending_by)
            capex = self._ttm_item("capital_spending", ending_by)
            if ocf is None:
                return None
            spent = capex.value if capex and capex.end == ocf.end else 0.0
            tag = f"{ocf.tag} − {capex.tag}" if capex else ocf.tag
            return Value("free_cash_flow", ocf.value - spent, tag, ocf.end, ocf.filed)
        if item == "operating_income":
            reported = self._ttm_item("operating_income", ending_by)
            if reported is not None:
                return reported
            # Some companies (IBM, KLA) report no operating income line: EBIT is then
            # pre-tax income plus interest expense.
            pretax = self._ttm_item("pretax_income", ending_by)
            if pretax is None:
                return None
            interest = self._ttm_item("interest_expense", ending_by)
            add = interest.value if interest and interest.end == pretax.end else 0.0
            tag = (
                f"{pretax.tag} + {interest.tag}"
                if interest and interest.end == pretax.end
                else f"{pretax.tag} + 0 interest"
            )
            return Value("operating_income", pretax.value + add, tag, pretax.end, pretax.filed)
        if item == "interest_expense":
            return self._interest_expense(ending_by)
        if item in FLOW:
            return self._ttm_item(item, ending_by, adjust)
        raise KeyError(item)

    def _interest_expense(self, ending_by: date | None) -> Value | None:
        """Interest expense as filed. About 60 S&P 500 companies file none under its own name,
        only the interest they paid or a net figure (Charter, T-Mobile). Interest expense is at
        least the net figure and close to what was paid, so the larger of the two is used."""
        filed = self._ttm_item("interest_expense", ending_by)
        if filed and filed.value > 0:
            return filed
        paid = self._ttm_item("interest_paid", ending_by)
        net = self._ttm_item("net_interest", ending_by)
        others = [v for v in (paid, net and net.scaled(-1.0)) if v and v.value > 0]
        if others:
            newest = max(v.end for v in others)
            best = max((v for v in others if v.end == newest), key=lambda v: v.value)
            note = (
                "The filings' data gives no interest expense, so "
                + ("the interest paid" if best is paid else "net interest expense")
                + " over the past 12 months was used."
            )
            if ending_by is None and note not in self.corrections:
                self.corrections.append(note)
            return Value(
                "interest_expense",
                best.value,
                best.tag,
                best.end,
                best.filed,
                best.start,
                best.accn,
            )
        # Filed as a negative number by a company that writes its costs that way.
        return filed.scaled(-1.0) if filed and filed.value < 0 else filed

    def ttm_tags(self, tags: tuple[str, ...], *, item: str = "custom") -> Value | None:
        """Trailing 12 months for a tag list given at run time (the FFO tags in valuation.yaml)."""
        results = [v for v in (self._ttm_from(tag, None) for tag in self._candidates(tags)) if v]
        if not results:
            return None
        newest = max(v.end for v in results)
        best = next(v for v in results if v.end == newest)
        return Value(item, best.value, best.tag, best.end, best.filed, best.start, best.accn)

    def ttm_year_ago(self, item: str) -> Value | None:
        now = self.ttm(item)
        if now is None:
            return None
        earlier = self.ttm(item, ending_by=now.end - YEAR + YEAR_TOLERANCE)
        if earlier and abs((earlier.end - (now.end - YEAR)).days) <= YEAR_TOLERANCE.days:
            return earlier
        return None

    def annual(self, item: str) -> list[Value]:
        """Fiscal-year values, oldest first, from the preferred tag that has the latest year."""
        series: list[list[Value]] = []
        for tag in self._candidates(self._flow_tags(item)):
            years = [
                Value(item, f.value, tag, f.end, f.filed, f.start, f.accn)
                for f in self._facts(tag)
                if f.start and _is_annual(f.start, f.end)
            ]
            if years:
                series.append(years)
        if not series:
            return []
        newest = max(years[-1].end for years in series)
        at_newest = {years[-1].tag: years for years in series if years[-1].end == newest}
        best = self._pick(item, [years[-1] for years in at_newest.values()])
        return at_newest[best.tag]

    def growth(self, item: str, *, years: int) -> float | None:
        """Compound annual growth over `years` fiscal years."""
        series = self.annual(item)
        if len(series) < 2:
            return None
        latest = series[-1]
        target = latest.end - timedelta(days=round(365.25 * years))
        base = next((v for v in series if abs((v.end - target).days) <= 20), None)
        if base is None or base.value <= 0 or latest.value <= 0:
            return None
        return (latest.value / base.value) ** (1 / years) - 1

    # --- balance and average items ----------------------------------------------------------

    def _instant(self, item: str, tags: tuple[str, ...], near: date | None) -> Value | None:
        for tag in self._candidates(tags):
            facts = [f for f in self._facts(tag) if f.start is None]
            if near is not None:
                facts = [f for f in facts if abs((f.end - near).days) <= YEAR_TOLERANCE.days]
                facts.sort(key=lambda f: abs((f.end - near).days))
                pick = facts[0] if facts else None
            else:
                pick = facts[-1] if facts else None
                if pick and item in DEI_BALANCE:
                    # Companies with several share classes report one count per class.
                    same = [f for f in facts if f.end == pick.end and f.accn == pick.accn]
                    if len(same) > 1:
                        return Value(
                            item,
                            sum(f.value for f in same),
                            tag,
                            pick.end,
                            pick.filed,
                            None,
                            pick.accn,
                        )
            if pick:
                return Value(item, pick.value, tag, pick.end, pick.filed, None, pick.accn)
        return None

    def _latest_duration(self, item: str, tags: tuple[str, ...], near: date | None) -> Value | None:
        for tag in self._candidates(tags):
            facts = [
                f
                for f in self._facts(tag)
                if f.start and (_is_quarter(f.start, f.end) or _is_annual(f.start, f.end))
            ]
            if near is not None:
                facts = [f for f in facts if abs((f.end - near).days) <= YEAR_TOLERANCE.days]
                facts.sort(key=lambda f: (abs((f.end - near).days), _days(f.start, f.end)))
                pick = facts[0] if facts else None
            else:
                end = max((f.end for f in facts), default=None)
                at_end = sorted(
                    (f for f in facts if f.end == end), key=lambda f: _days(f.start, f.end)
                )
                pick = at_end[0] if at_end else None
            if pick:
                return Value(item, pick.value, tag, pick.end, pick.filed, pick.start, pick.accn)
        return None

    def _composite(self, item: str, near: date | None) -> Value | None:
        get = lambda name: self._instant(name, BALANCE[name], near)  # noqa: E731
        if item == "total_debt":
            return self._total_debt(near)
        if item == "lease_liabilities":
            total = get("lease_liability_total")
            if total:
                return Value(item, total.value, total.tag, total.end, total.filed)
            parts = [
                v for v in (get("lease_liability_current"), get("lease_liability_noncurrent")) if v
            ]
            if not parts:
                return None
            return Value(
                item,
                sum(p.value for p in parts),
                " + ".join(p.tag for p in parts),
                max(p.end for p in parts),
                max(p.filed for p in parts),
            )
        if item == "cash":
            parts = [v for v in (get("cash_only"), get("short_term_investments")) if v]
            if not parts:
                return None
            return Value(
                item,
                sum(p.value for p in parts),
                " + ".join(p.tag for p in parts),
                max(p.end for p in parts),
                max(p.filed for p in parts),
            )
        raise KeyError(item)

    def _total_debt(self, near: date | None) -> Value | None:
        """Total debt at the newest balance sheet, or at the one closest to `near`: the debt
        lines and the finance leases not already inside them (debt.py)."""
        debt = self._debt_lines(near)
        if debt is None and near is not None and self._debt_lines(None):
            return None  # that day's debt wasn't found: its leases alone would be too little
        day = debt.end if debt else near or self._company_latest()
        if day is None:
            return debt
        # Many companies file their leases only once a year: the last figures by that day.
        leases = self._last_filed(LEASE_TAGS, day)
        both = self._last_filed(LONG_TERM, day, every=True)
        used = debt.tag.split(" + ") if debt else []
        add = finance_leases(
            {t: f.value for t, f in leases.items()},
            used,
            both and {t: f.value for t, f in both.items()},
        )
        if add is None:
            return debt
        newest = max(leases.values(), key=lambda f: f.filed)
        if debt is None:
            return Value("total_debt", add[1], add[0], newest.end, newest.filed)
        return Value(
            "total_debt",
            debt.value + add[1],
            f"{debt.tag} + {add[0]}",
            debt.end,
            max(debt.filed, newest.filed),
        )

    def _last_filed(
        self, tags: tuple[str, ...], day: date, *, every: bool = False
    ) -> dict[str, _Fact]:
        """These tags' values at the last date by `day`, no more than STALE_TAG before it, that
        has any of them (`every`: all of them)."""
        by_day: dict[date, dict[str, _Fact]] = {}
        for tag in tags:
            for f in self._facts(tag):
                if f.start is None and day - STALE_TAG <= f.end <= day + SAME_DATE:
                    by_day.setdefault(f.end, {})[tag] = f
        days = [d for d, found in by_day.items() if not every or len(found) == len(tags)]
        return by_day[max(days)] if days else {}

    def _debt_lines(self, near: date | None) -> Value | None:
        """The debt lines, all from one date: the newest, or the one closest to `near`. When the
        newest filing gives no long-term debt, the newest earlier date that does is used whole."""
        filed = {t: [f for f in self._facts(t) if f.start is None] for t in DEBT_TAGS}
        days = {f.end for facts in filed.values() for f in facts}
        if near is not None:
            order = sorted(
                (d for d in days if abs((d - near).days) <= YEAR_TOLERANCE.days),
                key=lambda d: abs((d - near).days),
            )
        else:
            newest = self._company_latest() or max(days, default=None)
            if newest is None:
                return None
            order = sorted((d for d in days if newest - d <= STALE_TAG), reverse=True)
        first: list[tuple[str, _Fact]] | None = None
        for day in order:
            at: dict[str, _Fact] = {}
            for tag, facts in filed.items():
                close = [f for f in facts if abs((f.end - day).days) <= SAME_DATE.days]
                if close:
                    at[tag] = min(close, key=lambda f: abs((f.end - day).days))
            lines, whole = debt_lines({t: f.value for t, f in at.items()})
            found = [(t, at[t]) for t, _ in lines]
            if whole:
                if first is not None:
                    today, then = (sum(f.value for _, f in x) for x in (first, found))
                    long_term = [f.value for t, f in found if t in ALL_LONG_TERM]
                    if then < today or (long_term and not sum(long_term)):
                        break  # today's current part is all of it
                first = found
                break
            if first is None and found:
                first = found
                if not sum(f.value for _, f in found):
                    break  # repaid
        if not first:
            return None
        return Value(
            "total_debt",
            sum(f.value for _, f in first),
            " + ".join(t for t, _ in first),
            max(f.end for _, f in first),
            max(f.filed for _, f in first),
        )

    COMPOSITES = ("total_debt", "lease_liabilities", "cash")

    def latest(self, item: str, *, near: date | None = None) -> Value | None:
        if item in self.COMPOSITES:
            return self._composite(item, near)
        if item in BALANCE:
            return self._instant(item, BALANCE[item], near)
        if item in DEI_BALANCE:
            return self._instant(item, DEI_BALANCE[item], near)
        if item in AVERAGE:
            value = self._latest_duration(item, AVERAGE[item], near)
            if item != "diluted_shares":
                return value
            if value is None:
                value = self._basic_when_undiluted(near)
            return self._checked_scale(value)
        raise KeyError(item)

    def _value_for(self, tags: tuple[str, ...], start: date, end: date) -> float | None:
        """The first of these tags' values for exactly this period."""
        for tag in tags:
            for f in self._facts(tag):
                if f.start == start and f.end == end:
                    return f.value
        return None

    def _basic_when_undiluted(self, near: date | None) -> Value | None:
        """The basic average share count, for a period whose basic and diluted earnings per
        share match (a company with nothing that would add shares)."""
        value = self._latest_duration("diluted_shares", BASIC_SHARES_TAGS, near)
        if value is None or value.start is None:
            return None
        basic = self._value_for(BASIC_EPS_TAGS, value.start, value.end)
        diluted = self._value_for(FLOW["diluted_eps"], value.start, value.end)
        if basic is None or diluted is None or abs(basic - diluted) > EPS_MATCH:
            return None
        note = (
            "The filings give no diluted share count. Basic and diluted earnings per share are "
            "the same, so nothing adds shares, and the basic average share count was used."
        )
        if note not in self.corrections:
            self.corrections.append(note)
        return value

    def _implied_shares(self, start: date, end: date) -> float | None:
        """Net income ÷ diluted earnings per share for one period: the share count they imply."""
        income = self._value_for(DILUTED_INCOME_TAGS, start, end)
        eps = self._value_for(FLOW["diluted_eps"], start, end)
        if income is None or eps is None or abs(eps) < 0.01:
            return None
        implied = income / eps
        return implied if implied > 0 else None

    def _checked_scale(self, value: Value | None) -> Value | None:
        if value is None or value.start is None:
            return value
        implied = self._implied_shares(value.start, value.end)
        low, high = SHARE_CHECK_BAND
        if implied is None or low <= value.value / implied <= high:
            return value
        for scale in SHARE_SCALES:
            if low <= value.value * scale / implied <= high:
                unit = "thousands" if scale == 1_000.0 else "millions"
                note = (
                    f"The diluted share count for the period ended {value.end:%-d %b %Y} is filed "
                    f"as {value.value:,.6g}; net income ÷ diluted earnings per share shows it is "
                    f"in {unit}, so it was read as {value.value * scale:,.0f}."
                )
                if note not in self.corrections:
                    self.corrections.append(note)
                return value.scaled(scale)
        return value

    def year_ago(self, item: str) -> Value | None:
        now = self.latest(item)
        if now is None:
            return None
        return self.latest(item, near=now.end - YEAR)

    def average(self, item: str) -> float | None:
        """The mean of the latest value and the value 12 months earlier."""
        now, before = self.latest(item), self.year_ago(item)
        if now is None or before is None:
            return None
        return (now.value + before.value) / 2

    # --- split adjustment -------------------------------------------------------------------

    def _unrecorded(self, refiled: list[tuple[date, date, float]]) -> dict[date, float]:
        """Where the filings' own share counts disagree with the recorded splits: the day of the
        first filing in the new units, and what the recorded splits must be multiplied by for
        anything filed before it. The price data can miss a split, or record a spin-off as one
        (its ratio fits the price, but nobody's shares changed)."""
        recent = [r for r in refiled if r[1] >= self.as_of - UNITS_CHECKED]
        pairs = [(a, b, change) for a, b, ratio in recent if (change := _split_ratio(ratio))]
        filings = sorted({day for a, b, _ in pairs for day in (a, b)})
        found: dict[date, float] = {}
        unplaced: list[float] = []

        def same(x: float, y: float) -> bool:
            return abs(x / y - 1) <= SPLIT_MATCH

        while True:
            left = []  # what the splits known so far don't explain
            for a, b, change in pairs:
                known = self._recorded_splits(a, b)
                for day, factor in found.items():
                    known *= factor if a < day <= b else 1.0
                left.append((a, b, change / known))
            unexplained = [
                x for x in left if not same(x[2], 1) and not any(same(x[2], u) for u in unplaced)
            ]
            if not unexplained:
                return found
            missing = min(unexplained, key=lambda x: (x[1], x[0]))[2]
            shows = [x for x in unexplained if same(x[2], missing)]
            # The change falls inside every pair that shows it and no pair that shows none.
            first, last = max(a for a, _, _ in shows), min(b for _, b, _ in shows)
            days = [
                d
                for d in filings
                if first < d <= last and not any(a < d <= b for a, b, x in left if same(x, 1))
            ]
            if days and days[-1] not in found:
                found[days[-1]] = missing
            else:
                unplaced.append(missing)

    def _split_factor(self, filed: date, up_to: date) -> float:
        """New shares per old share between a filing and a day: the recorded splits, put right
        where the filings' share counts show otherwise."""
        factor = self._recorded_splits(filed, up_to)
        for first_in_new_units, missing in self._unit_changes.items():
            if filed < first_in_new_units:
                factor *= missing
        return factor

    def shares(self, item: str, *, price_date: date, year_ago: bool = False) -> Value | None:
        """A share count or per-share value in the shares of `price_date`, the day the price beside
        it closed: adjusted for the splits between its filing date and that day."""
        value = self.year_ago(item) if year_ago else self.latest(item)
        if value is None:
            return None
        factor = self._split_factor(value.filed, price_date)
        if item in PER_SHARE_ITEMS:
            return value.scaled(1 / factor)
        return value.scaled(factor)

    def per_share_ttm(self, item: str, *, price_date: date) -> Value | None:
        """A trailing-12-month per-share figure in the shares of `price_date`, the day the price
        beside it closed. Each piece of the sum is adjusted for the splits between its own filing
        date and that day, then added: a piece filed before a split is in old share units, one
        filed after it in new ones."""
        return self.ttm(item, adjust=lambda f: f.value / self._split_factor(f.filed, price_date))

    def latest_period_end(self) -> date | None:
        revenue = self.ttm("revenue")
        return revenue.end if revenue else None
