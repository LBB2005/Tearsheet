"""One share basis on the days around a stock split.

A report's price, earnings per share, share count, market value and range are all in the shares
of the day its close is from. On the evening a split takes effect that close can still be the day
before's, in old shares. Each made-up world here is compared with the same world without the
split: only the units may differ.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

import pytest

from tearsheet import watchlist
from tearsheet.charts import chart_series
from tearsheet.companies import list_companies
from tearsheet.data.membership import load_bundled
from tearsheet.data.prices import SPY_CIK, PriceStore, split_factor_after
from tearsheet.db import open_database
from tearsheet.dig import peers
from tearsheet.dig.target import target
from tearsheet.export import all_data
from tearsheet.export import data as export_data
from tearsheet.grading import grade_due, load_rules
from tearsheet.methodology import load
from tearsheet.pipeline import Run
from tearsheet.predictions import summary_extras
from tearsheet.report_numbers import bar_numbers, numbers_for, run_price_date
from tearsheet.valuation import saved
from tests import test_grading
from tests.test_pipeline import WithFilingList, company_facts

# Company 12 of the made-up group is a Buy without a split. Its peer splits in some tests.
COMPANY, TICKER = 1012, "T12"
PEER = COMPANY + 1
SPLIT_DAY = date(2026, 11, 4)
DAY_BEFORE, DAY_AFTER = date(2026, 11, 3), date(2026, 11, 5)


def nine_pm(day: date) -> datetime:
    """9pm in New York that evening, in UTC (so already the next day there)."""
    return datetime(day.year, day.month, day.day, 2, tzinfo=UTC) + timedelta(days=1)


@dataclass
class World(WithFilingList):
    """Twenty made-up companies. The one with CIK `splitter` splits `ratio` for 1 on 4 November: its closes from
    that day on are in new shares. With `late`, the last session's closes are not in yet, for
    anyone; `late_only` is the one company they are missing for. With `filed_on_the_day`, the company's newest filing came out on 4 November, in new
    shares. With `cover`, the company's share count is only on its filing's cover page."""

    splitter: int | None = None
    ratio: float = 10.0
    late: bool = False
    late_only: int | None = None
    filed_on_the_day: bool = False
    cover: date | None = None

    async def company_facts(self, cik):
        facts = company_facts(cik - 1000)
        # A share count a year ago of its own, so no two companies tie on the change in it.
        counts = facts["facts"]["us-gaap"]["WeightedAverageNumberOfDilutedSharesOutstanding"]
        counts["units"]["shares"][0]["val"] += (cik - 1000) / 10
        if cik == COMPANY and self.filed_on_the_day:
            new = self.ratio if self.splitter == COMPANY else 1.0
            us, dei = facts["facts"]["us-gaap"], facts["facts"]["dei"]
            for tags in (us, dei):
                for tag, item in tags.items():
                    for unit, rows in item["units"].items():
                        for row in rows:
                            if row["filed"] != "2026-10-30":
                                continue
                            row["filed"] = SPLIT_DAY.isoformat()
                            if unit == "shares":
                                row["val"] *= new
                            elif tag == "EarningsPerShareDiluted":
                                row["val"] /= new
        if cik == COMPANY and self.cover is not None:
            facts["facts"]["dei"] = {}
        return facts

    async def cover_share_counts(self, cik, *, today):
        from tearsheet.data.sec import CoverCount

        new = self.ratio if self.splitter == COMPANY and self.cover >= SPLIT_DAY else 1.0
        return [CoverCount(TICKER, "us-gaap:CommonStockMember", 100.0 * new, self.cover)], "0001"

    async def fill_prices(self, store, members, *, end):
        await super().fill_prices(store, members, end=end)
        if self.late:
            store.conn.execute("DELETE FROM prices_daily WHERE date = ?", (end.isoformat(),))
        if self.late_only is not None:
            store.conn.execute(
                "DELETE FROM prices_daily WHERE date = ? AND cik = ?",
                (end.isoformat(), self.late_only),
            )
        if self.splitter is not None:
            split(store.conn, self.splitter, self.ratio)


def split(conn, cik: int, ratio: float) -> None:
    with conn:
        conn.execute(
            "UPDATE prices_daily SET close_unadjusted = close_unadjusted / ? WHERE cik = ? AND date >= ?",
            (ratio, cik, SPLIT_DAY.isoformat()),
        )
        conn.execute(
            "INSERT INTO corporate_actions VALUES (?, '', ?, 'split', ?, 't')",
            (cik, SPLIT_DAY.isoformat(), ratio),
        )


@pytest.fixture
def report(tmp_path):
    """Make a full report on the company, each in a data folder of its own."""
    opened = []

    def make(
        world: World, *, on: date = SPLIT_DAY, log: bool = False, withheld: bool = False
    ) -> Run:
        folder = tmp_path / f"w{len(opened)}"
        folder.mkdir()
        db = open_database(folder / "tearsheet.sqlite")
        opened.append(db)
        run = Run(
            db.conn,
            world,
            None,
            load(),
            mode="full",
            now=nine_pm(on),
            out_dir=None,
            log_predictions=log,
            backup_dir=folder / "backups",
        )
        run.result = asyncio.run(run.run(TICKER))
        assert run.withheld == withheld
        return run

    yield make
    for db in opened:
        db.close()


def figures(run: Run, cik: int = COMPANY) -> dict[str, float]:
    m = run.members[cik]
    v = m.valuation_inputs
    return {
        "price": v.price,
        "earnings per share": v.diluted_eps,
        "value per share": m.valuation.value,
        "shares": v.shares,
        "market value": v.market_value,
        "earnings yield": m.metrics["earnings_yield"].value,
    }


def in_shares(numbers: dict[str, float], new_per_old: float) -> dict[str, float]:
    """The same figures after a split of `new_per_old` for 1."""
    per_share = ("price", "earnings per share", "value per share", "bear", "base", "bull")
    return {
        k: v / new_per_old if k in per_share else v * new_per_old if k == "shares" else v
        for k, v in numbers.items()
    }


def outcome(run: Run) -> dict:
    rating, rng = run.rated
    return {
        "rating": rating.rating,
        "score": run.score_result.composite[COMPANY],
        "gap percentile": rating.gap_percentile,
        "bear": rng.bear,
        "base": rng.base,
        "bull": rng.bull,
    }


# (what the case is, the day the report is made, whether that day's closes are late, whether the
# close it is priced at is in new shares)
DAYS = [
    ("the evening before the close arrives", SPLIT_DAY, True, False),
    ("the same evening, the close in", SPLIT_DAY, False, True),
    ("the day before", DAY_BEFORE, False, False),
    ("the day after", DAY_AFTER, False, True),
]
RATIOS = pytest.mark.parametrize("ratio", [10.0, 0.1], ids=["10 for 1", "1 for 10"])


@RATIOS
@pytest.mark.parametrize(
    ("on", "late", "new_shares"), [d[1:] for d in DAYS], ids=[d[0] for d in DAYS]
)
def test_a_split_changes_only_the_units(report, on, late, new_shares, ratio):
    """Through to the rating and the range: the harm a mix of old and new shares did."""
    plain = report(World(late=late), on=on)
    run = report(World(splitter=COMPANY, ratio=ratio, late=late), on=on)
    units = ratio if new_shares else 1.0
    assert outcome(run)["rating"] == outcome(plain)["rating"] == "Buy"
    expected = in_shares(outcome(plain) | {"rating": 0}, units)
    assert outcome(run) | {"rating": 0} == pytest.approx(expected)
    assert figures(run) == pytest.approx(in_shares(figures(plain), units))


@RATIOS
@pytest.mark.parametrize(
    ("on", "late", "new_shares"), [d[1:] for d in DAYS], ids=[d[0] for d in DAYS]
)
def test_a_peers_split_does_not_move_the_company(report, on, late, new_shares, ratio):
    plain = report(World(late=late), on=on)
    run = report(World(splitter=PEER, ratio=ratio, late=late), on=on)
    units = ratio if new_shares else 1.0
    assert figures(run, PEER) == pytest.approx(in_shares(figures(plain, PEER), units))
    assert figures(run) == pytest.approx(figures(plain))
    assert outcome(run) == outcome(plain) | {
        k: pytest.approx(v) for k, v in outcome(plain).items() if k != "rating"
    }


@RATIOS
@pytest.mark.parametrize("late", [True, False], ids=["close not in", "close in"])
def test_a_filing_made_on_the_split_day_is_in_new_shares(report, late, ratio):
    plain = report(World(filed_on_the_day=True, late=late))
    run = report(World(filed_on_the_day=True, splitter=COMPANY, ratio=ratio, late=late))
    units = 1.0 if late else ratio
    assert figures(run) == pytest.approx(in_shares(figures(plain), units))


@RATIOS
@pytest.mark.parametrize("late", [True, False], ids=["close not in", "close in"])
@pytest.mark.parametrize(
    "counted", [date(2026, 10, 20), SPLIT_DAY], ids=["counted before", "counted on the day"]
)
def test_a_cover_page_count_is_in_the_closes_shares(report, counted, late, ratio):
    run = report(World(cover=counted, splitter=COMPANY, ratio=ratio, late=late))
    company = run.members[COMPANY]
    assert company.cover_shares == pytest.approx(100.0 if late else 100.0 * ratio)
    assert company.inputs.market_value == pytest.approx(company.price[1] * company.cover_shares)


# The company's figures with no split anywhere, from the code before this was fixed.
NO_SPLIT = {
    True: {
        "price": 38.613473402014755,
        "earnings per share": 2.548260000000001,
        "value per share": 24.98130727555724,
        "shares": 100.0,
        "market value": 3861.3473402014756,
        "earnings yield": 0.0659940630947497,
        "rating": "Buy",
        "score": 77.5,
        "gap percentile": 89.47368421052632,
        "bear": 26.21055658324059,
        "base": 38.316900100750544,
        "bull": 56.015019317433186,
    },
    False: {
        "price": 38.71353651565365,
        "earnings per share": 2.548260000000001,
        "value per share": 24.98130727555724,
        "shares": 100.0,
        "market value": 3871.353651565365,
        "earnings yield": 0.0658234878378942,
        "rating": "Buy",
        "score": 77.5,
        "gap percentile": 89.47368421052632,
        "bear": 26.260959050010996,
        "base": 38.39461578567675,
        "bull": 56.13452724717306,
    },
}


@pytest.mark.parametrize("late", [True, False], ids=["close not in", "close in"])
def test_with_no_split_nothing_moves(report, late):
    run = report(World(late=late))
    assert figures(run) | outcome(run) == NO_SPLIT[late] | {
        k: pytest.approx(v, rel=1e-12) for k, v in NO_SPLIT[late].items() if k != "rating"
    }


# --- read back after the split day's close has come in --------------------------------------------


def closes_arrive(run: Run, ratio: float) -> float:
    """The closes of 4 and 5 November come in, the splitter's in new shares. Its latest one."""
    conn, last = run.conn, run.members[COMPANY].price[1]
    with conn:
        for cik in [*run.members, SPY_CIK]:
            old = PriceStore(conn).latest_close(cik, up_to=DAY_BEFORE)[1]
            new = old / ratio if cik == COMPANY else old
            for day, move in ((SPLIT_DAY, 1.01), (DAY_AFTER, 1.02)):
                conn.execute(
                    "INSERT INTO prices_daily VALUES (?, '', ?, ?, 1000, 't', 't')",
                    (cik, day.isoformat(), new * move),
                )
    return last / ratio * 1.02


