"""Grading predictions (design item 48, Technical Plan §10).

A prediction is graded at 3, 6 and 12 months. The start price is the first daily close after
both the run time and the latest filing's acceptance time; the end price is the last close on
or before the start date plus that many calendar months, and a horizon is due once the market
has a close on or after that date. Excess return is the company's total return minus the
equal-weighted total return of the peer list fixed at prediction time (dividends reinvested). A
company or peer that is bought out or delisted is held at its last price as cash.

Grades depend only on the stored prediction and stored prices, and carry the grading-rules
version, so a rule change grades everything again as new rows; old rows are never overwritten.

The log's totals are worked out batch by batch: the predictions made under one method version in
one half-year, counting each company's first one only. Batches are never added together. Each
batch gets one of five results from its 12-month grades, and the results together give one label
for the whole log. The marks are in grading.yaml (`verdict`). Nothing about a result or the label
is stored: both are worked out again each time.
"""

from __future__ import annotations

import calendar
import hashlib
import json
import math
import random
import sqlite3
import statistics
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any

from tearsheet.data.prices import SPY_CIK, PriceStore, last_completed_session
from tearsheet.http import EASTERN
from tearsheet.report_numbers import run_price_date

CLOSE = time(16, 0)
Z_10_90 = 1.2816


def load_rules() -> dict[str, Any]:
    from tearsheet.methodology import load

    return load().grading


# --- dates and prices -----------------------------------------------------------------------


def add_months(day: date, months: int) -> date:
    month = day.month - 1 + months
    year, month = day.year + month // 12, month % 12 + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def close_time(day: date) -> datetime:
    return datetime.combine(day, CLOSE, tzinfo=EASTERN)


def start_point(store: PriceStore, cik: int, *, after: datetime) -> tuple[date, float] | None:
    """The first stored close whose closing time is after `after`."""
    for day, close in store.closes(cik):
        if close_time(day) > after:
            return day, close
    return None


def end_point(store: PriceStore, cik: int, target: date) -> tuple[date, float] | None:
    return store.latest_close(cik, up_to=target)


def is_due(store: PriceStore, target: date) -> bool:
    """Due once the market (SPY) has a close on or after the target date."""
    latest = store.latest_close(SPY_CIK)
    return latest is not None and latest[0] >= target


# A company whose closes stop before the target is graded to its last price (bought out or
# delisted) only once the market has gone on without it this long. A shorter gap may be prices
# that weren't fetched yet, and a grade, once stored, is never changed.
GONE_AFTER = timedelta(days=30)


def prices_settled(store: PriceStore, cik: int, target: date) -> bool:
    """Whether this company's closes reach the target, or stopped long enough ago to count as
    gone."""
    own, market = store.latest_close(cik), store.latest_close(SPY_CIK)
    if own is None or own[0] >= target:
        return True
    return market is not None and market[0] - own[0] >= GONE_AFTER


# --- rules ------------------------------------------------------------------------------------


def hold_band(uncertainty: str, months: int, rules: dict[str, Any]) -> float:
    """The Hold band as a fraction, scaled by √(months ÷ 12) below 12 months."""
    points = float(rules["hold_band_points"][uncertainty])
    return points / 100 * math.sqrt(min(months, 12) / 12)


def is_hit(rating: str, excess: float, band: float) -> bool:
    if rating == "Buy":
        return excess > 0
    if rating == "Sell":
        return excess < 0
    return abs(excess) <= band


def horizon_range(
    *, start_price: float, bear: float, base: float, bull: float, months: int
) -> tuple[float, float, float]:
    """The range at a horizon: the base case in a straight line from the start price, and the
    lognormal spread scaled by √(months ÷ 12)."""
    share = months / 12
    base_m = start_price + (base - start_price) * share
    vol = math.log(bull / base) / Z_10_90 if base > 0 and bull > 0 else 0.0
    spread = Z_10_90 * vol * math.sqrt(share)
    return base_m * math.exp(-spread), base_m, base_m * math.exp(spread)


def interval_score(low: float, high: float, outcome: float, alpha: float) -> float:
    """The interval score for a central (1 − alpha) interval: width plus penalties for misses."""
    score = high - low
    if outcome < low:
        score += 2 / alpha * (low - outcome)
    if outcome > high:
        score += 2 / alpha * (outcome - high)
    return score


