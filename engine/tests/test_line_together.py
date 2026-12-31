"""The line writing several reports side by side (batch.py, the server's line methods).

Every run uses the fake companies T0, T1, … saved inputs and the fake AI tool; nothing is live.
"""

from __future__ import annotations

import asyncio
import json
import time
from collections import Counter
from contextlib import asynccontextmanager
from datetime import timedelta

import httpx
import pytest

from tearsheet import config
from tearsheet.ai.client import AIAuthError, AIClient, AIUsageLimit, ToolState
from tearsheet.batch import OFFLINE, USAGE_HIGH, USAGE_WEEK, Entry, ReportLine
from tearsheet.data import membership
from tearsheet.http import HttpClient
from tearsheet.text.readers import FilingReaders
from tests.fakes.ai import FakeConnector
from tests.test_batch import _fast_clock, _line_notes, _settle, _with_usage, fake_holdings
from tests.test_pipeline import NOW, clean_ai
from tests.test_protocol import Harness, run
from tests.test_replay import LoggedData


@pytest.fixture(autouse=True)
def fake_list(monkeypatch):
    monkeypatch.setattr(membership, "load_bundled", fake_holdings)
    monkeypatch.setattr(membership, "MIN_ROWS", 1)
    monkeypatch.setattr(config, "REPORTS_IN_PARALLEL", 4)


def harness(tmp_path, **kwargs) -> Harness:
    h = Harness(tmp_path, **kwargs)
    h.server.line_poll_s = 0.01

    @asynccontextmanager
    async def logged(run_id, conn, rawstore):
        yield LoggedData(rawstore, run_id)

    h.server.data_factory = logged
    return h


async def until(true, what: str) -> None:
    for _ in range(4000):
        if true():
            return
        await asyncio.sleep(0.002)
    raise AssertionError(f"never: {what}")


def outcomes(h: Harness) -> dict[str, str]:
    return {i["ticker"]: i["outcome"] for i in _line_notes(h)[-1]["finished"]}


def most_together(h: Harness) -> int:
    return max(len(n["together"]) for n in _line_notes(h))


def numbers(h: Harness) -> dict[str, dict]:
    """Every number of each company's report: its metrics and its peers', the peer weights, the
    prediction (score, rating, price range) and the text's own numbers, without ids and times."""
    conn = h.server.db.conn
    out = {}
    for run_id, report_id, ticker in conn.execute(
        "SELECT p.run_id, r.report_id, p.ticker FROM predictions p JOIN reports r USING (run_id)"
    ).fetchall():
        [prediction] = conn.execute(
            "SELECT prediction_id, score, rating, probability, bear, base, bull, uncertainty,"
            " percentile_lines_json FROM predictions WHERE run_id = ?",
            (run_id,),
        )
        sections = {
            key: text.replace(run_id, "RUN")
            .replace(report_id, "REPORT")
            .replace(prediction[0], "PREDICTION")
            for key, text in conn.execute(
                "SELECT key, json FROM sections WHERE report_id = ? ORDER BY key", (report_id,)
            )
        }
        out[ticker] = {
            "prediction": tuple(prediction)[1:],
            "metrics": [
                tuple(r)
                for r in conn.execute(
                    "SELECT cik, name, value, inputs_json FROM metrics WHERE run_id = ?"
                    " ORDER BY cik, name",
                    (run_id,),
                )
            ],
            "peers": [
                tuple(r)
                for r in conn.execute(
                    "SELECT cik, peer_cik, weight FROM peer_groups WHERE run_id = ?"
                    " ORDER BY peer_cik",
                    (run_id,),
                )
            ],
            "sections": sections,
        }
    return out


