"""The prediction log (design item 35, Technical Plan §10).

The first run that produces a rating starts a rolling 30-day window for that company (30 × 24
hours from the official run's start), and that run's prediction is official. Later runs in the
window save a report but no prediction. Failed runs and withheld ratings don't use the slot,
because they never get here. A run with no valid valuation is official: rated Hold, with no
range or probability. Code only inserts prediction rows; database triggers reject updates,
deletes and a row put in again over an existing one (0005). Each official prediction is followed
by a backup; a failed backup is logged and doesn't undo the prediction.
"""

from __future__ import annotations

import csv
import json
import logging
import sqlite3
import uuid
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from tearsheet.db import backup
from tearsheet.http import EASTERN

log = logging.getLogger(__name__)

WINDOW = timedelta(days=30)


@dataclass(frozen=True)
class Prediction:
    run_id: str
    cik: int
    ticker: str
    share_class: str
    run_at: datetime
    score: float
    rating: str
    probability: float | None
    bear: float | None
    base: float | None
    bull: float | None
    uncertainty: str
    percentile_lines: dict[str, float]
    accessions: list[str]
    latest_acceptance_at: datetime
    methodology_hash: str
    method_code_version: int
    engine_version: str
    ai_tool: str
    model_ids: list[str] = field(default_factory=list)
    inputs_hash: str = ""


def slot_open(conn: sqlite3.Connection, cik: int, run_start: datetime) -> bool:
    """Whether a run starting now would be official for this company."""
    row = conn.execute(
        "SELECT MAX(run_at) FROM predictions WHERE cik = ? AND run_at <= ?",
        (cik, run_start.isoformat()),
    ).fetchone()
    if not row or row[0] is None:
        return True
    return run_start >= datetime.fromisoformat(row[0]) + WINDOW


def previous_official(
    conn: sqlite3.Connection, cik: int, before: datetime
) -> tuple[str, str] | None:
    """The latest official rating made before this run started, for display only."""
    row = conn.execute(
        "SELECT rating, run_at FROM predictions WHERE cik = ? AND run_at < ? ORDER BY run_at DESC LIMIT 1",
        (cik, before.isoformat()),
    ).fetchone()
    return (row[0], row[1]) if row else None


def log_if_official(conn: sqlite3.Connection, p: Prediction, *, backup_dir: Path) -> str | None:
    """Insert the prediction if this run is official; back up the database. Returns its ID.

    The check and the insert are one write transaction (BEGIN IMMEDIATE), so two runs for one
    company (the app's line and a terminal `run --full`, say) can't both find the slot open.
    A prediction already logged inside 30 days *after* this run's start also closes the slot:
    a run that started first but reached its rating second doesn't log a second one."""
    prediction_id = f"pred-{uuid.uuid4().hex[:12]}"
    if conn.in_transaction:
        conn.commit()
    conn.execute("BEGIN IMMEDIATE")
    try:
        later = conn.execute(
            "SELECT 1 FROM predictions WHERE cik = ? AND run_at > ? AND run_at < ? LIMIT 1",
            (p.cik, p.run_at.isoformat(), (p.run_at + WINDOW).isoformat()),
        ).fetchone()
        if later or not slot_open(conn, p.cik, p.run_at):
            conn.rollback()
            return None
        previous = previous_official(conn, p.cik, p.run_at)
        conn.execute(
            "INSERT INTO predictions (prediction_id, run_id, cik, ticker, share_class, run_at, score, rating,"
            " previous_rating, previous_rating_at, probability, bear, base, bull, uncertainty,"
            " percentile_lines_json, accessions_json, latest_acceptance_at, methodology_hash,"
            " method_code_version, engine_version, ai_tool, model_ids_json, inputs_hash)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                prediction_id,
                p.run_id,
                p.cik,
                p.ticker,
                p.share_class,
                p.run_at.isoformat(),
                p.score,
                p.rating,
                previous[0] if previous else None,
                previous[1] if previous else None,
                p.probability,
                p.bear,
                p.base,
                p.bull,
                p.uncertainty,
                json.dumps(p.percentile_lines),
                json.dumps(p.accessions),
                p.latest_acceptance_at.isoformat(),
                p.methodology_hash,
                p.method_code_version,
                p.engine_version,
                p.ai_tool,
                json.dumps(p.model_ids),
                p.inputs_hash,
            ),
        )
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    try:
        backup(conn, backup_dir)
    except Exception:  # noqa: BLE001 - the prediction is stored; a failed copy mustn't fail the run
        log.exception("The backup after prediction %s failed", prediction_id)
    return prediction_id