# --- one grade --------------------------------------------------------------------------------


def _return(store: PriceStore, cik: int, start: date, end: date) -> float | None:
    return store.total_return(cik, "", start, end)


def grade_one(
    store: PriceStore, p: sqlite3.Row | dict, peers: list[int], months: int, rules: dict[str, Any]
) -> dict[str, Any] | None:
    run_at = datetime.fromisoformat(p["run_at"])
    accepted = datetime.fromisoformat(p["latest_acceptance_at"])
    start = start_point(store, p["cik"], after=max(run_at, accepted))
    if start is None:
        return None
    start_date, start_price = start
    target = add_months(start_date, months)
    if not is_due(store, target):
        return None
    if not all(prices_settled(store, c, target) for c in (p["cik"], *peers)):
        return None
    end = end_point(store, p["cik"], target)
    company = _return(store, p["cik"], start_date, target)
    if end is None or company is None:
        return None
    peer_returns = {c: _return(store, c, start_date, target) for c in peers}
    used = [r for r in peer_returns.values() if r is not None]
    peer = statistics.fmean(used) if used else None
    spy = _return(store, SPY_CIK, start_date, target)
    excess = None if peer is None else company - peer
    band = hold_band(p["uncertainty"], months, rules)
    result: dict[str, Any] = {
        "start_date": start_date.isoformat(),
        "start_price": start_price,
        "end_target": target.isoformat(),
        "end_date": end[0].isoformat(),
        "end_price": end[1],
        "company_return": company,
        "peer_return": peer,
        "spy_return": spy,
        "excess": excess,
        "band": band,
        "hit": None if excess is None else is_hit(p["rating"], excess, band),
        "peers_used": len(used),
        "peers_missing": [c for c, r in peer_returns.items() if r is None],
        "range": None,
        "brier": None,
    }
    if p["bear"] is not None and p["base"] is not None and p["bull"] is not None:
        # The prediction's range is in the shares of the close it was priced at, a session or
        # more before the start: put on the start date's basis, for a split between the two.
        priced = run_price_date(store.conn, p["run_id"]) or last_completed_session(run_at)
        factor = store.split_factor(p["cik"], after=priced, up_to=start_date)
        bear, base, bull = horizon_range(
            start_price=start_price,
            bear=p["bear"] / factor,
            base=p["base"] / factor,
            bull=p["bull"] / factor,
            months=months,
        )
        # The end price on the start date's share basis.
        outcome = end[1] * store.split_factor(p["cik"], after=start_date, up_to=end[0])
        alpha = float(rules["range"]["alpha"])
        result["range"] = {
            "bear": bear,
            "base": base,
            "bull": bull,
            "outcome": outcome,
            "inside": bear <= outcome <= bull,
            "below": outcome < bear,
            "above": outcome > bull,
            "interval_score": interval_score(bear, bull, outcome, alpha),
        }
    if p["probability"] is not None and excess is not None:
        beat = 1.0 if excess > 0 else 0.0
        result["brier"] = {
            "probability": p["probability"],
            "outcome": beat,
            "score": (p["probability"] - beat) ** 2,
        }
    return result


def grade_due(
    conn: sqlite3.Connection, store: PriceStore, rules: dict[str, Any], *, now: datetime
) -> int:
    """Grade every due horizon not yet graded under these rules. Returns the rows added."""
    version = int(rules["version"])
    added = 0
    for p in conn.execute("SELECT * FROM predictions ORDER BY run_at").fetchall():
        peers = [
            r[0]
            for r in conn.execute(
                "SELECT peer_cik FROM peer_groups WHERE run_id = ? ORDER BY peer_cik",
                (p["run_id"],),
            )
        ]
        for months in rules["horizons_months"]:
            done = conn.execute(
                "SELECT 1 FROM grades WHERE prediction_id = ? AND horizon_months = ? AND grading_version = ?",
                (p["prediction_id"], months, version),
            ).fetchone()
            if done:
                continue
            result = grade_one(store, p, peers, int(months), rules)
            if result is None:
                continue
            with conn:
                conn.execute(
                    "INSERT INTO grades (prediction_id, horizon_months, graded_at, grading_version, start_price, results_json) VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        p["prediction_id"],
                        int(months),
                        now.isoformat(),
                        version,
                        result["start_price"],
                        json.dumps(result),
                    ),
                )
            added += 1
    return added


