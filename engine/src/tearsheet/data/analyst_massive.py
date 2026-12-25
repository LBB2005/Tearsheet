"""Analyst ratings from Massive's paid analyst add-on, for the side view only.

Two requests to Massive, each as of the report's day: the counts and price targets over the year
up to that day, and the latest changes. They are made only when a person opens the side view. A
report's own panel is a link to that view, because a report can't wait for requests that go 12
seconds apart on the free limit. Dig deeper gets none either: it saves what it reads and gives it
to the AI tool.

Massive's own counts are shown as they are. The source doesn't sort firms' rating words into Buy,
Hold and Sell, so it has no list of firms and no trust check. A figure Massive doesn't give reads
"not given", never 0. A price target is hidden whenever it may come from before a stock split the
engine knows of, because Massive doesn't say which share units its targets are in.

Nothing is saved: the requests are made with `save=False`, and a complete view is kept in memory
for four hours. The analysts' names, the notes and the Benzinga links are dropped as an answer is
read. A plan without the add-on is remembered for a week, as it is for Massive's news
(dig/news.py), and isn't asked again until then.

Massive documents the field names below. No answer that holds figures has been seen: only the
refusal of a plan without the add-on (scripts/phase0/massive_analysts.py).
"""

from __future__ import annotations

import asyncio
import copy
import logging
import time
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from datetime import date, timedelta
from typing import Any

from tearsheet import config
from tearsheet.config import Settings
from tearsheet.data.analyst_sources import _figureless
from tearsheet.data.analystdb import (
    CHANGES,
    KEEP_S,
    _change_row,
    _count,
    _number,
    _text,
    symbol_for,
)
from tearsheet.http import HttpClient, HTTPFailure, eastern_today, not_on_plan
from tearsheet.render import format_value

log = logging.getLogger(__name__)

# One limit around both requests, which wait their turn behind any price download.
TIME_LIMIT_S = 45
COUNTED_DAYS = 365
RETRY_DAYS = 7

NO_KEY = "Add your Massive key in Settings to see analyst ratings."
KEY_REFUSED = "Massive turned down your key. Check it in Settings, then try again."
NONE_FOR_COMPANY = "Massive has no analyst ratings for this company."
DOWN = "Massive didn’t answer."
CHANGES_DOWN = "Massive didn’t answer for the recent changes."
DIG_LINE = "Dig deeper shows analyst ratings only from the helper program."
REASONS = (
    "Massive gives no median target.",
    "Massive gives no list of firms, and Tearsheet does not sort firms’ rating words into Buy, "
    "Hold and Sell itself.",
    "There is no trust check for Massive’s figures.",
)
NOT_GIVEN = "not given"
NO_FIGURE = "Massive gave no figure for this."

COUNT_FIELDS = (
    "strong_buy_ratings",
    "buy_ratings",
    "hold_ratings",
    "sell_ratings",
    "strong_sell_ratings",
    "ratings_contributors",
    "price_target_contributors",
)
TARGET_FIELDS = ("consensus_price_target", "high_price_target", "low_price_target")
# Massive's action words that the helper has a code for. The others keep their own words.
ACTION_CODES = {
    "upgrades": "up",
    "downgrades": "down",
    "initiates_coverage_on": "init",
    "maintains": "main",
    "reiterates": "reit",
}


def _off_plan_line(again: date) -> str:
    return (
        "Your Massive plan doesn’t include analyst ratings. Tearsheet checks again on "
        f"{again.day} {again:%b}."
    )


def _results(answer: Any) -> list[dict[str, Any]]:
    """An answer's items; none when `results` is missing. Raises ValueError for any other shape."""
    found = answer.get("results") if isinstance(answer, dict) else answer
    if found is None and isinstance(answer, dict):
        return []
    if not isinstance(found, list) or not all(isinstance(item, dict) for item in found):
        raise ValueError("not a list of items")
    return found


# --- the summary ----------------------------------------------------------------------------------


def _whole(value: Any) -> int | None:
    """A count, also when it is written as 3.0; None when missing or null."""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return None if value is None else _count(value)


def _target(value: Any) -> float | None:
    """A price target; None when missing, null, or nothing or less, which no target can be."""
    target = _number(value)
    return target if target is not None and target > 0 else None


def _figures(item: dict[str, Any]) -> dict[str, Any]:
    """The documented counts and targets, each None when missing or null."""
    counts = {k: _whole(item.get(k)) for k in COUNT_FIELDS}
    return {**counts, **{k: _target(item.get(k)) for k in TARGET_FIELDS}}


def _row(label: str, text: str | None, readout: str) -> dict[str, str]:
    if text is None:
        return {"label": label, "text": NOT_GIVEN, "readout": NO_FIGURE}
    return {"label": label, "text": text, "readout": readout}


