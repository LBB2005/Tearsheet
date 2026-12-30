"""Measures an older method saved, worked out again from the same filings (chat/restated.py).
The companies are invented: company i's net debt is 0.2 times its revenue, by hand."""

from __future__ import annotations

import json
import sqlite3
import subprocess
import threading

import pytest

from tearsheet import METHOD_CODE_VERSION
from tearsheet.chat import compare, restated
from tearsheet.chat.history import FACTS_URL
from tearsheet.chat.restated import COUNT_DEBT, FILE_NAME, Restated, fill_apart
from tearsheet.methodology import load
from tearsheet.metrics import Metric
from tearsheet.scoring import MomentumScaling, score_group
from tests.chat_data import add_sections, lookups, report, sections_json
from tests.test_companies import add_close
from tests.test_pipeline import company_facts

GROUP = range(8)
OWN = 1000
PRICE = 50.0
STARTED = "2026-11-04T02:00:00+00:00"
# Company 0: margin 10%, depreciation 4%, growth 3% on nine months of 0.74 of a year.
RIGHT = 0.2 / (0.14 * (1 + 0.74 * 0.03))
WRONG = -0.7


def put(rawstore, cik, doc, run_id="run-old"):
    rawstore.put(json.dumps(doc).encode(), FACTS_URL.format(cik=cik), "sec", "application/json",
                 run_id)  # fmt: skip


def stamp(conn, run_id="run-old", ended="2026-11-04T02:05:00+00:00"):
    """The run's own downloads happened during it, whatever today is."""
    with conn:
        conn.execute("UPDATE runs SET ended_at = ? WHERE run_id = ?", (ended, run_id))
        conn.execute("UPDATE fetch_log SET fetched_at = ? WHERE run_id = ?", (ended, run_id))


@pytest.fixture
def old(database, rawstore, tmp_path):
    """A report by method 4 whose run read every debt as almost nothing."""
    conn = database.conn
    report(conn, OWN, "COZ", run_id="run-old", report_id="rep-old", started=STARTED, price=PRICE,
           price_date="2026-11-03", method=4)  # fmt: skip
    for i in GROUP:
        put(rawstore, OWN + i, company_facts(i))
        add_close(conn, OWN + i, "2026-11-03", PRICE)
    stamp(conn)
    reader = Restated(conn, rawstore.raw_dir, {}, tmp_path / "making.sqlite")
    run = reader._run("run-old")
    start = {
        "earnings_yield": (None, {"price": PRICE}),
        "free_cash_flow_yield": (None, {"market_value": PRICE * 100}),
    }
    group = {}
    for i in GROUP:
        made = reader._again(run, OWN + i, {n: start.get(n, (None, {})) for n in ALL})
        group[OWN + i] = {
            n: Metric(n, WRONG + i / 100 if n == "net_debt_to_ebitda" else 0.1 * (i + 1), {})
            if n in COUNT_DEBT
            else m
            for n, m in made.items()
        }
    reader.close()
    with conn:
        conn.executemany(
            "INSERT INTO metrics (run_id, cik, name, value, inputs_json) VALUES ('run-old', ?, ?, ?, ?)",
            [(c, n, m.value, json.dumps(m.inputs)) for c, by in group.items() for n, m in by.items()],
        )  # fmt: skip
    parts = score_group(group, load().weights, scaling=MomentumScaling(False, "")).factors[OWN]
    data = sections_json({"results": [f"Net debt to EBITDA was {WRONG:.1f}×.", "Sales rose."]})
    data["sections"].append({
        "key": "score", "number": 8, "title": "Score", "paragraphs": [], "sentences": [],
        "table": [["Part", "Percentile", "Weight"],
                  *[[k.replace("_", " "), f"{v:.0f}", "16.7%"] for k, v in parts.items()]],
    })  # fmt: skip
    add_sections(conn, "rep-old", data)
    return conn


ALL = (
    "earnings_yield", "ebit_to_ev", "free_cash_flow_yield", "sales_to_ev", "momentum_12m",
    "return_on_invested_capital", "return_on_equity", "gross_profit_to_assets", "operating_margin",
    "asset_growth", "net_share_issuance", "net_debt_to_ebitda", "interest_coverage",
    "accruals_to_assets", "operating_cash_flow_to_net_income",
)  # fmt: skip