# --- statistics -------------------------------------------------------------------------------


# The results of a batch, and the label of a log, in the words the app shows.
PENDING, NOT_JUDGED, PASSES, FAILS, UNCLEAR = (
    "Pending",
    "Not judged",
    "Passes",
    "Fails",
    "Unclear",
)
JUDGED = frozenset({PASSES, FAILS, UNCLEAR})
TOO_EARLY, WORKS, WORKS_AFTER_FAILING, DOES_NOT_WORK, CANNOT_TELL = (
    "Too early to tell",
    "Works so far",
    "Works so far, after a failed batch",
    "Does not work",
    "Cannot tell yet",
)
# Only the 12-month result is judged.
JUDGED_MONTHS = 12
# The method version whose split fixes the batches before it don't have.
SPLIT_FIXES = 5


def made_on(run_at: str) -> date:
    """The day a prediction was made, in New York."""
    return datetime.fromisoformat(run_at).astimezone(EASTERN).date()


def is_left_out(run_at: str, *, graded: bool, market: date | None, rules: dict[str, Any]) -> bool:
    """Whether a prediction could not be graded: it has no 12-month grade under the current rules
    (`graded`), and the market's latest stored close is too far past its 12-month date for one
    still to come. Never stored, so a prediction graded later is no longer left out."""
    if graded or market is None:
        return False
    wait = timedelta(days=int(rules["verdict"]["left_out_after_days"]))
    return market > add_months(made_on(run_at), JUDGED_MONTHS) + wait


def market_day(store: PriceStore) -> date | None:
    """The market's latest stored close: the clock grading goes by (is_due)."""
    latest = store.latest_close(SPY_CIK)
    return latest[0] if latest else None


def _batches(predictions: list[dict]) -> list[dict[str, Any]]:
    """The log's batches, newest first. Within one, a company's first prediction counts."""
    found: dict[tuple[int, int, bool], dict[int, dict]] = defaultdict(dict)
    for p in sorted(
        predictions, key=lambda r: (datetime.fromisoformat(r["run_at"]), r["prediction_id"])
    ):
        day = made_on(p["run_at"])
        batch = found[(p["method_code_version"], day.year, day.month > 6)]
        batch.setdefault(p["cik"], p)
    batches = [
        {
            "method_code_version": code,
            "half_year": f"{'July to December' if second else 'January to June'} {year}",
            "start": min(made_on(p["run_at"]) for p in companies.values()),
            "predictions": list(companies.values()),
        }
        for (code, year, second), companies in found.items()
    ]
    return sorted(batches, key=lambda b: (b["start"], b["method_code_version"]), reverse=True)


def wilson(k: int, n: int, z: float = 1.96) -> dict[str, float | None]:
    if n == 0:
        return {"value": None, "low": None, "high": None}
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return {"value": p, "low": max(0.0, centre - half), "high": min(1.0, centre + half)}


def bootstrap_mean(
    values: list[float], *, seed: int, runs: int, confidence: float
) -> dict[str, float | None]:
    if not values:
        return {"value": None, "low": None, "high": None}
    rnd = random.Random(seed)
    means = [statistics.fmean(rnd.choices(values, k=len(values))) for _ in range(runs)]
    return _margin(statistics.fmean(values), means, confidence)


def bootstrap_difference(
    first: list[float], second: list[float], *, seed: int, runs: int, confidence: float
) -> dict[str, float | None]:
    """The average of `first` minus the average of `second`, each resampled on its own."""
    if not first or not second:
        return {"value": None, "low": None, "high": None}
    rnd = random.Random(seed)
    gaps = [
        statistics.fmean(rnd.choices(first, k=len(first)))
        - statistics.fmean(rnd.choices(second, k=len(second)))
        for _ in range(runs)
    ]
    return _margin(statistics.fmean(first) - statistics.fmean(second), gaps, confidence)


def _margin(value: float, draws: list[float], confidence: float) -> dict[str, float | None]:
    draws, runs, cut = sorted(draws), len(draws), (1 - confidence) / 2
    return {
        "value": value,
        "low": draws[int(cut * runs)],
        "high": draws[min(runs - 1, int((1 - cut) * runs))],
    }


