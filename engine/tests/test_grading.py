"""Grading predictions (design item 48, Technical Plan §10)."""

from __future__ import annotations

import json
import math
from datetime import UTC, date, datetime

import pytest

from tearsheet.data.prices import SPY_CIK, PriceStore, sessions_between
from tearsheet.grading import (
    add_months,
    batch_result,
    grade_due,
    hold_band,
    horizon_range,
    is_hit,
    is_left_out,
    load_rules,
    log_label,
    start_point,
    summary,
)
from tests.test_db import insert_prediction

RULES = load_rules()
COMPANY, PEERS = 320193, [1001, 1002, 1003]
RUN_AT = datetime(2025, 1, 6, 15, 0, tzinfo=UTC)  # 10am in New York, Monday 6 Jan 2025
ACCEPTED = datetime(2025, 1, 6, 21, 30, tzinfo=UTC)  # a filing accepted that evening


def fill(
    store: PriceStore,
    cik: int,
    daily: float,
    *,
    until: date = date(2026, 3, 31),
    start: float = 100.0,
) -> None:
    days = sessions_between(date(2024, 12, 2), until)
    rows, price = [], start
    for day in days:
        price *= 1 + daily
        rows.append(
            {
                "t": int(datetime(day.year, day.month, day.day, 5, tzinfo=UTC).timestamp() * 1000),
                "c": price,
            }
        )
    store.store_bars(cik, "", {"results": rows}, raw_hash="t")


def setup(
    database,
    *,
    rating="Buy",
    company_daily=0.0010,
    valued=True,
    delist_company=False,
    prediction_id="p1",
    run_at=RUN_AT,
):
    store = PriceStore(database.conn)
    fill(
        store,
        COMPANY,
        company_daily,
        until=date(2025, 5, 30) if delist_company else date(2026, 3, 31),
    )
    for i, cik in enumerate(PEERS):
        fill(store, cik, 0.0004 + 0.0001 * i)
    fill(store, SPY_CIK, 0.0003)
    with database.conn:
        insert_prediction(
            database.conn,
            prediction_id=prediction_id,
            run_id=f"run-{prediction_id}",
            rating=rating,
            run_at=run_at.isoformat(),
            latest_acceptance_at=ACCEPTED.isoformat(),
            uncertainty="medium",
            probability=0.62 if valued else None,
            bear=80.0 if valued else None,
            base=112.0 if valued else None,
            bull=150.0 if valued else None,
        )
        database.conn.executemany(
            "INSERT OR IGNORE INTO peer_groups (run_id, cik, peer_cik, weight) VALUES (?, ?, ?, ?)",
            [(f"run-{prediction_id}", COMPANY, p, 1 / 3) for p in PEERS],
        )
    return store


def grades(database):
    rows = database.conn.execute(
        "SELECT prediction_id, horizon_months, grading_version, start_price, results_json FROM grades ORDER BY horizon_months"
    ).fetchall()
    return [(r[0], r[1], r[2], r[3], json.loads(r[4])) for r in rows]


def test_the_start_price_is_the_first_close_after_the_run_and_the_filing(database):
    store = setup(database)
    # The run was at 10am and the filing accepted after the close, so the 6 Jan close is too early.
    day, _ = start_point(store, COMPANY, after=max(RUN_AT, ACCEPTED))
    assert day == date(2025, 1, 7)


def test_end_prices_and_due_dates_at_each_horizon(database):
    store = setup(database)
    graded = grade_due(database.conn, store, RULES, now=datetime(2026, 4, 1, tzinfo=UTC))
    assert graded == 3
    rows = grades(database)
    assert [r[1] for r in rows] == [3, 6, 12]
    three = rows[0][4]
    assert three["start_date"] == "2025-01-07"
    assert three["end_target"] == "2025-04-07"
    assert three["end_date"] <= "2025-04-07"
    assert rows[0][2] == RULES["version"]


def test_nothing_is_graded_before_it_is_due(database):
    store = setup(database)
    with database.conn:
        database.conn.execute("DELETE FROM prices_daily WHERE date > '2025-06-30'")
    assert (
        grade_due(database.conn, store, RULES, now=datetime(2025, 7, 1, tzinfo=UTC)) == 1
    )  # only 3 months


def test_add_months_keeps_to_the_end_of_short_months():
    assert add_months(date(2025, 1, 31), 1) == date(2025, 2, 28)
    assert add_months(date(2025, 11, 7), 3) == date(2026, 2, 7)