def _analysts(n: int) -> str:
    return "1 analyst" if n == 1 else f"{n:,} analysts"


def _summary(figures: dict[str, Any], asof_text: str, *, targets: bool) -> list[dict[str, str]]:
    def both(one: str, other: str) -> int | None:
        a, b = figures[one], figures[other]
        return None if a is None or b is None else a + b

    def rated(label: str, n: int | None, side: str) -> dict[str, str]:
        text = None if n is None else f"{n:,}"
        return _row(label, text, f"{text} of them {'rates' if n == 1 else 'rate'} it {side}.")

    def target(label: str, field: str, sentence: str, tail: str = "") -> dict[str, str]:
        value = figures[field]
        text = None if value is None else format_value("price", value)
        return _row(label, text and text + tail, sentence.format(x=text))

    n = figures["ratings_contributors"]
    rows = [
        _row(
            "Analysts counted",
            None if n is None else f"{n:,}",
            f"Massive counts {_analysts(n or 0)} with a rating on this company in the year up to "
            f"{asof_text}.",
        ),
        rated("Buy", both("strong_buy_ratings", "buy_ratings"), "Buy or Strong Buy"),
        rated("Hold", figures["hold_ratings"], "Hold"),
        rated("Sell", both("sell_ratings", "strong_sell_ratings"), "Sell or Strong Sell"),
    ]
    if not targets:
        return rows
    n = figures["price_target_contributors"]
    of = "" if n is None else f" from {_analysts(n)}"
    average = "The average price target is {x}" + (of and f",{of}") + "."
    return [
        *rows,
        target("Average target", "consensus_price_target", average, of),
        target("High target", "high_price_target", "The highest price target is {x}."),
        target("Low target", "low_price_target", "The lowest price target is {x}."),
    ]


# --- the changes ----------------------------------------------------------------------------------


def _change(item: dict[str, Any], splits: list[date]) -> tuple[dict[str, Any], bool]:
    """One change as the helper's list has it, and whether a target was hidden for a split."""
    day = date.fromisoformat(item["date"])
    firm, word = _text(item.get("firm")), _text(item.get("rating_action"))
    if firm is None or word is None:
        raise ValueError("a change with no firm or no action")
    prior, current = _target(item.get("previous_price_target")), _target(item.get("price_target"))
    if (_text(item.get("currency")) or "USD").upper() != "USD":
        prior = current = None  # the screen prints dollars
    lost = False
    if any(day < split for split in splits):
        lost = prior is not None or current is not None
        prior = current = None
    elif any(split <= day <= split + timedelta(days=COUNTED_DAYS) for split in splits):
        # The target it replaces may be from before the split.
        lost = prior is not None
        prior = None
    code = ACTION_CODES.get(word)
    action = code or word.replace("_", " ")
    before, after = _text(item.get("previous_rating")), _text(item.get("rating"))
    row = _change_row(day, firm, action, before, after, prior, current)
    if code is None:
        row["readout"] = f"{firm}, {row['date_text']}: Massive lists this as '{action}'."
    return row, lost


# --- the source -----------------------------------------------------------------------------------


