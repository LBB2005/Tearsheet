"""Which source answers for analyst ratings: the `analyst_source` setting, read each time one is
needed, so a change in Settings takes effect without a restart.

Off, the default, asks nothing. The helper is a program of the user's own on this Mac
(data/analystdb.py). Massive is its paid analyst add-on, for the side view only
(data/analyst_massive.py). Every source answers the same three questions: `panel`, the figures for
the panel inside a report and for the PDF; `view`, the side view's; and `saved_view`, the side
view's with each answer saved, for Dig deeper."""

from __future__ import annotations

from datetime import date
from typing import Any

from tearsheet.config import ANALYST_SOURCES, Settings
from tearsheet.render import format_value

OFF_LINE = "Analyst ratings are off. Choose a source in Settings."


def analyst_source(settings: Settings) -> str:
    """The chosen source. Nothing stored, or a value this copy doesn't know, is off."""
    stored = settings.get("analyst_source")
    return stored if stored in ANALYST_SOURCES else "off"


def chosen(settings: Settings, helper: Any, massive: Any = None) -> Any:
    """The source to ask now. `helper` is the engine's one client for the program on this Mac and
    `massive` its one Massive source, each given back as it is when that is the choice."""
    return {"helper": helper, "massive": massive}.get(analyst_source(settings)) or NoSource()


def _figureless(state: str, note: str | None, ticker: str, day: date) -> dict[str, Any]:
    """A side view's answer with a line in place of figures."""
    return {
        "state": state,
        "note": note,
        "ticker": ticker,
        "asof": day.isoformat(),
        "asof_text": format_value("date", day),
        "rebuilt": False,
        "stale": [],
        "n_firms": None,
        "sides": None,
        "target": None,
        "firms": None,
        "firms_note": None,
        "ranked_of": None,
        "tracks_asof_text": None,
        "changes": None,
        "changes_note": None,
        "check": None,
        "check_note": None,
    }


class NoSource:
    """Off: no request, no panel, and the off line."""

    async def panel(self, ticker: str, day: date) -> None:
        return None

    async def view(self, ticker: str, day: date) -> dict[str, Any]:
        return _figureless("off", OFF_LINE, ticker, day)

    async def saved_view(self, ticker: str, day: date, rawstore, run_id: str) -> dict[str, Any]:
        return await self.view(ticker, day)