@pytest.fixture(params=[10.0, 0.1], ids=["10 for 1", "1 for 10"])
def later(report, request):
    """An official report priced at the old close on the split evening, read two days later."""
    ratio = request.param
    run = report(World(splitter=COMPANY, ratio=ratio, late=True), log=True)
    assert run.prediction_id is not None
    return run, ratio, closes_arrive(run, ratio)


def saved_report(run: Run) -> dict:
    row = run.conn.execute(
        "SELECT json FROM sections WHERE report_id = ? AND key = 'report'", (run.result.report_id,)
    ).fetchone()
    return json.loads(row[0])


def test_the_report_keeps_the_day_of_the_close_it_was_priced_at(later):
    run, _, _ = later
    assert run_price_date(run.conn, run.run_id) == DAY_BEFORE
    levels = run.conn.execute("SELECT price_date, price FROM report_levels").fetchone()
    assert tuple(levels) == (DAY_BEFORE.isoformat(), run.members[COMPANY].price[1])
    [line] = [p for p in saved_report(run)["methodology"] if p.startswith("Prices as of")]
    assert line.startswith("Prices as of 3 Nov 2026.")


def test_the_chart_and_the_top_bar_show_the_range_in_todays_shares(later):
    run, ratio, close = later
    _, rng = run.rated
    expected = {
        k: pytest.approx(getattr(rng, k) / ratio, abs=0.06) for k in ("bear", "base", "bull")
    }
    chart = chart_series(run.conn, COMPANY, run.run_id)
    assert chart["close"][-1] == pytest.approx(close)
    assert chart["range"] == expected
    numbers = numbers_for(run.conn, saved_report(run), run.run_id, COMPANY)
    assert bar_numbers(run.conn, numbers, run.run_id, COMPANY)["range"] == expected
    # The past year's line ends at the close the report was priced at, in its shares.
    assert numbers["weekly"][-1] == {
        "date": DAY_BEFORE.isoformat(),
        "close": pytest.approx(run.members[COMPANY].price[1]),
    }