def test_the_same_numbers_alone_and_side_by_side(tmp_path, monkeypatch):
    tickers = [f"T{i}" for i in range(6)]

    def write(folder: str, at_once: int) -> tuple[dict, int]:
        monkeypatch.setattr(config, "REPORTS_IN_PARALLEL", at_once)
        h = harness(tmp_path / folder, delay_s=0.002, log_predictions=True)
        if at_once > 1:  # as the engine runs them: filings read in helper processes
            h.server.readers = FilingReaders(2)

        async def go():
            await h.server.start()
            await h.call("add_to_line", {"queries": tickers})
            await h.server.wait_for_line()

        run(go())
        assert outcomes(h) == dict.fromkeys(tickers, "ready")
        found = numbers(h), most_together(h)
        h.server.close()
        return found

    alone, one = write("alone", 1)
    beside, several = write("beside", 4)
    assert (one, several) == (1, 4)
    assert set(alone) == set(tickers)
    for ticker in tickers:
        assert len(alone[ticker]["metrics"]) > 50 and alone[ticker]["prediction"][0] is not None
        for part in ("metrics", "peers", "prediction", "sections"):
            assert alone[ticker][part] == beside[ticker][part], (ticker, part)


def test_the_ai_calls_of_all_reports_share_one_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "AI_CALLS_IN_PARALLEL_ALL", 7)
    now, most, per_report = Counter(), Counter(), []

    class Counting(FakeConnector):
        async def call(self, request):
            now["all"] += 1
            most["all"] = max(most["all"], now["all"])
            try:
                return await super().call(request)
            finally:
                now["all"] -= 1

    h = harness(tmp_path)

    def ai(conn, tool):
        state = ToolState(conn, "claude")
        state.record_check(version="1.0", model_ids=["fake-small"], form="full", passed=True)
        connector = Counting(default=clean_ai, delay_s=0.01)
        per_report.append(connector)
        return AIClient(connector, state, retry_wait_s=0)

    h.server.ai_factory = ai

    async def go():
        await h.server.start()
        await h.call("add_to_line", {"queries": ["T0", "T1", "T2", "T3", "T4"]})
        await h.server.wait_for_line()

    run(go())
    assert set(outcomes(h).values()) == {"ready"} and most_together(h) == 4
    assert most["all"] == 7
    assert all(c.max_active <= config.AI_CALLS_IN_PARALLEL for c in per_report)
    h.server.close()


def test_one_lockdown_check_serves_every_report_and_a_failed_one_blocks_them_all(tmp_path):
    from tearsheet.ai import client as ai_client

    async def go(passes: bool, folder: str):
        from tearsheet.db import open_database

        conn = open_database(config.Paths(tmp_path / folder).ensure().db).conn
        checks = []

        async def check(connector, *args, **kwargs):
            checks.append(1)
            await asyncio.sleep(0.01)
            return passes

        slots, lock = asyncio.Semaphore(16), asyncio.Lock()
        clients = [
            AIClient(FakeConnector(default=clean_ai), ToolState(conn, "claude"), retry_wait_s=0)
            for _ in range(4)
        ]
        for c in clients:
            c.share(slots, lock)
            await c.start()
            assert c._gate
        return clients, checks, conn

    clients, _, conn = run(go(True, "a"))
    # One report's check passes: the others see it before their next call.
    clients[0].state.record_check(version="1.0", model_ids=[], form="full", passed=True)
    for c in clients:
        c._read_gate()
        assert not c._gate and not c._blocked
    # One report's AI tried to use a tool: every report checks again before its next call.
    clients[1].state.mark_tool_use_attempt()
    for c in clients:
        c._read_gate()
        assert c._gate
    # The check failed: every report stops.
    conn.execute("UPDATE tool_versions SET blocked_reason = 'lockdown_failed'")
    for c in clients:
        with pytest.raises(ai_client.AIError):
            run(c._pass_gate())


def test_cancel_all_stops_every_report_being_written(tmp_path):
    h = harness(tmp_path, delay_s=0.02)

    async def go():
        await h.server.start()
        await h.call("add_to_line", {"queries": [f"T{i}" for i in range(7)]})
        await until(lambda: len(h.server.actives) == 4, "four reports going")
        await until(lambda: all(e.run_id for e in h.server.line.together), "all four named")
        cleared = await h.call("clear_line", {}, id_=2)
        await h.server.wait_for_line()
        await until(lambda: not h.server.runs, "every report ended")
        return cleared["result"]

    cleared = run(go())
    assert cleared["waiting"] == cleared["together"] == [] and cleared["writing"] is None
    rows = h.server.db.conn.execute("SELECT status, COUNT(*) FROM runs GROUP BY status").fetchall()
    assert [tuple(r) for r in rows] == [("cancelled", 4)]
    assert h.notes("report_ready") == [] and _line_notes(h)[-1]["finished"] == []
    h.server.close()