@pytest.mark.parametrize(
    ("months", "expected"), [(12, 0.075), (6, 0.075 * math.sqrt(0.5)), (3, 0.075 * 0.5)]
)
def test_the_hold_band_is_scaled_at_3_and_6_months(months, expected):
    assert hold_band("medium", months, RULES) == pytest.approx(expected)


def test_hits():
    assert is_hit("Buy", 0.01, 0.05) and not is_hit("Buy", -0.01, 0.05)
    assert is_hit("Sell", -0.01, 0.05) and not is_hit("Sell", 0.01, 0.05)
    assert is_hit("Hold", 0.04, 0.05) and not is_hit("Hold", -0.06, 0.05)


def test_the_range_spread_is_scaled_by_the_square_root_of_time():
    bear, base, bull = horizon_range(start_price=100.0, bear=80.0, base=112.0, bull=150.0, months=3)
    assert base == pytest.approx(103.0)  # a straight line a quarter of the way to 112
    vol = math.log(150.0 / 112.0) / 1.2816
    assert bull == pytest.approx(103.0 * math.exp(1.2816 * vol * 0.5))
    assert bear == pytest.approx(103.0 * math.exp(-1.2816 * vol * 0.5))
    assert horizon_range(start_price=100.0, bear=80.0, base=112.0, bull=150.0, months=12)[
        1
    ] == pytest.approx(112.0)


def test_a_bought_out_company_is_held_at_its_last_price(database):
    store = setup(database, delist_company=True)
    grade_due(database.conn, store, RULES, now=datetime(2026, 4, 1, tzinfo=UTC))
    twelve = [r for r in grades(database) if r[1] == 12][0][4]
    assert twelve["end_date"] <= "2025-05-30"
    closes = dict(store.closes(COMPANY))
    assert twelve["company_return"] == pytest.approx(
        closes[date(2025, 5, 30)] / closes[date(2025, 1, 7)] - 1
    )


def test_a_no_valuation_hold_is_graded_for_its_rating_only(database):
    store = setup(database, rating="Hold", valued=False)
    grade_due(database.conn, store, RULES, now=datetime(2026, 4, 1, tzinfo=UTC))
    twelve = [r for r in grades(database) if r[1] == 12][0][4]
    assert "hit" in twelve and twelve["range"] is None and twelve["brier"] is None


def test_regrading_after_a_rule_change_adds_rows_and_overwrites_none(database):
    store = setup(database)
    grade_due(database.conn, store, RULES, now=datetime(2026, 4, 1, tzinfo=UTC))
    first = grades(database)
    changed = {
        **RULES,
        "version": RULES["version"] + 1,
        "hold_band_points": {**RULES["hold_band_points"], "medium": 2.0},
    }
    assert grade_due(database.conn, store, changed, now=datetime(2026, 4, 1, tzinfo=UTC)) == 3
    after = grades(database)
    assert len(after) == 6
    assert [r for r in after if r[2] == RULES["version"]] == first
    assert grade_due(database.conn, store, changed, now=datetime(2026, 4, 1, tzinfo=UTC)) == 0


def test_the_seeded_baseline_gives_the_same_numbers_on_a_regrade(database):
    store = setup(database)
    for n, (rating, daily) in enumerate(
        [("Sell", -0.0005), ("Hold", 0.0004), ("Buy", 0.002)], start=2
    ):
        setup_more(database, store, f"p{n}", rating, 1000 + 10 * n, daily)
    grade_due(database.conn, store, RULES, now=datetime(2026, 4, 1, tzinfo=UTC))
    first = summary(database.conn, RULES, store=store)
    second = summary(database.conn, RULES, store=store)
    assert first == second
    twelve = first["batches"][0]["horizons"]["12"]
    assert twelve["count"] == 4
    assert (
        "random_mix_hit_rate" in twelve["baselines"]
        and "always_hold_hit_rate" in twelve["baselines"]
    )
    assert (
        0
        <= twelve["hit_rate"]["low"]
        <= twelve["hit_rate"]["value"]
        <= twelve["hit_rate"]["high"]
        <= 1
    )
    assert first["label"] == "Cannot tell yet"  # one finished batch, too small to judge