@pytest.fixture
def again(old, rawstore):
    reader = Restated(old, rawstore.raw_dir, {})
    yield reader
    reader.close()


def saved(conn, name, cik=OWN):
    return conn.execute(
        "SELECT value FROM metrics WHERE cik = ? AND name = ?", (cik, name)
    ).fetchone()[0]


def test_debt_is_worked_out_again_and_the_rest_stands(old, again):
    now = again.measures("run-old", OWN)
    assert now["net_debt_to_ebitda"][0] == pytest.approx(RIGHT)
    assert now["net_debt_to_ebitda"][1]["net_debt"] == pytest.approx(200.0)
    for name in set(ALL) - set(COUNT_DEBT):
        assert now[name][0] == pytest.approx(saved(old, name)), name


def test_what_a_report_saved_is_never_changed(old, again):
    before = list(old.iterdump())
    again.fill()
    assert again.parts("run-old", {"balance sheet": 1}) is not None
    assert list(old.iterdump()) == before
    assert saved(old, "net_debt_to_ebitda") == WRONG


def test_a_run_by_todays_method_is_left_alone(old, again):
    old.execute("UPDATE runs SET method_code_version = ?", (METHOD_CODE_VERSION,))
    assert again.measures("run-old", OWN) is None
    assert again.parts("run-old", {"balance sheet": 88}) == {"balance sheet": 88}
    assert again.outdated("run-old", OWN, {"net_debt_to_ebitda": "ratio"}) == set()


def test_without_the_filings_a_debt_figure_is_left_out_not_repeated(old, again):
    old.execute("DELETE FROM fetch_log WHERE request_key = ?", (FACTS_URL.format(cik=OWN),))
    now = again.measures("run-old", OWN)
    assert all(now[n][0] is None for n in COUNT_DEBT)
    assert now["operating_margin"][0] == saved(old, "operating_margin")


def test_files_that_give_other_figures_are_not_trusted(old, again, rawstore):
    put(rawstore, OWN, company_facts(5))
    stamp(old)
    now = again.measures("run-old", OWN)
    assert all(now[n][0] is None for n in COUNT_DEBT)
    assert now["operating_margin"][0] == saved(old, "operating_margin")


def test_a_file_from_after_the_report_is_not_read(old, again, rawstore):
    put(rawstore, OWN, company_facts(5), run_id="run-later")
    stamp(old, "run-later", "2026-12-01T00:00:00+00:00")
    assert again.measures("run-old", OWN)["net_debt_to_ebitda"][0] == pytest.approx(RIGHT)


def test_earnings_are_put_in_the_prices_shares(old, again):
    """Two for one after the September quarter ended, before the price: half the earnings."""
    old.execute("INSERT INTO corporate_actions VALUES (?, '', '2026-11-02', 'split', 2.0, 't')", (OWN,))  # fmt: skip
    now, then = again.measures("run-old", OWN), saved(old, "earnings_yield")
    assert now["earnings_yield"][0] == pytest.approx(then / 2)


def test_the_score_parts_that_count_debt_are_worked_out_again(old, rawstore, tmp_path, database):
    look = lookups(database, tmp_path)
    s = look.stock(OWN)
    shown = {
        r[0]: int(r[1])
        for r in look._stored("rep-old")["sections"][-1]["table"][1:]
    }  # fmt: skip
    assert s.parts_moved and s.parts["balance sheet"] < shown["balance sheet"]
    for name in ("capital discipline", "earnings quality"):
        assert s.parts[name] == shown[name]
    block = compare.score_parts(look, [s], [compare.source(look, s)])
    assert "newer rules" in block.data["note"]
    look.index.close()
    look.close()


def test_parts_that_cannot_be_checked_lose_only_those_that_count_debt(again):
    shown = {"balance sheet": 88, "valuation": 60, "profitability": 50, "earnings quality": 101}
    assert again.parts("run-old", shown) == {"earnings quality": 101}