@pytest.mark.parametrize("hidden", [False, True], ids=["the report", "only its prediction"])
def test_the_watchlist_measures_todays_close_against_levels_in_its_shares(later, hidden):
    run, ratio, close = later
    _, rng = run.rated
    if hidden:
        with run.conn:
            run.conn.execute(
                "INSERT INTO hidden_reports VALUES (?, '2026-11-06')", (run.result.report_id,)
            )
    shown = watchlist.levels_for(run.conn, COMPANY)
    at = watchlist._at(shown.levels, PriceStore(run.conn).splits(COMPANY), DAY_AFTER)
    assert at["report_price"] == pytest.approx(close / 1.02, abs=1e-5)
    assert [at[k] for k in ("bear", "base", "bull")] == pytest.approx(
        [getattr(rng, k) / ratio for k in ("bear", "base", "bull")], abs=1e-5
    )
    assert shown.then == (DAY_BEFORE, run.members[COMPANY].price[1])


def test_the_log_page_gives_every_price_in_the_predictions_shares(later):
    run, _, _ = later
    price = run.members[COMPANY].price[1]
    row = run.conn.execute("SELECT * FROM predictions").fetchone()
    extras = summary_extras(run.conn, row)
    assert extras["report_price"] == pytest.approx(price)
    assert extras["report_price_date"] == DAY_BEFORE.isoformat()
    assert extras["price"] == pytest.approx(price * 1.02)
    [company] = list_companies(run.conn)
    assert company["since_report"] == pytest.approx(0.02)