def _seed(version: int, ids: list[str]) -> int:
    digest = hashlib.sha256(f"{version}|{'|'.join(sorted(ids))}".encode()).hexdigest()
    return int(digest[:16], 16)


def _naive_coverage(store: PriceStore, rows: list[tuple[dict, dict]], months: int) -> float | None:
    """A range centered on the start price, from the stock's own past-year volatility, with no
    value-gap shift."""
    inside = []
    for p, g in rows:
        start = date.fromisoformat(g["start_date"])
        returns = store.log_returns(p["cik"], up_to=start)[-252:]
        if len(returns) < 60:
            continue
        vol = statistics.pstdev(returns) * math.sqrt(252) * math.sqrt(months / 12)
        low, high = (
            g["start_price"] * math.exp(-Z_10_90 * vol),
            g["start_price"] * math.exp(Z_10_90 * vol),
        )
        outcome = g["range"]["outcome"] if g.get("range") else g["end_price"]
        inside.append(low <= outcome <= high)
    return sum(inside) / len(inside) if inside else None


def _in_fine_band(months: int, coverage: float | None, rules: dict[str, Any]) -> bool | None:
    """At 12 months, whether the share of prices inside the range is within its mark. The figure
    is judged, not its margin."""
    if months != JUDGED_MONTHS or coverage is None:
        return None
    marks = rules["verdict"]
    return float(marks["range_fine_low"]) <= coverage <= float(marks["range_fine_high"])


def _horizon_stats(
    store: PriceStore,
    rows: list[tuple[dict, dict]],
    months: int,
    rules: dict[str, Any],
    version: int,
) -> dict[str, Any]:
    ids = [p["prediction_id"] for p, _ in rows]
    seed = _seed(version, ids)
    runs, boot, conf = (
        int(rules["random_baseline_runs"]),
        int(rules["bootstrap_runs"]),
        float(rules["confidence"]),
    )
    scored = [(p, g) for p, g in rows if g.get("hit") is not None]
    hits = sum(1 for _, g in scored if g["hit"])
    by_rating: dict[str, Any] = {}
    for rating in ("Buy", "Hold", "Sell"):
        group = [(p, g) for p, g in scored if p["rating"] == rating]
        by_rating[rating] = {
            "count": len(group),
            "hit_rate": wilson(sum(1 for _, g in group if g["hit"]), len(group)),
            "mean_excess": bootstrap_mean(
                [g["excess"] for _, g in group], seed=seed + len(rating), runs=boot, confidence=conf
            ),
        }
    gaps = {r: [g["excess"] for p, g in scored if p["rating"] == r] for r in ("Buy", "Sell")}
    # The gap to the fund, for every grade that has one. Each margin has a seed of its own.
    fund = {
        rating: bootstrap_mean(
            [
                g["company_return"] - g["spy_return"]
                for p, g in rows
                if p["rating"] == rating and g.get("spy_return") is not None
            ],
            seed=seed + extra,
            runs=boot,
            confidence=conf,
        )
        for rating, extra in (("Buy", 13), ("Sell", 17))
    }
    # Random ratings in the same mix, simulated with a fixed seed.
    rnd = random.Random(seed)
    ratings = [p["rating"] for p, _ in scored]
    sims = []
    for _ in range(runs if scored else 0):
        shuffled = ratings[:]
        rnd.shuffle(shuffled)
        sims.append(
            sum(
                is_hit(r, g["excess"], g["band"])
                for r, (_, g) in zip(shuffled, scored, strict=True)
            )
            / len(scored)
        )
    briers = [g["brier"] for _, g in rows if g.get("brier")]
    base_rate = statistics.fmean(b["outcome"] for b in briers) if briers else None
    ranges = [g["range"] for _, g in rows if g.get("range")]
    coverage = wilson(sum(r["inside"] for r in ranges), len(ranges))
    return {
        "count": len(rows),
        "hit_rate": wilson(hits, len(scored)),
        "by_rating": by_rating,
        "mean_excess": bootstrap_mean(
            [g["excess"] for _, g in scored], seed=seed, runs=boot, confidence=conf
        ),
        "buys_minus_sells": bootstrap_difference(
            gaps["Buy"], gaps["Sell"], seed=seed + 11, runs=boot, confidence=conf
        ),
        "fund_gap": fund,
        "brier": None
        if not briers
        else {
            "value": statistics.fmean(b["score"] for b in briers),
            "base_rate": base_rate,
            "base_rate_brier": statistics.fmean((base_rate - b["outcome"]) ** 2 for b in briers),
            "interval": bootstrap_mean(
                [b["score"] for b in briers], seed=seed + 7, runs=boot, confidence=conf
            ),
        },
        "range": None
        if not ranges
        else {
            "coverage": coverage,
            "in_fine_band": _in_fine_band(months, coverage["value"], rules),
            "below_bear": sum(r["below"] for r in ranges) / len(ranges),
            "above_bull": sum(r["above"] for r in ranges) / len(ranges),
            "mean_interval_score": statistics.fmean(r["interval_score"] for r in ranges),
            "targets": {
                "coverage": rules["range"]["coverage_target"],
                "each_tail": rules["range"]["tail_target"],
            },
        },
        "baselines": {
            "random_mix_hit_rate": statistics.fmean(sims) if sims else None,
            "always_hold_hit_rate": (
                sum(1 for _, g in scored if abs(g["excess"]) <= g["band"]) / len(scored)
            )
            if scored
            else None,
            "naive_range_coverage": _naive_coverage(
                store, [(p, g) for p, g in rows if g.get("range")], months
            ),
        },
    }