def test_answers_use_the_right_debt_and_drop_the_old_sentence(old, tmp_path, database):
    look = lookups(database, tmp_path)
    look.metrics([OWN], ["net_debt_to_ebitda"], inputs=True)
    text = look.pack.items[0].text
    assert f"{RIGHT:.1f}×" in text and "-0.7" not in text
    kept = [s["text"] for s in look.sentences(OWN, "rep-old")["results"]]
    assert kept == ["Sales rose."]
    look.index.close()
    look.close()


def test_comparing_two_reports_drops_the_old_debt_sentence(old, tmp_path, database):
    report(old, OWN, "COZ", run_id="run-new", report_id="rep-new", price=PRICE,
           started="2026-11-08T02:00:00+00:00")  # fmt: skip
    add_sections(old, "rep-new", sections_json({"results": ["Sales fell."]}))
    look = lookups(database, tmp_path)
    look.changes(OWN)
    text = "\n".join(i.text for i in look.pack.items)
    assert "Sales rose." in text and "Sales fell." in text and "-0.7×" not in text
    look.index.close()
    look.close()


def test_it_is_worked_out_once(old, rawstore, tmp_path):
    first = Restated(old, rawstore.raw_dir, {})
    first.fill()
    right = first.measures("run-old", OWN)
    first.close()
    assert (tmp_path / "data" / FILE_NAME).stat().st_mode & 0o077 == 0
    for file in rawstore.raw_dir.rglob("*.gz"):
        file.unlink()
    second = Restated(old, rawstore.raw_dir, {})
    assert second.measures("run-old", OWN) == right
    second.close()


def test_a_broken_file_is_made_again_and_none_at_all_still_works(old, rawstore, tmp_path):
    path = tmp_path / "data" / FILE_NAME
    path.write_bytes(b"not a database" * 100)
    mended = Restated(old, rawstore.raw_dir, {})
    assert mended.measures("run-old", OWN)["net_debt_to_ebitda"][0] == pytest.approx(RIGHT)
    mended.close()
    assert sqlite3.connect(path).execute("SELECT COUNT(*) FROM kept").fetchone()[0] > 0
    without = Restated(old, rawstore.raw_dir, {}, tmp_path / "no such folder" / "x.sqlite")
    assert without._cache is None
    assert without.measures("run-old", OWN)["net_debt_to_ebitda"][0] == pytest.approx(RIGHT)


def test_filling_stops_when_told(old, again):
    again.fill(lambda: True)
    assert again._cache.execute("SELECT COUNT(*) FROM kept").fetchone()[0] == 0


def test_the_file_is_filled_by_a_process_of_its_own(old, rawstore, database):
    """The engine's threads would hold up every other request while it lasts."""
    fill_apart(database.path, rawstore.raw_dir, threading.Event())
    kept = sqlite3.connect(rawstore.raw_dir.with_name(FILE_NAME))
    assert kept.execute("SELECT COUNT(*) FROM kept WHERE key LIKE 'parts:%'").fetchone()[0] == 1
    assert kept.execute("SELECT COUNT(*) FROM kept WHERE key LIKE 'inputs:%'").fetchone()[0] == 8
    kept.close()


def test_the_process_is_ended_when_tearsheet_closes(old, rawstore, database, monkeypatch):
    started = []
    real = subprocess.Popen

    def sleeper(command, **kwargs):
        started.append(real(["/bin/sleep", "60"], **kwargs))
        return started[0]

    monkeypatch.setattr(restated.subprocess, "Popen", sleeper)
    stop = threading.Event()
    stop.set()
    fill_apart(database.path, rawstore.raw_dir, stop)
    assert started[0].returncode is not None and started[0].returncode < 0


def test_only_a_question_about_many_waits_for_the_filling(again, monkeypatch):
    asked = []

    class Filling:
        def is_set(self):
            return False

        def wait(self, seconds):
            asked.append(seconds)

    monkeypatch.setattr(restated, "filled", Filling())
    again.wait_for_many(2)
    assert asked == []
    again.wait_for_many(500)
    assert asked == [restated.LONGEST_WAIT]
