"""The engine's updated version of a report (a section refresh): its records and what it leaves
out of Goal 1 and the typical figures. Every run here uses the fake data and the fake AI tool."""

from __future__ import annotations

import json

from tearsheet import batch, goal1
from tearsheet.pipeline import typical_seconds
from tearsheet.prompts import load_prompt
from tests.test_pipeline import run_full as _run_full


def run_full(database, tmp_path):
    """One finished full report on the fake company, written to its own folder."""
    return _run_full(database, tmp_path)


def mark_as_update(conn, run_id: str, *, of: str) -> None:
    """Make a finished run an update of the report `of`."""
    with conn:
        conn.execute("UPDATE runs SET updates_report_id = ? WHERE run_id = ?", (of, run_id))


def test_every_run_records_its_prompt_versions(database, tmp_path):
    run_full(database, tmp_path)
    row = database.conn.execute(
        "SELECT prompt_versions_json, updates_report_id FROM runs"
    ).fetchone()
    versions = json.loads(row[0])
    assert versions == {
        name: load_prompt(name).version for name in ("narrate", "extract", "skeptic", "news_search")
    }
    assert row[1] is None


def test_updates_never_count_toward_goal1_or_the_typical_figures(database, tmp_path):
    conn = database.conn
    run_ids = []
    for k in range(batch.TYPICAL_MIN_RUNS):
        _, result = run_full(database, tmp_path / f"r{k}")
        run_ids.append(result.run_id)
    # Full reports are counted, so the checks below say something once they are updates.
    assert len(goal1.counted_reports(conn, goal1_round=1)) == batch.TYPICAL_MIN_RUNS
    assert batch.typical_report(conn) is not None
    assert typical_seconds(conn) is not None
    for run_id in run_ids:
        mark_as_update(conn, run_id, of="rep-older")
    assert goal1.counted_reports(conn, goal1_round=1) == []
    assert batch.typical_report(conn) is None
    assert typical_seconds(conn) is None
