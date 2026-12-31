"""One company's saved numbers, read once and used for every table, chart and sentence code
writes about it, so the same figure can never be given two ways in one answer."""

from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

from tearsheet.data.prices import previous_session, split_factor_after
from tearsheet.render import format_value
from tearsheet.report_numbers import parse_code_lines, run_price_date

if TYPE_CHECKING:
    from tearsheet.chat.lookups import Lookups

# A report's score parts (methodology weights.yaml), as the answers call them.
PARTS = {
    "profitability": "Profit",
    "momentum": "Price trend",
    "valuation": "Cheapness",
    "capital discipline": "Careful spending",
    "balance sheet": "Low debt",
    "earnings quality": "Solid earnings",
}
# A stored close this much older than the day it stands for isn't that day's.
NEAR_DAYS = 7
# The longest the market has shut in living memory is under a week.
BREAK_DAYS = 10
# A valuation above this many times the price is a fault in the method, not a view of the
# company. A range built on one isn't shown.
ABSURD = 10.0
_FLAG = re.compile(r"^Red flag: ([^.]+)\. (.+?)\.? The rating is capped at Hold\.?$")
_CHANGED = re.compile(r"^Item 1A changed ([\d.]+%) .*?red-flag line is (\d+)(?:\.0)?%")
_ENDING = re.compile(
    r",?\s+(?:Inc|Incorporated|Corp|Corporation|Co|Company|plc|PLC|Ltd|Limited|N\.V|S\.A)\.?$"
)


def short(name: str) -> str:
    """A company's name as people say it: "Apple Inc." is "Apple"."""
    while (cut := _ENDING.sub("", name)) != name:
        name = re.sub(r"\s*(?:&|\band)$", "", cut).rstrip(" ,")
    return name


def whose(name: str) -> str:
    """A name with its 's: "Visa's", "Starbucks'", and "Lowe's" as it is."""
    if name.endswith(("'s", "’s")):
        return name
    return f"{name}'" if name.endswith("s") else f"{name}'s"


def signed(value: float | None) -> str:
    """A change with its sign: "+4.1%", "−4.1%"."""
    if value is None:
        return "not available"
    text = format_value("percent", abs(value))
    return text if text == "0.0%" else f"{'−' if value < 0 else '+'}{text}"


def plain(value: float) -> str:
    """The size of a change, for a sentence whose words say which way."""
    return format_value("percent", abs(value))


@dataclass
class Stock:
    cik: int
    ticker: str
    name: str  # as people say it
    sector: str | None = None
    # The report on show.
    report_id: str | None = None
    made: str | None = None
    rating: str | None = None
    # Held at Hold by a red flag, and what the numbers alone would have given.
    capped: bool = False
    uncapped: str | None = None
    # (what the flag is, what set it off).
    flags: list[tuple[str, str]] = field(default_factory=list)
    risk_changed: tuple[str, str] | None = None  # ("33.2%", "30%")
    score: int | None = None
    uncertainty: str | None = None
    low: float | None = None
    middle: float | None = None
    high: float | None = None
    # Why the range isn't shown, or None.
    range_fault: str | None = None
    buy_below: float | None = None
    sell_above: float | None = None
    parts: dict[str, int] = field(default_factory=dict)
    # A part differs from the report's: an older method gave that one.
    parts_moved: bool = False
    # Prices, in today's shares.
    price: float | None = None
    price_day: date | None = None
    day_change: float | None = None
    week_change: float | None = None
    year_change: float | None = None
    since_report: float | None = None
    path: list[tuple[date, float]] = field(default_factory=list)
    # The newest saved measures.
    margin: float | None = None
    eps: float | None = None
    measured: str | None = None
    # Set when the profit per share is the last full year's, from the words of its yearly filing.
    eps_year: date | None = None
    eps_filed: date | None = None

    @property
    def has_range(self) -> bool:
        return (
            None not in (self.low, self.middle, self.high, self.price) and self.range_fault is None
        )

    @property
    def to_middle(self) -> float | None:
        return self.middle / self.price - 1 if self.has_range else None  # type: ignore[operator]

    @property
    def blocked_below(self) -> float | None:
        """The price a red-flagged Hold would be a Buy below, had it no flag."""
        if not self.flags or self.capped or self.price is None or self.buy_below is None:
            return None
        return self.buy_below if self.price >= self.buy_below else None

    @property
    def pe(self) -> float | None:
        """Today's price over the last twelve months' diluted earnings per share. None for a loss."""
        if self.price is None or self.eps is None or self.eps <= 0:
            return None
        return self.price / self.eps

    @property
    def loss(self) -> bool:
        return self.eps is not None and self.eps <= 0

    def pe_number(self) -> str:
        pe = self.pe
        return "" if pe is None else f"{pe:,.1f}" if pe < 9.95 else f"{pe:,.0f}"


def trading_days(closes: Sequence[tuple[date, float]]) -> list[tuple[date, float]]:
    """The closes that are this company's: none dated at a weekend, and none from before a long
    break. A ticker that passes to another company leaves one ("META" was a fund until 2022,
    "BNY" one until 2026), and what stands before it is the other's price."""
    out: list[tuple[date, float]] = []
    for day, close in closes:
        if day.weekday() > 4:
            continue
        if out and (day - out[-1][0]).days > BREAK_DAYS:
            out = []
        out.append((day, close))
    return out


def past_year(path: Sequence[tuple[date, float]]) -> list[tuple[date, float]]:
    """The closes from the last one a year or more before the newest, so that the line's two ends
    give the past year's change. Empty when prices don't go back that far."""
    if not path:
        return []
    then = path[-1][0] - timedelta(days=365)
    start = max((n for n, (d, _) in enumerate(path) if d <= then), default=None)
    if start is None or (then - path[start][0]).days > NEAR_DAYS:
        return []
    return list(path[start:])