def test_one_company_failing_leaves_the_others_alone(tmp_path):
    h = harness(tmp_path, delay_s=0.002)

    original = h.server._begin_report

    async def begin(query, tool, **kwargs):
        if query == "T2":
            raise ValueError("a filing that can't be read")
        return await original(query, tool, **kwargs)

    h.server._begin_report = begin

    async def go():
        await h.server.start()
        await h.call("add_to_line", {"queries": [f"T{i}" for i in range(6)]})
        await h.server.wait_for_line()

    run(go())
    assert outcomes(h) == {**dict.fromkeys(["T0", "T1", "T3", "T4", "T5"], "ready"), "T2": "failed"}
    assert _line_notes(h)[-1]["paused"] is None and most_together(h) == 4
    h.server.close()


def _limited_at_narrate(reset: str | None):
    def ai(request):
        if request.task == "narrate":
            return AIUsageLimit("Your plan's usage limit is reached.", reset_at=reset)
        return clean_ai(request)

    return ai


def test_a_usage_limit_stops_several_and_every_one_resumes_when_it_resets(tmp_path):
    h = harness(tmp_path, ai_default=_limited_at_narrate("2026-11-05T03:00:00+00:00"))

    def limit_over():
        h.ai_default = clean_ai

    clock = _fast_clock(h, limit_over)

    async def go():
        await h.server.start()
        await h.call("add_to_line", {"queries": [f"T{i}" for i in range(6)]})
        await _settle(h)

    run(go())
    paused = [n for n in _line_notes(h) if n["paused"]]
    assert {n["paused"]["code"] for n in paused} == {"USAGE_LIMIT"}
    assert clock[0] >= NOW.replace(hour=3, minute=2)
    assert outcomes(h) == {f"T{i}": "ready" for i in range(6)}
    # Each stopped report went on where it stopped: one run a company, none started again.
    rows = h.server.db.conn.execute("SELECT cik, COUNT(*), MIN(status) FROM runs GROUP BY cik")
    assert [tuple(r) for r in rows] == [(1000 + i, 1, "done") for i in range(6)]
    h.server.close()


def test_resume_by_hand_carries_on_with_every_stopped_report(tmp_path):
    h = harness(tmp_path, ai_default=_limited_at_narrate(None))

    async def go():
        await h.server.start()
        await h.call("add_to_line", {"queries": [f"T{i}" for i in range(6)]})
        await h.server.wait_for_line()
        paused = _line_notes(h)[-1]
        h.ai_default = clean_ai
        await h.call("resume", {"run_id": paused["paused"]["run_id"]}, id_=2)
        await h.server.wait_for_line()
        return paused

    paused = run(go())
    stopped = [i["ticker"] for i in paused["finished"]]
    assert 1 <= len(stopped) <= 4 and len(stopped) + len(paused["waiting"]) == 6
    assert outcomes(h) == {f"T{i}": "ready" for i in range(6)}
    assert h.server.db.conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 6
    h.server.close()


def test_carry_on_skips_only_the_report_that_paused_the_line(tmp_path):
    def signed_out(request):
        if request.task == "narrate":
            return AIAuthError("Sign in again.", fix="fake login")
        return clean_ai(request)

    h = harness(tmp_path, ai_default=signed_out)

    async def go():
        await h.server.start()
        await h.call("add_to_line", {"queries": [f"T{i}" for i in range(6)]})
        await h.server.wait_for_line()
        paused = _line_notes(h)[-1]
        h.ai_default = clean_ai
        await h.call("carry_on_line", {}, id_=2)
        await h.server.wait_for_line()
        return paused

    paused = run(go())
    assert paused["paused"]["code"] == "AUTH_EXPIRED" and paused["paused"]["wait_until"] is None
    skipped = next(
        i["ticker"] for i in paused["finished"] if i["run_id"] == paused["paused"]["run_id"]
    )
    assert outcomes(h) == {f"T{i}": "stopped" if f"T{i}" == skipped else "ready" for i in range(6)}
    h.server.close()


def _usage(kind: str, used: float, reset):
    return _with_usage(
        {
            "status": "allowed_warning",
            "type": kind,
            "utilization": used,
            "resets_at": int(reset.timestamp()),
        }
    )


