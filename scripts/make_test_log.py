"""Make a data folder that holds a made-up prediction log, to look at the Log page and to time
its totals. Every company, price and rating in it is invented; the grades come from the grading
code. It never writes into a folder that exists.

    uv run --project engine python scripts/make_test_log.py FOLDER --batches 3 --companies 120

Batches are six months apart, counted back from today: with three, about 15, 9 and 3 months ago,
so the first is finished, the second has its 3- and 6-month grades and the third has none. The
oldest is under method version 4 and holds one prediction that could not be graded; the rest are
under version 5. With `--batches 0` the log is empty. `--time` prints how long the totals take.
"""

from __future__ import annotations

import argparse
import math
import random
import sys
import time
from datetime import UTC, date, datetime, timedelta
from datetime import time as clock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))

from tests.test_db import insert_prediction  # noqa: E402

from tearsheet import config  # noqa: E402
from tearsheet.data.prices import (  # noqa: E402
    SPY_CIK,
    PriceStore,
    last_completed_session,
    sessions_between,
)
from tearsheet.db import open_database  # noqa: E402
from tearsheet.grading import add_months, grade_due, load_rules, log_totals  # noqa: E402

SECTORS = ["Energy", "Financials", "Health Care", "Industrials", "Materials", "Utilities"]
FIRST_CIK = 9_900_000_000  # far past any number SEC has given out
PEERS = [FIRST_CIK - n for n in range(1, 9)]


def batch_days(today: date, batches: int) -> list[date]:
    """The day each batch was made, oldest first. The newest is 10 days short of its first grade."""
    newest = add_months(today, -3) + timedelta(days=10)
    return [add_months(newest, -6 * n) for n in reversed(range(batches))]


def store_prices(
    store: PriceStore, cik: int, days: list[date], rnd: random.Random, *, swing: float
) -> None:
    """A made-up walk from a made-up price."""
    price = rnd.uniform(20, 300)
    bars = []
    for day in days:
        stamp = datetime(day.year, day.month, day.day, 5, tzinfo=UTC).timestamp() * 1000
        bars.append({"t": int(stamp), "c": round(price, 2)})
        price *= math.exp(rnd.gauss(0.0003, swing))
    store.store_bars(cik, "", {"results": bars}, raw_hash="made-up")


def fill(database, *, batches: int, companies: int, now: datetime) -> None:
    rnd = random.Random(20261224)
    conn, store = database.conn, PriceStore(database.conn)
    last = last_completed_session(now)
    made_days = batch_days(now.date(), batches)
    all_days = sessions_between(made_days[0] - timedelta(days=30), last)
    store_prices(store, SPY_CIK, all_days, rnd, swing=0.008)
    for cik in PEERS:
        store_prices(store, cik, all_days, rnd, swing=0.012)
    for n, made in enumerate(made_days):
        run_at = datetime.combine(made, clock(15, 0), tzinfo=UTC)
        for i in range(companies):
            number = n * companies + i
            cik, ticker = FIRST_CIK + number, f"T{number:04d}"
            rating = ("Buy", "Hold", "Sell")[i % 3]
            # The oldest batch's first Hold has no price from after it was made.
            stops = n == 0 and batches > 2 and i == 1
            days = [
                d for d in all_days if d >= made - timedelta(days=30) and not (stops and d >= made)
            ]
            store_prices(store, cik, days, rnd, swing=0.012)
            price = store.latest_close(cik, up_to=made)[1]
            score = {"Buy": 85, "Hold": 50, "Sell": 15}[rating] + rnd.uniform(-10, 10)
            with conn:
                conn.execute(
                    "INSERT INTO companies (cik, name, sector) VALUES (?, ?, ?)",
                    (cik, f"Made-up Company {number:04d}", rnd.choice(SECTORS)),
                )
                insert_prediction(
                    conn,
                    prediction_id=f"made-up-{number:04d}",
                    run_id=f"made-up-run-{number:04d}",
                    cik=cik,
                    ticker=ticker,
                    run_at=run_at.isoformat(),
                    latest_acceptance_at=(run_at - timedelta(days=5)).isoformat(),
                    rating=rating,
                    score=round(score, 1),
                    probability=round(0.3 + score / 250, 2),
                    bear=round(price * 0.85, 2),
                    base=round(price * 1.02, 2),
                    bull=round(price * 1.2, 2),
                    method_code_version=4 if n == 0 and batches > 1 else 5,
                )
                conn.executemany(
                    "INSERT INTO peer_groups (run_id, cik, peer_cik, weight) VALUES (?, ?, ?, ?)",
                    [(f"made-up-run-{number:04d}", cik, p, 1 / len(PEERS)) for p in PEERS],
                )
    print(f"Graded {grade_due(conn, store, load_rules(), now=now)} horizons.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder", type=Path, help="the folder to make; it must not exist")
    parser.add_argument("--batches", type=int, default=3)
    parser.add_argument("--companies", type=int, default=120, help="in each batch")
    parser.add_argument("--time", action="store_true", help="print how long the totals take")
    args = parser.parse_args(argv)
    if args.folder.exists():
        raise SystemExit(f"{args.folder} already exists. Name a folder that does not.")
    paths = config.Paths(args.folder).ensure()
    database = open_database(paths.db)
    try:
        # The app opens on first-time setup without this.
        config.Settings(database.conn).set_internal("setup_done", "1")
        if args.batches:
            fill(database, batches=args.batches, companies=args.companies, now=datetime.now(tz=UTC))
    finally:
        database.close()
    print(f"Made {args.folder}: {args.batches} batches of {args.companies}.")
    if args.time:
        started = time.perf_counter()
        log_totals(paths.db)
        print(f"The totals took {time.perf_counter() - started:.1f} seconds.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