def setup_more(database, store, prediction_id, rating, cik, daily):
    fill(store, cik, daily)
    with database.conn:
        insert_prediction(
            database.conn,
            prediction_id=prediction_id,
            run_id=f"run-{prediction_id}",
            cik=cik,
            ticker=f"T{cik}",
            rating=rating,
            run_at=RUN_AT.isoformat(),
            latest_acceptance_at=ACCEPTED.isoformat(),
            uncertainty="medium",
            probability=0.5,
            bear=80.0,
            base=105.0,
            bull=140.0,
        )
        database.conn.executemany(
            "INSERT INTO peer_groups (run_id, cik, peer_cik, weight) VALUES (?, ?, ?, ?)",
            [(f"run-{prediction_id}", cik, p, 1 / 3) for p in PEERS],
        )


def test_the_grading_job_tops_up_prices_grades_and_backs_up(database, tmp_path):
    import asyncio

    from tearsheet.grading import grade_job

    setup(database)

    class Data:
        def __init__(self):
            self.asked = None

        async def fill_prices(self, store, members, *, end):
            self.asked = (dict(members), end)

    with database.conn:  # runs record every member's ticker (item 17)
        database.conn.executemany(
            "INSERT INTO tickers (ticker, cik, share_class, conversion_ratio, date_from) VALUES (?, ?, '', 1, '2025-01-01')",
            [(f"P{cik}", cik) for cik in PEERS],
        )
    data = Data()
    result = asyncio.run(
        grade_job(
            database.conn,
            data,
            RULES,
            now=datetime(2026, 4, 1, tzinfo=UTC),
            backup_dir=tmp_path / "b",
        )
    )
    assert result["graded"] == 3
    members, end = data.asked
    assert set(members) == {COMPANY, *PEERS}
    # Midnight UTC on 1 April is 8pm on 31 March in New York: the newest closed session.
    assert end == date(2026, 3, 31)
    assert list((tmp_path / "b").glob("tearsheet-*.sqlite"))
    again = asyncio.run(
        grade_job(
            database.conn,
            data,
            RULES,
            now=datetime(2026, 4, 1, tzinfo=UTC),
            backup_dir=tmp_path / "b",
        )
    )
    assert again["graded"] == 0


def test_a_company_whose_prices_just_stopped_waits_instead_of_being_held_as_cash(database):
    # Closes that stop a few days before the 3-month target may just not be fetched yet;
    # a grade is permanent, so it waits until the market has gone on 30 days without them.
    store = setup(database)
    target = add_months(date(2025, 1, 7), 3)
    database.conn.execute(
        "DELETE FROM prices_daily WHERE cik = ? AND date > ?", (PEERS[0], "2025-04-01")
    )
    database.conn.execute(
        "DELETE FROM prices_daily WHERE cik = ? AND date > ?", (SPY_CIK, "2025-04-20")
    )
    database.conn.commit()
    assert target.isoformat() == "2025-04-07"
    grade_due(database.conn, store, RULES, now=datetime(2025, 4, 21, tzinfo=UTC))
    assert [r[1] for r in grades(database)] == []
    fill(store, SPY_CIK, 0.0003, until=date(2025, 5, 15))
    grade_due(database.conn, store, RULES, now=datetime(2025, 5, 16, tzinfo=UTC))
    assert [r[1] for r in grades(database)] == [3]


# --- batches, results and the log's label (docs/how-we-will-judge-it.md) -----------------------


def log_prediction(database, prediction_id, cik, run_at, *, rating="Hold", version=5):
    with database.conn:
        insert_prediction(
            database.conn,
            prediction_id=prediction_id,
            run_id=f"run-{prediction_id}",
            cik=cik,
            ticker=f"T{cik}",
            rating=rating,
            run_at=run_at if isinstance(run_at, str) else run_at.isoformat(),
            method_code_version=version,
        )


def log_grade(database, prediction_id, gap, *, rating, months=12, fund=0.0, inside=None):
    """One grade row as grade_one stores it, with a made-up gap to peers."""
    band = hold_band("medium", months, RULES)
    result = {
        "start_date": "2025-01-07",
        "start_price": 100.0,
        "end_price": 110.0,
        "company_return": 0.10,
        "spy_return": None if fund is None else 0.10 - fund,
        "excess": gap,
        "band": band,
        "hit": None if gap is None else is_hit(rating, gap, band),
        "range": None
        if inside is None
        else {
            "outcome": 110.0,
            "inside": inside,
            "below": not inside,
            "above": False,
            "interval_score": 1.0,
        },
        "brier": None,
    }
    with database.conn:
        database.conn.execute(
            "INSERT INTO grades VALUES (?, ?, '2026-04-01T00:00:00+00:00', ?, 100.0, ?)",
            (prediction_id, months, RULES["version"], json.dumps(result)),
        )


