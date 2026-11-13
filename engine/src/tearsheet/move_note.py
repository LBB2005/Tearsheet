"""The one sentence on how a company's price has moved since its report, as the Watchlist rows,
the sidebar's hover and the report page's top line all say it:

    "Up 23.1% in the 4 days since the 7 Nov 2026 report, 19.8 points ahead of the S&P 500.
     The move is in line with its Buy rating."

The move is from the close the report was priced at (the last close when its run started) to
the last close stored, with any split between taken out. The S&P 500's move is SPY's over the
same two closes. Every part that can't be worked out is left out of the sentence. Reads only."""

from __future__ import annotations

import sqlite3
from bisect import bisect_right
from datetime import date

from tearsheet.data.prices import SPY_CIK, split_factor_after
from tearsheet.render import format_value

# A move smaller than this (half a tenth of a percent) is written as no move.
FLAT = 0.0005
# The sparkline's most points: a longer path is thinned to this many, ends kept.
PATH_POINTS = 40


class Spy:
    """SPY's stored closes, read once, for the S&P 500's move between two closes."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        rows = conn.execute(
            "SELECT date, close_unadjusted FROM prices_daily WHERE cik = ? AND share_class = ''"
            " ORDER BY date",
            (SPY_CIK,),
        ).fetchall()
        self.days = [date.fromisoformat(r[0]) for r in rows]
        self.closes = [float(r[1]) for r in rows]
        splits: dict[date, float] = {}
        for day, ratio in conn.execute(
            "SELECT date, ratio_or_amount FROM corporate_actions"
            " WHERE cik = ? AND share_class = '' AND kind = 'split'",
            (SPY_CIK,),
        ):
            d = date.fromisoformat(day)
            splits[d] = splits.get(d, 1.0) * float(ratio)
        self.splits = splits

    def _close(self, day: date) -> tuple[date, float] | None:
        i = bisect_right(self.days, day)
        return (self.days[i - 1], self.closes[i - 1]) if i else None

    def move(self, start: date, end: date) -> float | None:
        """SPY's move from its close on or before `start` to its close on or before `end`; None
        without both, or when they are the same close."""
        a = self._close(start)
        b = self._close(end)
        if a is None or b is None or a[0] >= b[0] or a[1] <= 0:
            return None
        return round(b[1] * split_factor_after(self.splits, a[0], up_to=b[0]) / a[1] - 1, 4)


def _points(diff: float) -> str:
    return f"{abs(diff) * 100:.1f} points"


def sentence(
    since: float,
    *,
    end: date,
    report_date: str,
    what: str = "report",
    this: bool = False,
    spy: float | None = None,
    rating: str | None = None,
) -> str:
    """The move note. `since` is the move (0.05 is 5% up) from the close the report was priced at
    to the close on `end`; the days are counted from `report_date` (ISO), the date the report
    goes by, to `end`. With `this` it is "this report" (the report page's own line) rather than
    "the 7 Nov 2026 report". `spy` is the S&P 500's move over the same closes; `rating` is the
    report's call."""
    made = date.fromisoformat(report_date[:10])
    which = f"this {what}" if this else f"the {format_value('date', made)} {what}"
    days = (end - made).days
    span = "" if days <= 0 else " in the day since" if days == 1 else f" in the {days} days since"
    move = (
        "Unchanged"
        if abs(since) < FLAT
        else (f"{'Up' if since > 0 else 'Down'} {format_value('percent', abs(since))}")
    )
    text = f"{move}{span or ' since'} {which}"
    if spy is not None:
        diff = since - spy
        if abs(diff) < FLAT:
            text += ", level with the S&P 500"
        else:
            text += f", {_points(diff)} {'ahead of' if diff > 0 else 'behind'} the S&P 500"
    text += "."
    if rating in ("Buy", "Sell") and abs(since) >= FLAT:
        with_call = (since > 0) == (rating == "Buy")
        text += (
            f" The move is in line with its {rating} rating."
            if with_call
            else f" The move goes against its {rating} rating."
        )
    elif rating:
        text += f" It's rated {rating}."
    return text


def path(
    then: tuple[date, float], closes: list[tuple[date, float]], splits: dict[date, float]
) -> list[float]:
    """The move since the report at each close after it (`closes`, oldest first), starting at 0
    for the report's own close: at most PATH_POINTS of them, the first and last kept."""
    out = [0.0]
    for day, close in closes:
        if day <= then[0]:
            continue
        factor = split_factor_after(splits, then[0], up_to=day)
        out.append(round(close * factor / then[1] - 1, 4))
    if len(out) <= PATH_POINTS:
        return out
    step = (len(out) - 1) / (PATH_POINTS - 1)
    return [out[round(k * step)] for k in range(PATH_POINTS)]
