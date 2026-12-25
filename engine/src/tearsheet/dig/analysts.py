"""The analysts part: analystdb's view (consensus, firms, recent changes, the trust check), as
of the snapshot day, beside our own levels. With no source of analyst ratings chosen the part is
off, with the source's own line and no view. Display here; Phase 2's take reads the same
answers, stored before they are used (AnalystDB.saved_view)."""

from __future__ import annotations

from typing import Any

OURS = ("bear", "base", "bull", "buy_trigger", "sell_trigger")


def analysts_part(view: dict[str, Any], levels_today: dict[str, Any] | None) -> dict[str, Any]:
    """`view` is the chosen source's saved_view answer (data/analyst_sources.py);
    `levels_today` the target's levels."""
    state = view.get("state")
    ours = {k: levels_today.get(k) for k in OURS} if levels_today else None
    if state == "off":
        return {"state": "off", "note": view["note"], "view": None, "ours": ours}
    if state == "ok":
        part = {"state": "ok", "note": None}
    elif state == "missing":
        part = {"state": "off", "note": "analystdb has no ratings for this company."}
    else:
        part = {"state": "down", "note": "analystdb didn’t answer."}
    return {**part, "view": view, "ours": ours}