def jitter(gap, i):
    return gap + (0.004 if i % 2 else -0.004)


def log_batch(database, *, buys=(30, 0.10), sells=(30, -0.10), holds=(30, 0.0), first=2000):
    """A batch made on 6 January 2025, every prediction graded at 12 months."""
    n = 0
    for rating, (count, gap) in (("Buy", buys), ("Sell", sells), ("Hold", holds)):
        for i in range(count):
            pid = f"b{first + n}"
            log_prediction(database, pid, first + n, RUN_AT, rating=rating)
            log_grade(database, pid, jitter(gap, i), rating=rating, fund=jitter(gap / 2, i))
            n += 1


def totals(database, rules=RULES):
    return summary(database.conn, rules, store=PriceStore(database.conn))


def one_batch(database):
    [batch] = totals(database)["batches"]
    return batch


def test_a_company_counts_once_in_a_half_year_and_method_version(database):
    log_prediction(database, "a", 1, "2026-11-10T15:00:00+00:00", version=3)
    log_prediction(database, "b", 1, "2026-12-12T15:00:00+00:00", version=3)
    log_prediction(database, "c", 2, "2026-11-12T15:00:00+00:00", version=3)
    log_grade(database, "a", 0.01, rating="Hold", months=3)
    log_grade(database, "b", 0.90, rating="Hold", months=3)
    batch = one_batch(database)
    assert (batch["method_code_version"], batch["half_year"]) == (3, "July to December 2026")
    assert batch["predictions"] == 2
    # Only the first of the company's two predictions is in the totals.
    assert batch["horizons"]["3"]["count"] == 1
    assert batch["horizons"]["3"]["hit_rate"]["value"] == 1.0
    assert "methodology_hash" not in batch


def test_a_second_method_version_is_a_second_batch_with_its_own_totals(database):
    log_prediction(database, "a", 1, "2026-11-10T15:00:00+00:00", version=3)
    log_prediction(database, "b", 1, "2026-12-12T15:00:00+00:00", version=4)
    log_grade(database, "a", 0.01, rating="Hold", months=3)
    log_grade(database, "b", 0.90, rating="Hold", months=3)
    newest, oldest = totals(database)["batches"]
    assert (newest["method_code_version"], oldest["method_code_version"]) == (4, 3)
    assert newest["horizons"]["3"]["hit_rate"]["value"] == 0.0
    assert oldest["horizons"]["3"]["hit_rate"]["value"] == 1.0


def test_the_half_year_turns_at_midnight_in_new_york(database):
    log_prediction(database, "june", 1, "2026-07-01T03:59:00+00:00")  # 11:59 pm on 30 June
    log_prediction(database, "july", 2, "2026-07-01T04:01:00+00:00")  # 12:01 am on 1 July
    assert [(b["half_year"], b["start_date"]) for b in totals(database)["batches"]] == [
        ("July to December 2026", "2026-07-01"),
        ("January to June 2026", "2026-06-30"),
    ]


def test_a_batch_starts_on_the_day_of_its_earliest_prediction(database):
    log_prediction(database, "later", 1, "2026-11-16T15:00:00+00:00")
    log_prediction(database, "first", 2, "2026-11-07T15:00:00+00:00")
    assert one_batch(database)["start_date"] == "2026-11-07"


def test_a_batch_with_no_grades_is_listed_as_pending(database):
    log_prediction(database, "a", 1, "2026-11-10T15:00:00+00:00")
    log_prediction(database, "b", 2, "2026-11-10T15:00:00+00:00")
    batch = one_batch(database)
    assert batch["result"] == "Pending"
    assert batch["line"] == "Waiting for 2 of 2 12-month grades."
    assert {m: h["count"] for m, h in batch["horizons"].items()} == {"3": 0, "6": 0, "12": 0}


def test_a_batch_from_before_the_split_fixes_says_so(database):
    log_prediction(database, "a", 1, "2026-11-10T15:00:00+00:00", version=4)
    log_prediction(database, "b", 1, "2026-12-12T15:00:00+00:00", version=5)
    new, old = totals(database)["batches"]
    assert old["note"] == "Made before two split bugs were fixed in method version 5."
    assert new["note"] is None