def read(look: Lookups, cik: int, *, whole: bool = True) -> Stock:
    """Everything saved on a company, or only what a list is chosen by: its rating, its score and
    the day's change."""
    names = look.names
    out = Stock(cik, names.ticker(cik), short(names.name(cik)), names.sector(cik))
    _prices(look, out)
    if whole:
        _measures(look, out)
        if out.eps is None and out.price_day is not None and (each := look.per_share(cik)):
            out.eps, out.eps_year, out.eps_filed = each.value, each.year, each.filed
    _report(look, out)
    return out


def _prices(look: Lookups, out: Stock) -> None:
    closes = trading_days(look.prices_store.closes(out.cik))
    if not closes:
        return
    splits, last = look.prices_store.splits(out.cik), closes[-1]
    path = [(d, c / split_factor_after(splits, d, up_to=last[0])) for d, c in closes]
    out.price_day, out.price = last
    # Only the session just before: an older close would pass several days off as one.
    if len(path) > 1 and path[-2][0] == previous_session(last[0]):
        out.day_change = last[1] / path[-2][1] - 1
    week = last[0] - timedelta(days=7)
    then = next(((d, c) for d, c in reversed(path) if d <= week), None)
    if then is not None and (week - then[0]).days <= NEAR_DAYS:
        out.week_change = last[1] / then[1] - 1
    out.path = past_year(path)
    if out.path:
        out.year_change = last[1] / out.path[0][1] - 1


def _measures(look: Lookups, out: Stock) -> None:
    found: dict[str, sqlite3.Row] = {}
    for row in look.conn.execute(
        "SELECT m.name, m.value, m.inputs_json, m.run_id, u.started_at FROM metrics m"
        " JOIN runs u ON u.run_id = m.run_id WHERE m.cik = ?"
        " AND m.name IN ('operating_margin', 'earnings_yield') ORDER BY u.started_at, m.rowid",
        (out.cik,),
    ):
        found[row["name"]] = row
    margin, earned = found.get("operating_margin"), found.get("earnings_yield")
    again = look.restated.measures(earned["run_id"], out.cik) if earned is not None else None
    if margin is not None:
        out.margin, out.measured = margin["value"], margin["started_at"][:10]
    if earned is None:
        return
    out.measured = max(out.measured or "", earned["started_at"][:10])
    try:
        inputs = json.loads(earned["inputs_json"])
    except ValueError:
        return
    if again is not None:
        inputs = again["earnings_yield"][1]
    eps = inputs.get("diluted_eps") if isinstance(inputs, dict) else None
    if isinstance(eps, int | float) and out.price_day is not None:
        # In the shares of the day the run was priced at; a split since then divides it.
        priced = run_price_date(look.conn, earned["run_id"])
        splits = look.prices_store.splits(out.cik)
        out.eps = (
            eps / split_factor_after(splits, priced, up_to=out.price_day) if priced else float(eps)
        )


def _report(look: Lookups, out: Stock) -> None:
    t = look.target(out.cik)
    if t is None:
        return
    out.report_id, out.since_report = t.shown.report_id, t.since_report
    out.made = str(t.shown.made_at or "")[:10] or None
    at = t.levels_today
    stored = look._stored(t.shown.report_id) if t.shown.report_id else {}
    numbers = parse_code_lines(stored)
    out.parts = {f["name"]: f["percentile"] for f in numbers["factors"] or [] if f["name"] in PARTS}
    if out.parts and t.shown.run_id:
        now = look.restated.parts(t.shown.run_id, out.parts)
        out.parts, out.parts_moved = now, now != out.parts
    risks = _risk_lines(stored)
    out.flags = [(m.group(1), m.group(2)) for p in risks if (m := _FLAG.match(p))]
    changed = next((m for p in risks if (m := _CHANGED.match(p))), None)
    out.risk_changed = (changed.group(1), f"{changed.group(2)}%") if changed else None
    if at is None:
        return
    out.made = out.made or at["report_date"]
    out.rating, out.capped, out.score = at["rating"], bool(at["capped"]), at["score_percentile"]
    out.uncertainty = at["uncertainty"]
    out.uncapped = _own_call(at) if out.capped else out.rating
    out.low, out.middle, out.high = at["bear"], at["base"], at["bull"]
    out.buy_below = at["buy_trigger"] if at["buy_reachable"] else None
    out.sell_above = at["sell_trigger"] if at["sell_reachable"] else None
    out.range_fault = _fault(numbers)


def _own_call(at: dict[str, Any]) -> str | None:
    """What a capped rating's numbers gave: the side whose trigger the report's price had met."""
    then = at["report_price"]
    for side, call in (("buy", "Buy"), ("sell", "Sell")):
        line = at[f"{side}_trigger"] if at[f"{side}_reachable"] else None
        if (
            line is not None
            and then is not None
            and (then < line if call == "Buy" else then > line)
        ):
            return call
    return None


def _risk_lines(report: dict[str, Any]) -> list[str]:
    section = next((s for s in report.get("sections") or [] if s.get("key") == "risks"), {})
    return [p for p in section.get("paragraphs") or [] if isinstance(p, str)]


def _fault(numbers: dict[str, Any]) -> str | None:
    price = (numbers["price"] or {}).get("value")
    wild = [m for m in numbers["methods"] or [] if price and m["value"] > ABSURD * price]
    if not wild:
        return None
    return "one of the valuations behind it is more than ten times the price, which can't be right"
