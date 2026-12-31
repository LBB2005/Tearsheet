"""Time a real line of reports, and compare its reliability with the same companies' last reports.

It runs the engine as the app does (`tearsheet.cli serve`) on a COPY of the data folder, writes a
full report on each company, and prints one line per report, then the start, end and total time
(waits included), how many finished, the AI calls per report, and the share of claims the checks
removed beside that of the companies' latest full reports from before. Live: it uses the AI plan
and the saved data keys. Run it from engine/:

    uv run python ../scripts/bench_line.py --data-dir <copy> --count 50 --skip 0 --out line1.json
"""

from __future__ import annotations

import argparse
import json
import queue
import sqlite3
import statistics
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

from tearsheet import config

FULL = "r.mode = 'full' AND r.updates_report_id IS NULL"


def companies(conn: sqlite3.Connection, count: int, skip: int) -> list[str]:
    """The next `count` S&P 500 companies by index weight that have a finished full report to
    compare with (one per company), after the first `skip`."""
    from tearsheet.data.membership import stored_or_bundled

    have = {r[0] for r in conn.execute(f"SELECT cik FROM runs r WHERE status = 'done' AND {FULL}")}
    seen, out = set(), []
    for row in sorted(stored_or_bundled(conn).rows, key=lambda r: -r.weight):
        if row.cik in have and row.cik not in seen:
            seen.add(row.cik)
            out.append(row.ticker)
    return out[skip : skip + count]


def claims(conn: sqlite3.Connection, run_ids: list[str]) -> tuple[int, int]:
    """The claims of these runs' reports, and how many of them the checks removed."""
    marks = ",".join("?" * len(run_ids))
    row = conn.execute(
        "SELECT COUNT(*), COALESCE(SUM(c.removed), 0) FROM claims c JOIN reports p USING (report_id)"
        f" WHERE p.run_id IN ({marks})",
        run_ids,
    ).fetchone()
    return row[0], row[1]


def side(conn: sqlite3.Connection, run_ids: list[str]) -> dict:
    marks = ",".join("?" * len(run_ids))
    rows = conn.execute(
        f"SELECT status, ai_calls, started_at, ended_at FROM runs WHERE run_id IN ({marks})",
        run_ids,
    ).fetchall()
    total, removed = claims(conn, run_ids)
    seconds = [
        (datetime.fromisoformat(r[3]) - datetime.fromisoformat(r[2])).total_seconds()
        for r in rows
        if r[3]
    ]
    return {
        "reports": len(rows),
        "complete": sum(r[0] == "done" for r in rows),
        "claims": total,
        "removed": removed,
        "removed_share": removed / total if total else 0.0,
        "ai_calls": statistics.mean([r[1] for r in rows]) if rows else 0.0,
        "ai_calls_least": min([r[1] for r in rows], default=0),
        "median_minutes": statistics.median(seconds) / 60 if seconds else 0.0,
    }