def export_log(conn: sqlite3.Connection, folder: Path) -> tuple[Path, Path]:
    """The log and grades as CSV and JSON (`tearsheet-engine export-log`)."""
    folder.mkdir(parents=True, exist_ok=True)
    conn.row_factory = sqlite3.Row
    predictions = [dict(r) for r in conn.execute("SELECT * FROM predictions ORDER BY run_at")]
    grades = [
        dict(r) for r in conn.execute("SELECT * FROM grades ORDER BY prediction_id, horizon_months")
    ]
    csv_path = folder / "predictions.csv"
    with csv_path.open("w", newline="") as handle:
        if predictions:
            writer = csv.DictWriter(handle, fieldnames=list(predictions[0]))
            writer.writeheader()
            writer.writerows(predictions)
    for row in predictions:
        for key in ("percentile_lines_json", "accessions_json", "model_ids_json"):
            row[key.removesuffix("_json")] = json.loads(row.pop(key))
    json_path = folder / "predictions.json"
    json_path.write_text(json.dumps({"predictions": predictions, "grades": grades}, indent=2))
    return csv_path, json_path


def as_dict(p: Prediction) -> dict:
    return asdict(p)


# --- the prediction log page (docs/superpowers/specs/2026-11-08-prediction-log-page-design.md) ---


def _made_on(run_at: str) -> date:
    """The New York day a run was made: most evenings there are already the next day in UTC."""
    at = datetime.fromisoformat(run_at)
    return (at if at.tzinfo else at.replace(tzinfo=UTC)).astimezone(EASTERN).date()


def newest_reports(conn: sqlite3.Connection) -> dict[str, str]:
    """Each run's newest report, by run ID, in one read: asked one run at a time, each read goes
    through every report."""
    return {
        run_id: report_id
        for run_id, report_id in conn.execute(
            "SELECT run_id, report_id FROM reports ORDER BY created_at, rowid"
        )
    }


def summary_extras(
    conn: sqlite3.Connection, row: sqlite3.Row, reports: dict[str, str] | None = None
) -> dict:
    """What the log page shows beside a prediction: the company, the run's numbers, its report,
    and the report's price and today's, both in the prediction's shares. Reads only. `reports`:
    newest_reports, when it is read already."""
    from tearsheet.companies import report_close
    from tearsheet.data.prices import PriceStore, split_factor_after
    from tearsheet.valuation import saved as valuation_inputs

    company = conn.execute(
        "SELECT name, sector FROM companies WHERE cik = ?", (row["cik"],)
    ).fetchone()
    if reports is None:
        reports = newest_reports(conn)
    store = PriceStore(conn)
    share_class = row["share_class"] or ""
    latest = store.latest_close(row["cik"], share_class)
    # The prediction's figures are in the shares of the day its price closed. A run from before
    # that day was saved gives the day it was made, in New York.
    priced = valuation_inputs.price_day(conn, row["run_id"])
    made = priced or _made_on(row["run_at"])
    splits = store.splits(row["cik"], share_class)
    price = price_date = None
    if latest is not None:
        # New shares per old share since the prediction: multiply to get back to its shares.
        factor = split_factor_after(splits, made, up_to=latest[0])
        price, price_date = round(latest[1] * factor, 6), latest[0].isoformat()
    # report_close reads a company's main shares, so a prediction on another class has none.
    then = (
        report_close(store, row["cik"], row["run_at"], priced=priced) if not share_class else None
    )
    report_price = report_price_date = None
    if then is not None:
        # That close is from before the run: a split between the two is already in its shares.
        factor = split_factor_after(splits, then[0], up_to=made)
        report_price, report_price_date = round(then[1] / factor, 6), then[0].isoformat()
    return {
        "name": company[0] if company else None,
        "sector": company[1] if company else None,
        "share_class": share_class,
        "score": row["score"],
        "probability": row["probability"],
        "uncertainty": row["uncertainty"],
        "report_id": reports.get(row["run_id"]),
        "price": price,
        "price_date": price_date,
        "report_price": report_price,
        "report_price_date": report_price_date,
    }


def compare_prices(conn: sqlite3.Connection, ciks: list[int], since: str) -> dict:
    """The compare chart's lines: SPY's trading days from `since`, and each company's and SPY's
    total-return index on them (splits and dividends, as grading counts them). Reads only."""
    from tearsheet.charts import SPY_CIK, _index
    from tearsheet.data.prices import PriceStore

    store = PriceStore(conn)
    dates = [
        r[0]
        for r in conn.execute(
            "SELECT date FROM prices_daily WHERE cik = ? AND share_class = '' AND date >= ? ORDER BY date",
            (SPY_CIK, since),
        )
    ]
    unique = list(dict.fromkeys(ciks))
    return {
        "dates": dates,
        "spy": _index(store, [SPY_CIK], dates),
        "series": [{"cik": cik, "total": _index(store, [cik], dates)} for cik in unique],
    }