class MassiveAnalysts:
    """One per engine. `http` makes the engine's own request client, with the saved key, the
    shared Massive limit and the note of a refused key (server._live_http); `has_key` says whether
    a Massive key is saved. `today`, `clock` and `time_limit` are for tests."""

    def __init__(
        self,
        http: Callable[[], AbstractAsyncContextManager[HttpClient]],
        settings: Settings,
        has_key: Callable[[], bool],
        *,
        today: Callable[[], date] = eastern_today,
        clock: Callable[[], float] = time.monotonic,
        time_limit: float = TIME_LIMIT_S,
    ) -> None:
        self._http = http
        self._settings = settings
        self._has_key = has_key
        self._today = today
        self._clock = clock
        self._time_limit = time_limit
        self._kept: dict[tuple[Any, ...], tuple[float, dict[str, Any]]] = {}

    async def panel(self, ticker: str, day: date) -> dict[str, Any]:
        """A report's panel: a link to the side view, with no request and no figure."""
        return {"state": "link"}

    async def saved_view(self, ticker: str, day: date, rawstore, run_id: str) -> dict[str, Any]:
        """Dig deeper's answer: none, because Dig deeper saves what it reads."""
        return _none("off", DIG_LINE, ticker, day)

    async def view(
        self, ticker: str, day: date, splits: dict[date, float] | None = None
    ) -> dict[str, Any]:
        """The side view's answer. `splits` are the company's splits as the engine knows them, by
        day (PriceStore.splits). It never raises."""
        known = sorted(when for when, ratio in (splits or {}).items() if ratio > 0)
        try:
            return await self._view(ticker, day, known)
        except Exception as exc:  # noqa: BLE001 - whatever went wrong, it is one line
            # The kind of failure only: its text can hold what Massive sent.
            log.warning("the Massive analyst view failed: %s", type(exc).__name__)
            return _none("down", DOWN, ticker, day)

    async def _view(self, ticker: str, day: date, splits: list[date]) -> dict[str, Any]:
        if not self._has_key():
            return _none("off", NO_KEY, ticker, day)
        waiting = self._settings.get(config.ANALYST_WAIT) or ""
        if waiting and self._today() < date.fromisoformat(waiting):
            return _none("off", _off_plan_line(date.fromisoformat(waiting)), ticker, day)
        symbol = symbol_for(ticker)
        if symbol is None:
            return _none("missing", NONE_FOR_COMPANY, ticker, day)
        key = (symbol, day, *splits)
        kept = self._kept.get(key)
        if kept is not None and self._clock() - kept[0] < KEEP_S:
            return copy.deepcopy(kept[1])
        ends = asyncio.get_running_loop().time() + self._time_limit
        async with self._http() as http:
            try:
                async with asyncio.timeout_at(ends):
                    items = await self._counts(http, symbol, day)
            except HTTPFailure as exc:
                if "massive" in http.keys_refused:
                    return _none("down", KEY_REFUSED, ticker, day)
                if not not_on_plan(exc):
                    return _none("down", DOWN, ticker, day)
                again = self._today() + timedelta(days=RETRY_DAYS)
                self._settings.set_internal(config.ANALYST_WAIT, again.isoformat())
                return _none("off", _off_plan_line(again), ticker, day)
            if waiting:
                self._settings.set_internal(config.ANALYST_WAIT, "")
            item = next((i for i in items if i.get("ticker") == symbol), None)
            figures = None if item is None else _figures(item)
            if figures is None or all(v is None for v in figures.values()):
                return _none("missing", NONE_FOR_COMPANY, ticker, day)
            changes, hidden = None, False
            try:
                async with asyncio.timeout_at(ends):
                    changes, hidden = await self._changes(http, symbol, day, splits)
            except Exception as exc:  # noqa: BLE001 - the counts still show
                log.warning("Massive's analyst changes failed: %s", type(exc).__name__)
        view = _none("ok", None, ticker, day)
        in_range = any(split > day - timedelta(days=COUNTED_DAYS) for split in splits)
        split_text = format_value("date", splits[-1]) if splits else ""
        view["summary"] = _summary(figures, view["asof_text"], targets=not in_range)
        view["summary_notes"] = list(REASONS)
        if in_range:
            view["summary_notes"].insert(
                0,
                f"Price targets are not shown. This company split its stock on {split_text}, and "
                "Tearsheet cannot tell which share units Massive’s targets are in.",
            )
        view["changes"] = changes
        if changes is None:
            view["changes_note"] = CHANGES_DOWN
            return view
        if hidden:
            view["changes_line"] = (
                f"Targets set before the split on {split_text} are not shown. They may be in the "
                "old share units."
            )
        self._kept[key] = (self._clock(), copy.deepcopy(view))
        return view

    async def _counts(self, http: HttpClient, symbol: str, day: date) -> list[dict[str, Any]]:
        since = day - timedelta(days=COUNTED_DAYS)
        fetched = await http.fetch(
            "massive",
            config.MASSIVE_BASE_URL + config.MASSIVE_ANALYST_COUNTS.format(ticker=symbol),
            kind="analyst counts",
            params={"date.gte": since.isoformat(), "date.lte": day.isoformat()},
            save=False,
        )
        return _results(fetched.json())

    async def _changes(
        self, http: HttpClient, symbol: str, day: date, splits: list[date]
    ) -> tuple[list[dict[str, Any]], bool]:
        """The latest changes up to the report's day, and whether a split hid a target in them."""
        fetched = await http.fetch(
            "massive",
            config.MASSIVE_BASE_URL + config.MASSIVE_ANALYST_CHANGES,
            kind="analyst changes",
            params={
                "ticker": symbol,
                "date.lte": day.isoformat(),
                "limit": CHANGES,
                "sort": "date.desc",
            },
            save=False,
        )
        items = [i for i in _results(fetched.json()) if date.fromisoformat(i["date"]) <= day]
        read = [_change(item, splits) for item in items[:CHANGES]]
        return [row for row, _ in read], any(lost for _, lost in read)


def _none(state: str, note: str | None, ticker: str, day: date) -> dict[str, Any]:
    """A side view's answer with no figures, in the source's own name."""
    return {
        **_figureless(state, note, ticker, day),
        "source": "massive",
        "summary": None,
        "summary_notes": [],
        "changes_line": None,
    }