class Engine:
    def __init__(self, data_dir: Path, log: Path):
        self.log = log.open("w")
        self.process = subprocess.Popen(
            [sys.executable, "-m", "tearsheet.cli", "--data-dir", str(data_dir), "serve"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=self.log,
            text=True,
        )
        self.messages: queue.Queue[dict | None] = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()
        self.last_id = 0

    def _read(self) -> None:
        for line in self.process.stdout:
            self.messages.put(json.loads(line))
        self.messages.put(None)

    def next(self, timeout: float) -> dict:
        message = self.messages.get(timeout=timeout)
        if message is None:
            raise SystemExit("The engine stopped. Its log says why.")
        return message

    def call(self, method: str, params: dict, notes: list[dict], timeout: float = 120) -> dict:
        self.last_id += 1
        request = {"jsonrpc": "2.0", "id": self.last_id, "method": method, "params": params}
        self.process.stdin.write(json.dumps(request) + "\n")
        self.process.stdin.flush()
        while True:
            message = self.next(timeout)
            if message.get("id") == self.last_id:
                if "error" in message:
                    raise SystemExit(f"{method}: {message['error']['message']}")
                return message["result"]
            notes.append(message)

    def close(self) -> None:
        self.process.stdin.close()
        self.process.wait(60)
        self.log.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--data-dir", type=Path, required=True, help="a copy of the data folder")
    parser.add_argument("--count", type=int, default=50)
    parser.add_argument("--skip", type=int, default=0)
    parser.add_argument("--out", type=Path, required=True, help="where the results go (JSON)")
    args = parser.parse_args()

    folder = args.data_dir.resolve()
    real = config.DEFAULT_DATA_DIR.resolve()
    if folder == real or real in folder.parents or folder in real.parents:
        raise SystemExit("That is the real data folder. Give a copy of it.")
    db = folder / "tearsheet.sqlite"
    if not db.is_file():
        raise SystemExit(f"No database at {db}.")

    conn = sqlite3.connect(db, timeout=60)
    backups = folder / "backups"
    if not backups.resolve().is_relative_to(Path.home().resolve()):
        raise SystemExit("Keep the copy in your home folder, so its backups stay with it.")
    backups.mkdir(exist_ok=True)
    settings = config.Settings(conn)
    settings.set("backup_dir", str(backups))
    settings.set("prices_backfill", "off")
    tickers = companies(conn, args.count, args.skip)
    with conn:
        conn.execute("DELETE FROM evidence_cache")
    print(
        f"Evidence cache rows: {conn.execute('SELECT COUNT(*) FROM evidence_cache').fetchone()[0]}"
    )
    print(f"{len(tickers)} companies: {' '.join(tickers)}", flush=True)

    engine = Engine(folder, args.out.with_suffix(".engine.log"))
    notes: list[dict] = []
    before = engine.call("get_line", {}, notes)
    if before["waiting"] or before["paused"]:
        engine.call("clear_line", {}, notes)
    started = datetime.now().astimezone()
    clock = time.monotonic()
    added = engine.call("add_to_line", {"queries": tickers, "existing": "full"}, notes, 600)
    if len(added["items"]) != len(tickers):
        raise SystemExit(f"Left out: {added['skipped']}")
    print(f"Start {started:%Y-%m-%d %H:%M:%S}", flush=True)

    state, seen, most, pauses, needs = added["line"], 0, 0, [], None
    while True:
        message = notes.pop(0) if notes else engine.next(1800)
        if message.get("method") != "line_changed":
            continue
        state = message["params"]
        most = max(most, len(state["together"]))
        for item in state["finished"][seen:]:
            seen += 1
            why = f" {item['code']}: {item['message']}" if item["outcome"] != "ready" else ""
            print(
                f"{(time.monotonic() - clock) / 60:5.1f} min  {seen:3}  {item['ticker']:6}"
                f"{item['outcome']}{why}",
                flush=True,
            )
        seen = min(seen, len(state["finished"]))
        pause = state["paused"]
        if pause and (not pauses or pauses[-1] != pause):
            pauses.append(pause)
            print(
                f"PAUSED {pause['code']}: {pause['message']} {pause['wait_until'] or ''}",
                flush=True,
            )
        if not state["together"]:
            if pause and not pause["wait_until"]:
                needs = pause
                break
            if not pause and not state["waiting"]:
                break
    ended, minutes = datetime.now().astimezone(), (time.monotonic() - clock) / 60
    engine.close()

    run_ids = [i["run_id"] for i in state["finished"] if i["run_id"]]
    marks = ",".join("?" * len(run_ids))
    ciks = [r[0] for r in conn.execute(f"SELECT cik FROM runs WHERE run_id IN ({marks})", run_ids)]
    baseline = []
    for cik in ciks:
        row = conn.execute(
            f"SELECT run_id FROM runs r WHERE cik = ? AND {FULL} AND run_id NOT IN ({marks})"
            " AND status IN ('done', 'done_incomplete') ORDER BY started_at DESC LIMIT 1",
            (cik, *run_ids),
        ).fetchone()
        if row:
            baseline.append(row[0])
    result = {
        "start": started.isoformat(timespec="seconds"),
        "end": ended.isoformat(timespec="seconds"),
        "minutes": round(minutes, 2),
        "asked": len(tickers),
        "most_together": most,
        "pauses": pauses,
        "needs": needs,
        "tickers": tickers,
        "now": side(conn, run_ids),
        "before": side(conn, baseline),
        "outcomes": {i["ticker"]: i["outcome"] for i in state["finished"]},
    }
    args.out.write_text(json.dumps(result, indent=1))
    now, was = result["now"], result["before"]
    print(f"\nStart    {result['start']}\nEnd      {result['end']}\nTotal    {minutes:.1f} min")
    print(f"Finished {now['complete']} of {len(tickers)} complete, {most} side by side at most")
    print(f"AI calls {now['ai_calls']:.1f} a report on average, {now['ai_calls_least']} at least")
    print(f"\n{'':22}{'before':>10}{'this line':>12}")
    for label, key, form in (
        ("Reports", "reports", "{:d}"),
        ("Complete", "complete", "{:d}"),
        ("Claims", "claims", "{:d}"),
        ("Removed by checks", "removed", "{:d}"),
        ("Share removed", "removed_share", "{:.1%}"),
        ("AI calls a report", "ai_calls", "{:.1f}"),
        ("Median minutes", "median_minutes", "{:.2f}"),
    ):
        print(f"{label:22}{form.format(was[key]):>10}{form.format(now[key]):>12}")
    print(
        f"Change in share removed: {(now['removed_share'] - was['removed_share']) * 100:+.1f} points"
    )
    return 0 if needs is None else 2


if __name__ == "__main__":
    raise SystemExit(main())