def test_a_batch_waits_for_every_12_month_grade(database):
    log_batch(database)
    log_prediction(database, "late", 9000, RUN_AT)
    log_grade(database, "late", 0.01, rating="Hold", months=6)
    batch = one_batch(database)
    assert batch["result"] == "Pending"
    assert batch["line"] == "Waiting for 1 of 91 12-month grades."


def test_a_batch_with_29_sells_is_not_judged(database):
    log_batch(database, sells=(29, -0.10))
    batch = one_batch(database)
    assert (batch["buys"], batch["sells"]) == (30, 29)
    assert batch["result"] == "Not judged"
    assert batch["line"] == (
        "It has 30 Buys and 29 Sells with a 12-month gap to peers. A batch needs at least 30 of each."
    )


def test_one_buy_and_one_sell_are_written_in_the_singular(database):
    log_batch(database, buys=(1, 0.10), sells=(1, -0.10), holds=(0, 0.0))
    assert one_batch(database)["line"].startswith("It has 1 Buy and 1 Sell with a 12-month gap")


def test_a_graded_sell_with_no_gap_to_peers_does_not_count_towards_the_30(database):
    log_batch(database, sells=(29, -0.10))
    log_prediction(database, "nopeers", 9000, RUN_AT, rating="Sell")
    log_grade(database, "nopeers", None, rating="Sell")
    batch = one_batch(database)
    assert batch["horizons"]["12"]["count"] == 90
    assert batch["sells"] == 29
    assert batch["result"] == "Not judged"


def test_a_batch_passes_when_both_tests_are_beyond_the_margin(database):
    log_batch(database)
    batch = one_batch(database)
    assert (batch["result"], batch["line"]) == ("Passes", "Passed both tests.")
    gap = batch["horizons"]["12"]["buys_minus_sells"]
    assert gap["value"] == pytest.approx(0.20)
    assert 0 < gap["low"] <= gap["value"] <= gap["high"]


def test_a_batch_fails_when_sells_beat_buys_beyond_the_margin(database):
    log_batch(database, buys=(30, -0.10), sells=(30, 0.10))
    batch = one_batch(database)
    assert batch["result"] == "Fails"
    assert batch["line"] == "Sells did better than Buys beyond the margin of error."
    assert batch["horizons"]["12"]["buys_minus_sells"]["high"] < 0


def test_a_batch_that_neither_passes_nor_fails_is_unclear(database):
    log_batch(database, buys=(30, 0.0), sells=(30, 0.0))
    batch = one_batch(database)
    assert batch["result"] == "Unclear"
    assert batch["line"] == (
        "Judged. It passed one test or neither, and Sells did not beat Buys beyond the margin of error."
    )


def test_beating_random_ratings_and_not_always_hold_does_not_pass_the_second_test(database):
    log_batch(database, buys=(30, 0.02), sells=(30, -0.02), holds=(50, 0.0))
    for i in range(10):  # ten Holds that miss, so the hit rate is not 100%
        log_prediction(database, f"miss{i}", 9000 + i, RUN_AT)
        log_grade(database, f"miss{i}", 0.30, rating="Hold")
    batch = one_batch(database)
    twelve = batch["horizons"]["12"]
    assert twelve["buys_minus_sells"]["low"] > 0  # the main test is passed
    assert twelve["hit_rate"]["low"] > twelve["baselines"]["random_mix_hit_rate"]
    assert twelve["hit_rate"]["low"] <= twelve["baselines"]["always_hold_hit_rate"]
    assert batch["result"] == "Unclear"


def test_the_gap_to_the_fund_is_worked_out_for_buys_and_for_sells(database):
    log_batch(database)
    funds = one_batch(database)["horizons"]["12"]["fund_gap"]
    assert funds["Buy"]["value"] == pytest.approx(0.05)
    assert funds["Sell"]["value"] == pytest.approx(-0.05)
    for gap in funds.values():
        assert gap["low"] <= gap["value"] <= gap["high"]


@pytest.mark.parametrize(
    ("inside", "of", "fine"),
    [(7, 10, True), (9, 10, True), (69, 100, False), (91, 100, False)],
)
def test_the_12_month_range_figure_says_whether_it_is_in_the_fine_band(database, inside, of, fine):
    for i in range(of):
        log_prediction(database, f"r{i}", 3000 + i, RUN_AT)
        for months in (3, 6, 12):
            log_grade(database, f"r{i}", 0.0, rating="Hold", months=months, inside=i < inside)
    spans = one_batch(database)["horizons"]
    assert spans["12"]["range"]["in_fine_band"] is fine
    assert spans["3"]["range"]["in_fine_band"] is None
    assert spans["6"]["range"]["in_fine_band"] is None