def test_the_downloads_use_the_closes_own_day(later):
    run, ratio, _ = later
    price = run.members[COMPANY].price[1]
    d = export_data.load(run.conn, run.result.report_id)
    assert d.price_day == DAY_BEFORE and d.split_factor == pytest.approx(ratio)
    row = run.conn.execute("SELECT * FROM predictions").fetchone()
    line = all_data._prediction_row(all_data._Store(run.conn), row)
    assert (
        DAY_BEFORE in line and pytest.approx(price) in line and pytest.approx(price * 1.02) in line
    )


def resumed(run: Run) -> Run:
    """The run again, as if it had stopped after its rating, on the closes stored by now."""
    with run.conn:
        for table in ("report_levels", "claims", "sections", "reports"):
            run.conn.execute(f"DELETE FROM {table}")

    class Stored(World):
        async def fill_prices(self, store, members, *, end):
            pass  # the closes are in the data folder already

    again = Run(run.conn, Stored(), None, load(), mode="full", now=run.now, run_id=run.run_id)
    asyncio.run(again.run(TICKER, resume=True))
    return again


def test_a_resumed_report_keeps_the_closes_it_was_rated_at(later):
    """Its prediction can't be changed, so the numbers must not move to another close's shares."""
    run, _, _ = later
    again = resumed(run)
    assert {c: m.price for c, m in again.members.items()} == {
        c: m.price for c, m in run.members.items()
    }
    assert outcome(again) == outcome(run)
    assert run_price_date(run.conn, run.run_id) == DAY_BEFORE