def test_past_80_percent_no_more_reports_start_beside_those_going(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "REPORTS_IN_PARALLEL", 2)
    h = harness(
        tmp_path, delay_s=0.002, ai_default=_usage("five_hour", 0.9, NOW + timedelta(hours=1))
    )

    def window_reset():
        h.ai_default = clean_ai

    _fast_clock(h, window_reset)

    async def go():
        await h.server.start()
        await h.call("add_to_line", {"queries": [f"T{i}" for i in range(5)]})
        await _settle(h)

    run(go())
    notes = _line_notes(h)
    first = next(n for n in notes if n["paused"])
    assert first["paused"]["code"] == USAGE_HIGH and first["paused"]["used"] == 0.9
    # Only the two that were going when the tool first said so ever ran before the reset.
    held = [n for n in notes if n["paused"]]
    assert all(len(n["finished"]) + len(n["together"]) <= 2 for n in held)
    assert all(len(n["waiting"]) == 3 for n in held)
    assert outcomes(h) == {f"T{i}": "ready" for i in range(5)}
    h.server.close()


def test_a_known_reading_past_80_percent_keeps_a_second_report_from_starting(tmp_path):
    h = harness(
        tmp_path, delay_s=0.002, ai_default=_usage("seven_day", 0.85, NOW + timedelta(days=3))
    )

    async def go():
        await h.server.start()
        await h.call("add_to_line", {"queries": ["T0"]})
        await h.server.wait_for_line()
        # The next line: its first report starts, as ever, and the guard holds the rest.
        await h.call("add_to_line", {"queries": [f"T{i}" for i in range(1, 6)]}, id_=2)
        await h.server.wait_for_line()
        asked = _line_notes(h)[-1]
        await h.call("carry_on_line", {}, id_=3)
        await h.server.wait_for_line()
        return asked

    asked = run(go())
    assert asked["paused"]["code"] == USAGE_WEEK and asked["paused"]["wait_until"] is None
    assert [i["ticker"] for i in asked["finished"]] == ["T1"] and len(asked["waiting"]) == 4
    # Liam's yes holds for the week, so the rest go side by side.
    assert outcomes(h) == {f"T{i}": "ready" for i in range(1, 6)}
    h.server.close()


def test_quit_and_reopen_resumes_every_report_and_logs_each_prediction_once(tmp_path):
    first = harness(tmp_path, delay_s=0.01, log_predictions=True)
    tickers = [f"T{i}" for i in range(6)]

    async def before_quit():
        await first.server.start()
        await first.call("add_to_line", {"queries": tickers})
        conn = first.server.db.conn
        await until(
            lambda: (
                conn.execute("SELECT COUNT(*) FROM predictions").fetchone()[0] >= 2
                and len(first.server.actives) == 4
            ),
            "two predictions logged with four reports going",
        )
        await first.server.stop_reports()

    run(before_quit())
    conn = first.server.db.conn
    status = Counter(r[0] for r in conn.execute("SELECT status FROM runs"))
    assert status["interrupted"] == 4 and set(status) <= {"interrupted", "done"}
    logged = {r[0] for r in conn.execute("SELECT prediction_id FROM predictions")}
    assert len(logged) >= 2
    first.server.close()

    again = harness(tmp_path, delay_s=0.002, log_predictions=True)

    async def after_reopen():
        await again.server.start()
        line = (await again.call("get_line", {}))["result"]
        await again.call("carry_on_line", {}, id_=2)
        await again.server.wait_for_line()
        return line

    line = run(after_reopen())
    assert line["paused"]["code"] == "REOPENED" and line["together"] == []
    assert sum(1 for i in line["waiting"] if i["run_id"]) == 4  # the four come first
    assert all(i["run_id"] for i in line["waiting"][:4])
    conn = again.server.db.conn
    rows = conn.execute("SELECT cik, COUNT(*), MIN(status) FROM runs GROUP BY cik").fetchall()
    assert [tuple(r) for r in rows] == [(1000 + i, 1, "done") for i in range(6)]
    predictions = conn.execute("SELECT prediction_id, cik FROM predictions").fetchall()
    assert sorted(r[1] for r in predictions) == [1000 + i for i in range(6)]
    assert logged <= {r[0] for r in predictions}
    again.server.close()