def test_with_no_range_grade_there_is_no_band_answer(database):
    log_batch(database)
    assert one_batch(database)["horizons"]["12"]["range"] is None


# Left out: no price after the prediction, and the market more than 60 days past its 12 months.

MADE = datetime(2025, 1, 8, 15, 0, tzinfo=UTC)
GONE = 7000


def with_no_price_after(database, *, market_until, made=MADE):
    store = PriceStore(database.conn)
    fill(store, SPY_CIK, 0.0003, until=market_until)
    fill(store, GONE, 0.0, until=date(2025, 1, 7))
    with database.conn:
        insert_prediction(
            database.conn,
            prediction_id="gone",
            run_id="run-gone",
            cik=GONE,
            ticker="GONE",
            rating="Sell",
            run_at=made.isoformat(),
            latest_acceptance_at="2025-01-02T21:30:00+00:00",
            method_code_version=5,
        )
    return store


def test_a_prediction_with_no_later_price_waits_60_days_and_is_then_left_out(database):
    store = with_no_price_after(database, market_until=date(2026, 3, 9))
    now = datetime(2026, 4, 1, tzinfo=UTC)
    assert grade_due(database.conn, store, RULES, now=now) == 0
    # 9 March 2026 is 60 days after 8 January 2026.
    batch = one_batch(database)
    assert (batch["result"], batch["left_out"]) == ("Pending", 0)
    fill(store, SPY_CIK, 0.0003, until=date(2026, 3, 10))
    assert grade_due(database.conn, store, RULES, now=now) == 0
    batch = one_batch(database)
    assert (batch["result"], batch["left_out"]) == ("Not judged", 1)
    assert batch["line"].endswith(" 1 could not be graded and was left out.")
    assert batch["horizons"]["12"]["count"] == 0
    assert database.conn.execute("SELECT COUNT(*) FROM grades").fetchone()[0] == 0


def test_nothing_is_left_out_when_the_markets_own_prices_stop_short(database):
    with_no_price_after(database, market_until=date(2025, 12, 1))
    assert one_batch(database)["left_out"] == 0
    assert not is_left_out(MADE.isoformat(), graded=False, market=None, rules=RULES)


def test_a_finished_batch_is_judged_without_the_ones_left_out(database):
    with_no_price_after(database, market_until=date(2026, 3, 31))
    with_no_price = "2025-01-08T16:00:00+00:00"
    log_prediction(database, "gone2", GONE + 1, with_no_price)
    log_batch(database)
    batch = one_batch(database)
    assert (batch["result"], batch["left_out"], batch["predictions"]) == ("Passes", 2, 92)
    assert batch["line"] == "Passed both tests. 2 could not be graded and were left out."
    assert batch["horizons"]["12"]["count"] == 90


def test_a_left_out_sell_does_not_count_towards_the_30(database):
    with_no_price_after(database, market_until=date(2026, 3, 31))
    log_batch(database, sells=(29, -0.10))
    batch = one_batch(database)
    assert (batch["result"], batch["sells"], batch["left_out"]) == ("Not judged", 29, 1)


def test_a_company_whose_prices_stop_later_is_graded_and_not_left_out(database):
    store = setup(database, delist_company=True)
    grade_due(database.conn, store, RULES, now=datetime(2026, 4, 1, tzinfo=UTC))
    batch = one_batch(database)
    assert batch["left_out"] == 0
    assert batch["horizons"]["12"]["count"] == 1


def test_a_left_out_prediction_is_graded_when_a_price_arrives(database):
    store = with_no_price_after(database, market_until=date(2026, 3, 31))
    assert one_batch(database)["left_out"] == 1
    fill(store, GONE, 0.0, until=date(2026, 3, 31))
    grade_due(database.conn, store, RULES, now=datetime(2026, 4, 1, tzinfo=UTC))
    batch = one_batch(database)
    assert batch["left_out"] == 0
    assert batch["horizons"]["12"]["count"] == 1


def test_the_60_days_are_counted_from_the_new_york_day(database):
    # 10 pm in New York on 31 January, already 1 February in UTC. 60 days after 31 January 2026
    # is 1 April 2026.
    made = "2025-02-01T03:00:00+00:00"
    assert not is_left_out(made, graded=False, market=date(2026, 4, 1), rules=RULES)
    assert is_left_out(made, graded=False, market=date(2026, 4, 2), rules=RULES)
    assert not is_left_out(made, graded=True, market=date(2026, 4, 2), rules=RULES)