def test_a_resumed_report_keeps_each_companys_own_close(report):
    """Only the company's own close was late: its peers and SPY had theirs."""
    run = report(World(splitter=COMPANY, late_only=COMPANY), log=True)
    assert run.members[COMPANY].price[0] == DAY_BEFORE
    assert run.members[PEER].price[0] == SPLIT_DAY
    with run.conn:
        run.conn.execute(
            "INSERT INTO prices_daily VALUES (?, '', ?, 3.9, 1000, 't', 't')",
            (COMPANY, SPLIT_DAY.isoformat()),
        )
    again = resumed(run)
    assert {c: m.price for c, m in again.members.items()} == {
        c: m.price for c, m in run.members.items()
    }
    values = [{c: m.metrics for c, m in r.members.items()} for r in (again, run)]
    assert values[0] == values[1]
    assert outcome(again) == outcome(run)


def test_a_withheld_report_is_resumed_at_the_newest_close(report):
    """It was never rated, so there is no close to keep: the old one must not come back."""

    class Old(World):
        async def fill_prices(self, store, members, *, end):
            await super().fill_prices(store, members, end=end)
            self.kept = store.conn.execute(
                "SELECT * FROM prices_daily WHERE date > '2026-10-20'"
            ).fetchall()
            store.conn.execute("DELETE FROM prices_daily WHERE date > '2026-10-20'")

    world = Old()
    run = report(world, withheld=True)
    with run.conn:
        run.conn.executemany("INSERT INTO prices_daily VALUES (?, ?, ?, ?, ?, ?, ?)", world.kept)
    again = resumed(run)
    assert not again.withheld
    assert again.members[COMPANY].price[0] == SPLIT_DAY
    expected = outcome(report(World()))
    assert outcome(again)["rating"] == expected["rating"]
    assert outcome(again) | {"rating": 0} == pytest.approx(expected | {"rating": 0})


def test_a_prediction_is_logged_with_its_price_day_already_saved(report, monkeypatch):
    """A prediction can't be changed or deleted, so its shares must be known even if the run
    stops right after it."""
    seen = []
    log = Run._log_prediction

    def watched(self, *args, **kwargs):
        seen.append(saved.price_day(self.conn, self.run_id))
        return log(self, *args, **kwargs)

    monkeypatch.setattr(Run, "_log_prediction", watched)
    report(World(splitter=COMPANY, late=True), log=True)
    assert seen == [DAY_BEFORE]


def test_dig_deeper_reads_spy_up_to_the_close_the_report_read_it_to(report, monkeypatch, tmp_path):
    """It works the group's scores out again, and momentum counts less after a fall in SPY. Here
    only the company's own close was late, so the report had SPY's."""
    run = report(World(late_only=COMPANY))
    seen = []

    def recomputed(*args, price_date, **kwargs):
        seen.append(price_date)
        raise peers.NoMethodCopy(run.run_id)

    monkeypatch.setattr(peers, "recompute_scores", recomputed)
    holdings = load_bundled()
    peers.peers_part(
        run.conn,
        tmp_path,
        target(run.conn, COMPANY, holdings),
        PriceStore(run.conn),
        holdings,
        up_to=DAY_BEFORE,
        before="2026-11-06T00:00:00+00:00",
    )
    assert seen == [SPLIT_DAY]


# --- runs from before the close's day was saved ---------------------------------------------------


def as_an_older_run(run: Run, levels_day: date) -> None:
    with run.conn:
        run.conn.execute("DELETE FROM step_outputs WHERE step = ?", (saved.STEP,))
        run.conn.execute("UPDATE report_levels SET price_date = ?", (levels_day.isoformat(),))