def batch_result(twelve: dict[str, Any], *, waiting: int, rules: dict[str, Any]) -> str:
    """One batch's result from its 12-month totals (_horizon_stats). `waiting` is how many of its
    predictions have no 12-month grade and are not left out."""
    if waiting:
        return PENDING
    marks, by_rating = rules["verdict"], twelve["by_rating"]
    if by_rating["Buy"]["count"] < int(marks["min_buys"]) or by_rating["Sell"]["count"] < int(
        marks["min_sells"]
    ):
        return NOT_JUDGED
    gap, hits, baselines = twelve["buys_minus_sells"], twelve["hit_rate"], twelve["baselines"]
    if gap["high"] < 0:
        return FAILS
    beats_both = hits["low"] > max(
        baselines["random_mix_hit_rate"], baselines["always_hold_hit_rate"]
    )
    return PASSES if gap["low"] > 0 and beats_both else UNCLEAR


def _count(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def _batch_line(
    result: str,
    *,
    total: int,
    waiting: int,
    buys: int,
    sells: int,
    left_out: int,
    rules: dict[str, Any],
) -> str:
    if result == PENDING:
        return f"Waiting for {waiting} of {total} 12-month grades."
    line = {
        NOT_JUDGED: f"It has {_count(buys, 'Buy')} and {_count(sells, 'Sell')} with a 12-month gap"
        f" to peers. A batch needs at least {rules['verdict']['min_buys']} of each.",
        PASSES: "Passed both tests.",
        FAILS: "Sells did better than Buys beyond the margin of error.",
        UNCLEAR: "Judged. It passed one test or neither, and Sells did not beat Buys beyond the"
        " margin of error.",
    }[result]
    if left_out:
        line += (
            f" {left_out} could not be graded and {'was' if left_out == 1 else 'were'} left out."
        )
    return line


def _written(day: date) -> str:
    return f"{day.day} {calendar.month_name[day.month]} {day.year}"


def _whole_months(first: date, last: date) -> int:
    months = (last.year - first.year) * 12 + last.month - first.month
    return months if add_months(first, months) <= last else months - 1


def _marks_failure(
    start: date, result: str, batches: list[tuple[date, str]], rules: dict[str, Any]
) -> bool:
    """Whether this batch marks a failure: it fails, or it is the last of enough judged batches,
    over long enough, with no pass among them and none that started by then still pending."""
    if result == FAILS:
        return True
    by_then = [(s, r) for s, r in batches if s <= start]
    if result not in JUDGED or any(r in (PENDING, PASSES) for _, r in by_then):
        return False
    judged = [s for s, r in by_then if r in JUDGED]
    marks = rules["verdict"]
    return (
        len(judged) >= int(marks["fails_min_batches"])
        and add_months(min(judged), int(marks["fails_span_months"])) <= start
    )


def log_label(batches: list[tuple[date, str]], rules: dict[str, Any]) -> dict[str, Any]:
    """The whole log's label, the sentence that says why, and the failure date, from nothing but
    each batch's start date and result."""
    marks = rules["verdict"]
    failure = max((s for s, r in batches if _marks_failure(s, r, batches, rules)), default=None)

    def answer(label: str, why: str) -> dict[str, Any]:
        return {"label": label, "why": why, "failure_date": failure}

    if not batches:
        return answer(TOO_EARLY, "No prediction has been logged yet.")
    if all(r == PENDING for _, r in batches):
        return answer(TOO_EARLY, "No batch has finished its 12 months yet.")
    passes = [s for s, r in batches if r == PASSES and (failure is None or s > failure)]
    works = bool(passes) and (
        add_months(min(passes), int(marks["works_months_apart"])) <= max(passes)
    )
    if failure is not None:
        batch_failed = (failure, FAILS) in batches
        judged = [s for s, r in batches if r in JUDGED and s <= failure]
        if works:
            return answer(
                WORKS_AFTER_FAILING,
                (
                    f"After the batch that started on {_written(failure)} failed, two later"
                    if batch_failed
                    else f"After {len(judged)} judged batches with none that passed, two later"
                )
                + " batches that started at least six months apart passed both tests.",
            )
        return answer(
            DOES_NOT_WORK,
            f"In the batch that started on {_written(failure)}, Sells did better than Buys beyond"
            " the margin of error."
            if batch_failed
            else f"By the batch that started on {_written(failure)}, {len(judged)} batches had been"
            f" judged, the first of them started {_whole_months(min(judged), failure)} months"
            " earlier, and none had passed both tests.",
        )
    if works:
        return answer(
            WORKS, "Two batches that started at least six months apart passed both tests."
        )
    if not any(r in JUDGED for _, r in batches):
        return answer(
            CANNOT_TELL,
            "No finished batch on this Mac is big enough to judge. A batch needs at least"
            f" {marks['min_buys']} Buys and {marks['min_sells']} Sells with a 12-month gap to"
            " peers.",
        )
    return answer(
        CANNOT_TELL,
        "No failure so far, and no two batches that started at least six months apart have both"
        " passed.",
    )


def summary(
    conn: sqlite3.Connection, rules: dict[str, Any], *, store: PriceStore
) -> dict[str, Any]:
    """The log's totals under the current grading rules: its label, the sentence that says why,
    and each batch with its result and its figures, newest first."""
    version = int(rules["version"])
    graded: dict[str, dict[int, dict]] = defaultdict(dict)
    for r in conn.execute(
        "SELECT prediction_id, horizon_months, results_json FROM grades WHERE grading_version = ?",
        (version,),
    ):
        graded[r["prediction_id"]][r["horizon_months"]] = json.loads(r["results_json"])
    market = market_day(store)
    batches = []
    for b in _batches([dict(r) for r in conn.execute("SELECT * FROM predictions")]):
        predictions = b["predictions"]
        horizons = {
            str(m): _horizon_stats(
                store,
                [
                    (p, graded[p["prediction_id"]][m])
                    for p in predictions
                    if m in graded.get(p["prediction_id"], {})
                ],
                m,
                rules,
                version,
            )
            for m in map(int, rules["horizons_months"])
        }
        ungraded = [
            p for p in predictions if JUDGED_MONTHS not in graded.get(p["prediction_id"], {})
        ]
        left_out = sum(
            is_left_out(p["run_at"], graded=False, market=market, rules=rules) for p in ungraded
        )
        waiting = len(ungraded) - left_out
        twelve = horizons[str(JUDGED_MONTHS)]
        buys, sells = (twelve["by_rating"][r]["count"] for r in ("Buy", "Sell"))
        result = batch_result(twelve, waiting=waiting, rules=rules)
        batches.append(
            {
                "method_code_version": b["method_code_version"],
                "half_year": b["half_year"],
                "start_date": b["start"].isoformat(),
                "predictions": len(predictions),
                "buys": buys,
                "sells": sells,
                "left_out": left_out,
                "result": result,
                "line": _batch_line(
                    result,
                    total=len(predictions),
                    waiting=waiting,
                    buys=buys,
                    sells=sells,
                    left_out=left_out,
                    rules=rules,
                ),
                "note": f"Made before two split bugs were fixed in method version {SPLIT_FIXES}."
                if b["method_code_version"] < SPLIT_FIXES
                else None,
                "horizons": horizons,
            }
        )
    verdict = log_label(
        [(date.fromisoformat(b["start_date"]), b["result"]) for b in batches], rules
    )
    return {
        "label": verdict["label"],
        "why": verdict["why"],
        "note": "This log grades the companies you chose to look up, not the method as a whole.",
        "batches": batches,
    }


def _span(months: int, h: dict[str, Any], rules: dict[str, Any]) -> dict[str, Any]:
    def margin(figure: dict[str, float | None]) -> dict[str, float | None] | None:
        return None if figure["value"] is None else figure

    return {
        "months": months,
        "graded": h["count"],
        "hit_rate": margin(h["hit_rate"]),
        "random_ratings": h["baselines"]["random_mix_hit_rate"],
        "always_hold": h["baselines"]["always_hold_hit_rate"],
        "buys_vs_peers": margin(h["by_rating"]["Buy"]["mean_excess"]),
        "sells_vs_peers": margin(h["by_rating"]["Sell"]["mean_excess"]),
        "buys_minus_sells": margin(h["buys_minus_sells"]),
        "buys_vs_fund": margin(h["fund_gap"]["Buy"]),
        "sells_vs_fund": margin(h["fund_gap"]["Sell"]),
        "range_coverage": h["range"] and margin(h["range"]["coverage"]),
        "range_aim": float(rules["range"]["coverage_target"]),
        "range_in_band": h["range"] and h["range"]["in_fine_band"],
    }


def log_totals(db_path: Path) -> dict[str, Any]:
    """What the Log page shows (protocol.LogTotals), from the database at `db_path`, opened
    read-only and read as it stands at one moment."""
    rules = load_rules()
    conn = sqlite3.connect(f"{Path(db_path).resolve().as_uri()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("BEGIN")
        stats = summary(conn, rules, store=PriceStore(conn))
    finally:
        conn.close()
    return {
        "label": stats["label"],
        "why": stats["why"],
        "batches": [
            {k: v for k, v in b.items() if k != "horizons"}
            | {"spans": [_span(int(m), h, rules) for m, h in b["horizons"].items()]}
            for b in stats["batches"]
        ],
    }


# --- the grading job (item 48) ----------------------------------------------------------------


def _tickers(conn: sqlite3.Connection) -> dict[int, str]:
    """CIK → ticker for the companies and peers in the log: the predictions' own tickers, then
    the latest holdings snapshot, then the bundled list."""
    from tearsheet.data.membership import load_bundled

    known = {c.cik: c.tickers[0] for c in load_bundled().companies()}
    for r in conn.execute(
        "SELECT cik, ticker FROM sp500_holdings WHERE as_of = (SELECT MAX(as_of) FROM sp500_holdings)"
    ):
        known[r[0]] = r[1]
    for r in conn.execute(
        "SELECT cik, ticker FROM tickers WHERE share_class = '' ORDER BY date_from"
    ):
        known[r[0]] = r[1]  # what each run recorded, so a peer that left the index keeps its ticker
    for r in conn.execute("SELECT cik, ticker FROM predictions"):
        known[r[0]] = r[1]
    return known


async def grade_job(
    conn: sqlite3.Connection, data, rules: dict[str, Any], *, now: datetime, backup_dir
) -> dict[str, Any]:
    """Fetch later prices for every prediction's company and fixed peer list (through the shared
    Massive limiter), grade what is due, and back up the database."""
    from tearsheet.db import backup

    store = PriceStore(conn)
    if conn.execute("SELECT COUNT(*) FROM predictions").fetchone()[0] == 0:
        return {"graded": 0, "note": "No predictions are logged yet."}
    ciks = {r[0] for r in conn.execute("SELECT cik FROM predictions")}
    ciks |= {
        r[0]
        for r in conn.execute(
            "SELECT peer_cik FROM peer_groups WHERE run_id IN (SELECT run_id FROM predictions)"
        )
    }
    tickers = _tickers(conn)
    members = {cik: tickers[cik] for cik in sorted(ciks) if cik in tickers}
    # Up to the latest session whose close is out (not the UTC date; see pipeline.fetch).
    await data.fill_prices(store, members, end=last_completed_session(now))
    graded = grade_due(conn, store, rules, now=now)
    if graded:
        backup(conn, backup_dir)
    return {"graded": graded}