# The label, from made-up batch results with no prices.


def label(*batches):
    return log_label([(date.fromisoformat(day), result) for day, result in batches], RULES)


def said(*batches):
    answer = label(*batches)
    return answer["label"], answer["why"]


EARLY, WORKS, BACK, NOT, CANNOT = (
    "Too early to tell",
    "Works so far",
    "Works so far, after a failed batch",
    "Does not work",
    "Cannot tell yet",
)


def test_an_empty_log_is_too_early_to_tell():
    assert said() == (EARLY, "No prediction has been logged yet.")


def test_no_finished_batch_is_too_early_to_tell():
    assert said(("2026-11-07", "Pending")) == (EARLY, "No batch has finished its 12 months yet.")


def test_two_passes_six_months_apart_work_so_far():
    assert said(("2026-11-16", "Passes"), ("2027-05-16", "Passes")) == (
        WORKS,
        "Two batches that started at least six months apart passed both tests.",
    )


def test_two_passes_five_months_apart_cannot_tell_yet():
    assert said(("2026-11-16", "Passes"), ("2027-05-15", "Passes")) == (
        CANNOT,
        "No failure so far, and no two batches that started at least six months apart have both passed.",
    )


def test_a_log_whose_only_finished_batch_is_not_judged_cannot_tell_yet():
    assert said(("2026-11-16", "Not judged"), ("2027-05-15", "Pending")) == (
        CANNOT,
        "No finished batch on this Mac is big enough to judge. A batch needs at least 30 Buys and 30 Sells with a 12-month gap to peers.",
    )


def test_a_failed_batch_after_two_passes_does_not_work():
    answer = label(("2026-01-05", "Passes"), ("2026-07-08", "Passes"), ("2026-12-08", "Fails"))
    assert (answer["label"], answer["why"]) == (
        NOT,
        "In the batch that started on 8 December 2026, Sells did better than Buys beyond the margin of error.",
    )
    assert answer["failure_date"] == date(2026, 12, 8)


def test_three_judged_batches_over_a_year_with_no_pass_do_not_work():
    assert said(
        ("2026-01-05", "Unclear"), ("2026-07-08", "Unclear"), ("2027-01-05", "Unclear")
    ) == (
        NOT,
        "By the batch that started on 5 January 2027, 3 batches had been judged, the first of them started 12 months earlier, and none had passed both tests.",
    )
    # Eleven months are not enough.
    short = label(("2026-01-05", "Unclear"), ("2026-07-08", "Unclear"), ("2026-12-05", "Unclear"))
    assert (short["label"], short["failure_date"]) == (CANNOT, None)


def test_one_early_pass_stops_the_three_batch_failure():
    answer = label(
        ("2025-07-05", "Passes"),
        ("2026-01-05", "Unclear"),
        ("2026-07-08", "Unclear"),
        ("2027-01-05", "Unclear"),
    )
    assert (answer["label"], answer["failure_date"]) == (CANNOT, None)


def test_two_later_passes_six_months_apart_earn_the_label_back():
    failed = ("2026-12-08", "Fails")
    assert said(failed, ("2027-01-10", "Passes"), ("2027-07-10", "Passes")) == (
        BACK,
        "After the batch that started on 8 December 2026 failed, two later batches that started at least six months apart passed both tests.",
    )
    assert said(failed, ("2027-02-10", "Passes"), ("2027-07-10", "Passes"))[0] == NOT
    assert said(failed, ("2027-07-10", "Passes"))[0] == NOT
    # A pass from before the failure date does not count as one of the two.
    assert said(("2026-01-05", "Passes"), failed, ("2027-07-10", "Passes"))[0] == NOT


def test_a_second_failure_has_to_be_earned_back_again():
    log = [
        ("2026-12-08", "Fails"),
        ("2027-01-10", "Passes"),
        ("2027-07-10", "Passes"),
        ("2028-01-10", "Fails"),
    ]
    again = label(*log)
    assert (again["label"], again["failure_date"]) == (NOT, date(2028, 1, 10))
    log += [("2028-07-10", "Passes"), ("2029-01-10", "Passes")]
    assert label(*log)["label"] == BACK
    # Six months apart, but plain "Works so far" is never shown on a log with a failure date.
    assert all(label(*log[:n])["label"] != WORKS for n in range(1, len(log) + 1))