def test_an_older_report_is_not_scaled_before_the_split_days_close_is_in(report):
    """Its levels carry the split day, a day after the close it was priced at. Until that day's
    close is in, the newest close is still in the levels' own old shares."""
    run = report(World(splitter=COMPANY, late=True), log=True)
    as_an_older_run(run, SPLIT_DAY)
    day, close = run.members[COMPANY].price
    _, rng = run.rated
    shown = watchlist.levels_for(run.conn, COMPANY)
    at = watchlist._at(shown.levels, PriceStore(run.conn).splits(COMPANY), day)
    assert at["report_price"] == pytest.approx(close, abs=1e-5)
    assert at["base"] == pytest.approx(rng.base, abs=1e-5)
    assert chart_series(run.conn, COMPANY, run.run_id)["range"]["base"] == pytest.approx(
        rng.base, abs=0.01
    )
    row = run.conn.execute("SELECT * FROM predictions").fetchone()
    assert summary_extras(run.conn, row)["price"] == pytest.approx(close)


def test_an_older_evening_prediction_is_in_that_evenings_shares(report):
    """Made at 9pm in New York the day before a split: already the split's day in UTC."""
    run = report(World(splitter=COMPANY), on=DAY_BEFORE, log=True)
    as_an_older_run(run, DAY_BEFORE)
    price = run.members[COMPANY].price[1]
    closes_arrive(run, 10.0)
    row = run.conn.execute("SELECT * FROM predictions").fetchone()
    extras = summary_extras(run.conn, row)
    assert extras["report_price"] == pytest.approx(price)
    assert extras["price"] == pytest.approx(price * 1.02)


@RATIOS
@pytest.mark.parametrize(
    "split_on",
    [date(2025, 1, 6), date(2025, 1, 7), date(2025, 1, 8)],
    ids=["the day of the report", "the day grading starts", "the day after that"],
)
def test_a_prediction_is_graded_in_one_kind_of_share(database, tmp_path, split_on, ratio):
    """Made at 10am on Monday 6 January 2025, so priced at Friday's close; graded from the 7th's."""

    def graded(db, splits: bool) -> list[dict]:
        store = test_grading.setup(db)
        if splits:
            with db.conn:
                db.conn.execute(
                    "UPDATE prices_daily SET close_unadjusted = close_unadjusted / ?"
                    " WHERE cik = ? AND date >= ?",
                    (ratio, test_grading.COMPANY, split_on.isoformat()),
                )
                db.conn.execute(
                    "INSERT INTO corporate_actions VALUES (?, '', ?, 'split', ?, 't')",
                    (test_grading.COMPANY, split_on.isoformat(), ratio),
                )
        grade_due(db.conn, store, load_rules(), now=datetime(2026, 4, 1, tzinfo=UTC))
        return [g[4] for g in test_grading.grades(db)]

    other = open_database(tmp_path / "plain.sqlite")
    plain = graded(other, False)
    other.close()
    units = ratio if split_on <= date(2025, 1, 7) else 1.0
    for a, b in zip(graded(database, True), plain, strict=True):
        assert a["start_price"] == pytest.approx(b["start_price"] / units)
        for key in ("bear", "base", "bull", "outcome", "interval_score"):
            assert a["range"][key] == pytest.approx(b["range"][key] / units), key
        assert a["range"]["inside"] == b["range"]["inside"]
        assert a["excess"] == pytest.approx(b["excess"]) and a["hit"] == b["hit"]


def test_a_filings_split_factor_also_runs_backwards(database):
    """A filing made after the close it is set beside. The shared `split_factor_after`, which puts
    old closes and levels into today's shares, still goes one way only."""
    store = PriceStore(database.conn)
    splits = {date(2026, 11, 4): 10.0, date(2026, 11, 6): 2.0, date(2026, 11, 9): -1.0}
    with database.conn:
        for day, ratio in splits.items():
            database.conn.execute(
                "INSERT INTO corporate_actions VALUES (1, '', ?, 'split', ?, 't')",
                (day.isoformat(), ratio),
            )

    def new_per_old(a: int, b: int) -> float:
        return store.split_factor(1, after=date(2026, 11, a), up_to=date(2026, 11, b))

    assert (new_per_old(3, 4), new_per_old(4, 5), new_per_old(3, 10)) == (10.0, 1.0, 20.0)
    assert (new_per_old(4, 3), new_per_old(5, 4), new_per_old(10, 3)) == pytest.approx(
        (0.1, 1.0, 0.05)
    )
    assert split_factor_after(splits, date(2026, 11, 10), up_to=date(2026, 11, 3)) == 1.0