def test_one_official_prediction_a_company_in_30_days(tmp_path):
    h = harness(tmp_path, delay_s=0.002, log_predictions=True)
    tickers = [f"T{i}" for i in range(5)]

    async def go():
        await h.server.start()
        for id_ in (1, 2):
            await h.call("add_to_line", {"queries": tickers, "existing": "full"}, id_=id_)
            await h.server.wait_for_line()

    run(go())
    conn = h.server.db.conn
    assert conn.execute("SELECT COUNT(*) FROM runs WHERE status = 'done'").fetchone()[0] == 10
    counts = conn.execute("SELECT cik, COUNT(*) FROM predictions GROUP BY cik").fetchall()
    assert [tuple(r) for r in counts] == [(1000 + i, 1) for i in range(5)]
    h.server.close()


def test_sec_requests_stay_at_8_a_second_in_all(tmp_path):
    """Four reports' own web clients, as the server builds them, asking SEC as fast as they can."""
    h = harness(tmp_path)
    sent: list[float] = []

    def answer(request: httpx.Request) -> httpx.Response:
        sent.append(time.monotonic())
        return httpx.Response(200, json={"ok": True})

    async def go():
        await h.server.start()

        async def report(n: int):
            async with HttpClient(
                h.server.rawstore,
                f"run-{n}",
                sec_user_agent="Tearsheet test test@example.com",
                sec_limiter=h.server.sec_limiter(),
                transport=httpx.MockTransport(answer),
            ) as client:
                for k in range(6):
                    await client.fetch("sec", f"https://data.sec.gov/{n}/{k}.json", kind="test")

        await asyncio.gather(*(report(n) for n in range(4)))

    run(go())
    assert len(sent) == 24 and config.SEC_REQUESTS_PER_SECOND == 8
    gaps = [b - a for a, b in zip(sent, sent[1:], strict=False)]
    assert min(gaps) > 0.9 / 8 and sent[-1] - sent[0] >= 23 / 8 * 0.98
    h.server.close()


def test_a_later_reset_from_another_report_moves_the_wait():
    line = ReportLine()
    line.add([Entry(f"T{i}", f"Company {i}", 1000 + i, True) for i in range(4)])
    a, b = line.take_next(), line.take_next()
    a.run_id, b.run_id = "run-a", "run-b"
    limit = {"how": "stopped", "code": "USAGE_LIMIT", "message": "Limit.", "resumable": True}
    line.end(a, {**limit, "reset_at": "2026-11-05T03:00:00+00:00"}, now=NOW)
    before = line.paused
    line.end(b, {**limit, "reset_at": "2026-11-05T05:00:00+00:00"}, now=NOW)
    assert line.paused is not before and line.paused.run_id == "run-a"
    assert line.paused.wait_until == "2026-11-05T05:02:00+00:00"
    # A line saved like this comes back with both to go on.
    back = ReportLine.loads(line.dumps())
    assert back.resume("run-a").ticker == "T0"
    assert [(e.ticker, e.run_id) for e in back.waiting] == [
        ("T1", "run-b"),
        ("T2", None),
        ("T3", None),
    ]


def test_a_line_saved_by_an_older_build_still_loads():
    line = ReportLine()
    line.add([Entry("T0", "Company 0", 1000, True), Entry("T1", "Company 1", 1001, True)])
    line.take_next().run_id = "run-old"
    old = json.loads(line.dumps())
    del old["together"]
    back = ReportLine.loads(json.dumps(old))
    assert [(e.ticker, e.run_id) for e in back.waiting] == [("T0", "run-old"), ("T1", None)]


def test_reports_that_cant_connect_are_written_again_in_order():
    line = ReportLine()
    line.add([Entry(f"T{i}", f"Company {i}", 1000 + i, True) for i in range(4)])
    for entry in [line.take_next(), line.take_next(), line.take_next()]:
        line.end(entry, {"how": "failed", "code": "ENGINE_ERROR", "connection": True}, now=NOW)
    assert line.paused.code == OFFLINE
    line.carry_on(NOW)
    assert [e.ticker for e in line.waiting] == ["T0", "T1", "T2", "T3"] and not line.finished
