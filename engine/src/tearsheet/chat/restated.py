"""Measures saved by an older method, worked out again by today's, from the same filings.

A saved report never changes, so a mistake the method has since put right (debt read as almost
nothing, earnings in the shares of before a split) stays in it. Ask would repeat it, and pick
companies by it. Here each such measure is worked out again from the very files its run read, as
of that run's day: only the method is new. The database is never written to. What is worked out
is kept beside it in `ask-figures.sqlite`, which can be thrown away.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import sqlite3
import subprocess
import sys
import threading
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import fields
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from tearsheet import METHOD_CODE_VERSION
from tearsheet.data import sec as sec_data
from tearsheet.data.prices import PriceStore
from tearsheet.metrics import (
    NEEDS_DEBT,
    CompanyInputs,
    Metric,
    compute_metrics,
    inputs_from,
)
from tearsheet.normalize import Financials, newest_period
from tearsheet.pipeline import FACTS_AGE_CHECK_DAYS, FACTS_LAG_DAYS
from tearsheet.rawstore import RawStore
from tearsheet.render import format_value
from tearsheet.report_numbers import run_price_date
from tearsheet.scoring import MomentumScaling, score_group
from tearsheet.valuation.common import debt_is_missing

log = logging.getLogger(__name__)

FILE_NAME = "ask-figures.sqlite"
# The method version from which saved measures are right as they stand.
RIGHT_SINCE = 7
COUNT_DEBT = (*NEEDS_DEBT, "interest_coverage")
PARTS_COUNTING_DEBT = ("profitability", "valuation", "balance sheet")
# Not worked out from filings, so the saved value stands.
KEPT = "momentum_12m"
# Sectors whose peers' kinds (bank, insurer, REIT) a run looks up (Run.fetch).
FINANCIAL_SECTORS = ("Financials", "Real Estate")
# Figures no method change touched: when they come out differently, the run read other files.
SAME = (("operating_margin", "revenue"), ("asset_growth", "total_assets"))

# One open at a time: a file that can't be read is deleted and made again.
_opening = threading.Lock()
# Not set while the file is being filled (`fill_apart`).
filled = threading.Event()
filled.set()
# A question about more companies than this waits for that, at most this many seconds.
MANY, LONGEST_WAIT = 20, 180

Measure = tuple[float | None, dict[str, Any]]


def _finite(value: float | None) -> float | None:
    return None if value is None or math.isinf(value) else value


class Restated:
    """One question's reader, or the background job's. Used on one thread."""

    def __init__(
        self,
        conn: sqlite3.Connection,
        raw_dir: Path,
        predecessors: Mapping[int, Sequence[int]],
        path: Path | None = None,
    ):
        from tearsheet.methodology import load

        self.conn, self.raw_dir, self.predecessors = conn, raw_dir, predecessors
        self.prices = PriceStore(conn)
        self.method = load()
        self._runs: dict[str, dict[str, Any]] = {}
        with _opening:
            self._cache = self._open(path or raw_dir.with_name(FILE_NAME))

    # --- what it keeps ------------------------------------------------------------------------

    @staticmethod
    def _open(path: Path) -> sqlite3.Connection | None:
        """Without it (a full disk, a broken file) everything still works, only slower."""
        for again in (True, False):
            conn = None
            try:
                conn = sqlite3.connect(path, timeout=10)
                conn.execute("PRAGMA journal_mode = WAL")
                conn.execute(
                    "CREATE TABLE IF NOT EXISTS kept (key TEXT PRIMARY KEY, json TEXT NOT NULL)"
                )
                path.chmod(0o600)
                return conn
            except (sqlite3.Error, OSError) as exc:
                if conn is not None:
                    conn.close()
                broken = isinstance(exc, sqlite3.DatabaseError) and not isinstance(
                    exc, sqlite3.OperationalError
                )
                if not (broken and again):
                    log.warning("worked-out figures can't be kept: %s", exc)
                    return None
                for suffix in ("", "-wal", "-shm"):
                    path.with_name(path.name + suffix).unlink(missing_ok=True)
        return None

    def close(self) -> None:
        if self._cache is not None:
            self._cache.close()

    def _kept(self, key: str) -> Any:
        if self._cache is None:
            return None
        try:
            row = self._cache.execute("SELECT json FROM kept WHERE key = ?", (key,)).fetchone()
            return json.loads(row[0]) if row else None
        except (sqlite3.Error, ValueError):
            return None

    def _keep(self, key: str, value: Any) -> None:
        if self._cache is None:
            return
        try:
            with self._cache:
                self._cache.execute(
                    "INSERT OR REPLACE INTO kept (key, json) VALUES (?, ?)",
                    (key, json.dumps(value)),
                )
        except sqlite3.Error as exc:
            log.info("a worked-out figure wasn't kept: %s", exc)

    # --- the run and its files ----------------------------------------------------------------

    def _run(self, run_id: str) -> dict[str, Any]:
        if run_id not in self._runs:
            row = self.conn.execute(
                "SELECT r.cik, r.started_at, r.ended_at, r.method_code_version, c.sector"
                " FROM runs r LEFT JOIN companies c ON c.cik = r.cik WHERE r.run_id = ?",
                (run_id,),
            ).fetchone()
            started = datetime.fromisoformat(row["started_at"])
            started = started if started.tzinfo else started.replace(tzinfo=UTC)
            self._runs[run_id] = {
                "id": run_id,
                "cik": row["cik"],
                "sector": row["sector"],
                "old": int(row["method_code_version"] or 0) < RIGHT_SINCE,
                "day": started.astimezone(UTC).date(),
                "until": row["ended_at"] or row["started_at"],
                "priced": run_price_date(self.conn, run_id),
            }
        return self._runs[run_id]

    def is_old(self, run_id: str) -> bool:
        return self._run(run_id)["old"]

    def _file(self, run: dict[str, Any], url: str) -> str | None:
        """The stored copy the run read: the one logged for it, else the newest by its end."""
        if "files" not in run:
            run["files"] = {
                r[0]: r[1]
                for r in self.conn.execute(
                    "SELECT request_key, raw_hash FROM fetch_log WHERE run_id = ?"
                    " ORDER BY fetched_at, fetch_id",
                    (run["id"],),
                )
            }
        if url in run["files"]:
            return run["files"][url]
        row = self.conn.execute(
            "SELECT raw_hash FROM fetch_log WHERE request_key = ? AND fetched_at <= ?"
            " ORDER BY fetched_at DESC, fetch_id DESC LIMIT 1",
            (url, run["until"]),
        ).fetchone()
        return row[0] if row else None

    def _json(self, raw_hash: str) -> dict[str, Any]:
        return json.loads(RawStore.read(self.raw_dir, raw_hash))

    def _class(self, run: dict[str, Any], cik: int) -> str:
        """Bank, insurer, REIT or none, as the run had it: a peer's was looked up only in the
        sectors where it matters."""
        if cik != run["cik"] and run["sector"] not in FINANCIAL_SECTORS:
            return ""
        row = self.conn.execute(
            "SELECT financial_class FROM companies WHERE cik = ?", (cik,)
        ).fetchone()
        return (row[0] or "") if row else ""

    def _newer_report(
        self, run: dict[str, Any], cik: int, newest: date | None
    ) -> tuple[sec_data.Filing, str] | None:
        """As Run._with_newer_report: the filing whose own figures the run added, and its stored
        copy, when SEC's file stopped before it."""
        day = run["day"]
        if cik != run["cik"] and newest and (day - newest).days <= FACTS_AGE_CHECK_DAYS:
            return None
        listed = self._file(run, sec_data.SUBMISSIONS_URL.format(cik=cik))
        if listed is None:
            return None
        key = f"filing:{listed}:{cik}:{day}:{newest}"
        kept = self._kept(key)
        if kept is None:
            newer = [
                f
                for f in sec_data.filings_from(
                    self._json(listed).get("filings", {}).get("recent", {}), cik
                )
                if f.form in ("10-Q", "10-K")
                and f.primary_document
                and f.report_date is not None
                and f.filed <= day
                and (newest is None or f.report_date > newest + timedelta(days=FACTS_LAG_DAYS))
            ]
            last = max(newer, key=lambda f: (f.filed, f.accession), default=None)
            kept = [last.accession] if last else []
            self._keep(key, kept)
        if not kept:
            return None
        recent = self._json(listed)["filings"]["recent"]
        filing = next(f for f in sec_data.filings_from(recent, cik) if f.accession == kept[0])
        stored = self._file(run, filing.url(filing.primary_document))
        return (filing, stored) if stored else None

    def _inputs(self, run: dict[str, Any], cik: int) -> tuple[CompanyInputs, float | None]:
        """What the measures are worked out from but the price, and the share count its market
        value is on. Raises LookupError when the files aren't there. What is kept is named by
        everything it depends on, so a company in many reports' groups is read once."""
        first = self._file(run, sec_data.COMPANY_FACTS_URL.format(cik=cik))
        if first is None or run["priced"] is None:
            raise LookupError(f"no stored figures for {cik}")
        files = [first] + [
            h
            for old in self.predecessors.get(cik, ())
            if (h := self._file(run, sec_data.COMPANY_FACTS_URL.format(cik=old)))
        ]
        facts: dict[str, Any] | None = None

        def read() -> dict[str, Any]:
            nonlocal facts
            if facts is None:
                facts = self._json(files[0])
                for h in files[1:]:
                    facts = sec_data.merge_company_facts(facts, self._json(h))
            return facts

        day_key = f"newest:{'+'.join(files)}:{run['day']}"
        end = self._kept(day_key)
        if end is None:
            found = newest_period(read(), as_of=run["day"])
            end = [found.isoformat() if found else None]
            self._keep(day_key, end)
        newer = self._newer_report(run, cik, date.fromisoformat(end[0]) if end[0] else None)
        reit = self._class(run, cik) == "reit"
        splits = sorted((str(d), r) for d, r in self.prices.splits(cik).items())
        parts = [METHOD_CODE_VERSION, cik, files, newer and newer[1], run["day"], reit, splits]
        if splits:  # the price's day only says whose shares the figures are in
            parts.append(run["priced"])
        key = "inputs:" + hashlib.sha256(json.dumps(parts, default=str).encode()).hexdigest()
        kept = self._kept(key)
        if kept is not None:
            return CompanyInputs(**kept["inputs"]), kept["shares"]
        whole = read()
        if newer is not None:
            filing, stored = newer
            extra = sec_data.inline_facts(
                RawStore.read(self.raw_dir, stored),
                accession=filing.accession,
                form=filing.form,
                filed=filing.filed,
            )
            if any((extra.get("facts") or {}).get("us-gaap", {}).values()):
                whole = sec_data.merge_company_facts(whole, extra)
        fin = Financials(
            whole,
            as_of=run["day"],
            split_factor=lambda after, up_to: self.prices.split_factor(
                cik, after=after, up_to=up_to
            ),
            reit=reit,
        )
        count = fin.shares("shares_outstanding", price_date=run["priced"])
        made = inputs_from(
            fin, cik=cik, price=None, price_date=run["priced"], market_value=None, momentum=None
        )
        shares = count.value if count else None
        plain = {f.name: getattr(made, f.name) for f in fields(CompanyInputs)}
        self._keep(key, {"inputs": plain, "shares": shares})
        return made, shares

    # --- the measures -------------------------------------------------------------------------

    def _saved(self, run_id: str, cik: int | None = None) -> dict[int, dict[str, Measure]]:
        sql, args = "SELECT cik, name, value, inputs_json FROM metrics WHERE run_id = ?", [run_id]
        if cik is not None:
            sql, args = f"{sql} AND cik = ?", [run_id, cik]  # type: ignore[list-item]
        out: dict[int, dict[str, Measure]] = {}
        for r in self.conn.execute(sql, args):
            try:
                found = json.loads(r["inputs_json"] or "{}")
            except ValueError:
                found = {}
            out.setdefault(r["cik"], {})[r["name"]] = (
                r["value"],
                found if isinstance(found, dict) else {},
            )
        return out

    def _again(
        self, run: dict[str, Any], cik: int, saved: Mapping[str, Measure]
    ) -> dict[str, Metric]:
        """One company's measures by today's method. When the files can't be read, or give other
        figures than the run had, those that count debt are left out: they may be wrong."""
        stands = {n: Metric(n, v, i) for n, (v, i) in saved.items()}
        try:
            found, shares = self._inputs(run, cik)
        except (LookupError, OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            log.info("the measures of %s weren't worked out again: %s", cik, exc)
            return stands | {n: Metric(n, None, {}, "not known") for n in COUNT_DEBT if n in stands}
        for name, key in SAME:
            then = saved.get(name, (None, {}))[1].get(key)
            now = getattr(found, key)
            if then is not None and (now is None or abs(now - then) > 1e-6 * abs(then)):
                log.info("the files of %s give another %s than its run had", cik, key)
                return stands | {
                    n: Metric(n, None, {}, "not known") for n in COUNT_DEBT if n in stands
                }
        price = saved.get("earnings_yield", (None, {}))[1].get("price")
        # A company whose share count is only on its filings' cover keeps the run's market value.
        value = saved.get("free_cash_flow_yield", (None, {}))[1].get("market_value")
        if shares and price:
            value = shares * price
        plain = {f.name: getattr(found, f.name) for f in fields(CompanyInputs)}
        whole = CompanyInputs(**plain | {"price": price, "market_value": value})
        made = compute_metrics(
            whole,
            financial_class=self._class(run, cik),
            debt_missing=debt_is_missing(whole, self.method.valuation),
        )
        return {n: made[n] if n in made and n != KEPT else m for n, m in stands.items()}

    def measures(self, run_id: str, cik: int) -> dict[str, Measure] | None:
        """One company's measures as today's method gives them, or None when the saved ones
        already are."""
        run = self._run(run_id)
        if not run["old"]:
            return None
        saved = self._saved(run_id, cik).get(cik)
        if not saved:
            return None
        return {n: (_finite(m.value), m.inputs) for n, m in self._again(run, cik, saved).items()}

    def outdated(self, run_id: str, cik: int, kinds: Mapping[str, str]) -> set[str]:
        """How a run's report wrote the measures today's method gives differently ("-0.7×"), so
        a sentence quoting one can be left out."""
        again = self.measures(run_id, cik)
        if again is None:
            return set()
        saved = self._saved(run_id, cik)[cik]
        then = {format_value(k, saved[n][0]) for n, k in kinds.items() if n in saved}
        now = {format_value(k, again[n][0]) for n, k in kinds.items() if n in again}
        return then - now - {format_value("", None)}

    def parts(self, run_id: str, shown: Mapping[str, int]) -> dict[str, int]:
        """A report's score parts (`shown`) with every company in its group measured by today's
        method. No method change touched the parts that don't count debt: when those come out
        differently, or can't be worked out, the ones that do are left out."""
        if not self.is_old(run_id):
            return dict(shown)
        made = self._parts(run_id)
        if made is not None and all(
            made.get(n) == v for n, v in shown.items() if n not in PARTS_COUNTING_DEBT
        ):
            return {n: made[n] for n in shown if n in made}
        log.info("the score parts of run %s couldn't be worked out again", run_id)
        return {n: v for n, v in shown.items() if n not in PARTS_COUNTING_DEBT}

    def _parts(self, run_id: str) -> dict[str, int] | None:
        run = self._run(run_id)
        key = f"parts:{METHOD_CODE_VERSION}:{run_id}"
        kept = self._kept(key)
        if kept is not None:
            return kept
        group = {c: self._again(run, c, saved) for c, saved in self._saved(run_id).items()}
        if run["cik"] not in group:
            return None
        made = score_group(
            group,
            self.method.weights,
            scaling=MomentumScaling(False, ""),  # it changes a part's weight, not the part
            financial_members={c for c in group if self._class(run, c) in ("bank", "insurer")},
        ).factors[run["cik"]]
        out = {name.replace("_", " "): int(f"{v:.0f}") for name, v in made.items()}
        self._keep(key, out)
        return out

    def wait_for_many(self, count: int) -> None:
        """A question about most of the index waits for what is being worked out already."""
        if count > MANY and not filled.is_set():
            filled.wait(LONGEST_WAIT)

    # --- ahead of time ------------------------------------------------------------------------

    def fill(self, stop: Callable[[], bool] = lambda: False) -> None:
        """Work out what a question about the whole index needs, so it needn't wait."""
        for run_id in self._shown():
            if stop():
                return
            if self.is_old(run_id):
                self._parts(run_id)
        for run_id, cik in self._newest():
            if stop():
                return
            if self.is_old(run_id):
                self.measures(run_id, cik)

    def _shown(self) -> Iterable[str]:
        """Each company's newest report's run."""
        return [
            r[0]
            for r in self.conn.execute(
                "SELECT run_id FROM (SELECT r.run_id, ROW_NUMBER() OVER (PARTITION BY u.cik"
                " ORDER BY r.created_at DESC, r.rowid DESC) AS place FROM reports r"
                " JOIN runs u ON u.run_id = r.run_id WHERE r.report_id NOT IN"
                " (SELECT report_id FROM hidden_reports)) WHERE place = 1"
            )
        ]

    def _newest(self) -> list[tuple[str, int]]:
        """Each company's newest measured run."""
        return [
            (r[0], r[1])
            for r in self.conn.execute(
                "SELECT run_id, cik FROM (SELECT m.run_id, m.cik, ROW_NUMBER() OVER (PARTITION BY"
                " m.cik ORDER BY u.started_at DESC, m.rowid DESC) AS place FROM metrics m"
                " JOIN runs u ON u.run_id = m.run_id WHERE m.name = 'operating_margin')"
                " WHERE place = 1"
            )
        ]


# --- in a process of its own ------------------------------------------------------------------
# A minute or two of steady work once. On one of the engine's own threads it holds up every other
# request for as long as it lasts, so it runs in a low-priority process beside it.


def fill_apart(db_path: Path, raw_dir: Path, stop: threading.Event) -> None:
    """Fill the file from another process, and wait for it. Ended early when `stop` is set."""
    helper = subprocess.Popen(
        [sys.executable, "-I", "-B", "-m", __name__, str(db_path), str(raw_dir)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,  # the engine's own output is the app's line to it
        stderr=subprocess.DEVNULL,
    )
    try:
        while helper.poll() is None and not stop.wait(0.2):
            pass
    finally:
        if helper.poll() is None:
            helper.terminate()
        code = helper.wait()
    if code and not stop.is_set():
        log.warning("the older measures weren't all worked out again (exit %s)", code)


def _main(db_path: str, raw_dir: str) -> None:
    from tearsheet.chat.gather import read_only
    from tearsheet.chat.names import Names

    os.nice(10)
    engine = os.getppid()
    conn = read_only(Path(db_path))
    made = Restated(conn, Path(raw_dir), Names(conn).predecessors)
    try:
        made.fill(lambda: os.getppid() != engine)  # the engine is gone
    finally:
        made.close()
        conn.close()


if __name__ == "__main__":
    _main(*sys.argv[1:])