def test_three_batches_with_no_pass_are_earned_back_the_same_way():
    none = [("2026-01-05", "Unclear"), ("2026-07-08", "Unclear"), ("2027-01-05", "Unclear")]
    assert said(*none, ("2027-07-05", "Passes"))[0] == NOT
    assert said(*none, ("2027-07-05", "Passes"), ("2028-01-05", "Passes")) == (
        BACK,
        "After 3 judged batches with none that passed, two later batches that started at least six months apart passed both tests.",
    )


def test_three_batches_mark_no_failure_while_an_older_one_is_pending():
    three = [("2026-01-05", "Unclear"), ("2026-07-08", "Unclear"), ("2027-01-05", "Unclear")]
    old = "2025-07-05"
    assert label((old, "Pending"), *three)["failure_date"] is None
    assert label((old, "Passes"), *three)["failure_date"] is None
    assert label((old, "Unclear"), *three)["failure_date"] == date(2027, 1, 5)
    assert label((old, "Not judged"), *three)["failure_date"] == date(2027, 1, 5)


def test_the_label_does_not_depend_on_which_batch_was_judged_first():
    two = [("2026-01-05", "Unclear"), ("2026-07-08", "Unclear")]
    waiting = [*two, ("2027-01-05", "Pending"), ("2027-07-05", "Passes")]
    assert said(*waiting)[0] == CANNOT
    done = [*two, ("2027-01-05", "Unclear"), ("2027-07-05", "Passes")]
    assert label(*done)["label"] == NOT
    assert label(*reversed(done)) == label(*done)
    # The fourth batch's pass is the first of the two that earn the label back.
    assert label(*done, ("2028-01-05", "Passes"))["label"] == BACK


def test_a_failed_batch_gives_its_own_sentence_when_another_started_the_same_day():
    answer = label(
        ("2026-01-05", "Unclear"),
        ("2026-07-08", "Unclear"),
        ("2027-01-05", "Unclear"),
        ("2027-01-05", "Fails"),
    )
    assert answer["why"].startswith("In the batch that started on 5 January 2027, Sells did better")


def test_the_answer_carries_the_label_its_sentence_and_the_logs_note(database):
    empty = totals(database)
    assert (empty["label"], empty["why"]) == (EARLY, "No prediction has been logged yet.")
    assert empty["batches"] == []
    log_batch(database, buys=(30, -0.10), sells=(30, 0.10))
    answer = totals(database)
    assert set(answer) == {"label", "why", "note", "batches"}
    assert answer["label"] == NOT
    assert answer["why"].startswith("In the batch that started on 6 January 2025,")
    assert answer["note"] == (
        "This log grades the companies you chose to look up, not the method as a whole."
    )
    assert "conclusive" not in json.dumps(answer)


def test_grades_under_older_grading_rules_are_not_in_the_totals(database):
    log_batch(database)
    newer = {**RULES, "version": RULES["version"] + 1}
    [batch] = totals(database, newer)["batches"]
    assert batch["result"] == "Pending"
    assert batch["horizons"]["12"]["count"] == 0


def test_a_batchs_result_reads_only_its_own_numbers():
    twelve = {
        "by_rating": {"Buy": {"count": 30}, "Sell": {"count": 30}},
        "buys_minus_sells": {"value": 0.1, "low": 0.01, "high": 0.2},
        "hit_rate": {"value": 0.6, "low": 0.5, "high": 0.7},
        "baselines": {"random_mix_hit_rate": 0.4, "always_hold_hit_rate": 0.45},
    }
    assert batch_result(twelve, waiting=0, rules=RULES) == "Passes"
    assert batch_result(twelve, waiting=1, rules=RULES) == "Pending"
    # A margin that touches zero is not beyond it.
    touching = {**twelve, "buys_minus_sells": {"value": 0.1, "low": 0.0, "high": 0.2}}
    assert batch_result(touching, waiting=0, rules=RULES) == "Unclear"
    touching = {**twelve, "buys_minus_sells": {"value": -0.1, "low": -0.2, "high": 0.0}}
    assert batch_result(touching, waiting=0, rules=RULES) == "Unclear"
    even = {**twelve, "baselines": {"random_mix_hit_rate": 0.5, "always_hold_hit_rate": 0.45}}
    assert batch_result(even, waiting=0, rules=RULES) == "Unclear"
