"""The app ↔ engine protocol (design item 37, Technical Plan §2)."""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from contextlib import asynccontextmanager

import pytest

from tearsheet import ENGINE_VERSION, PROTOCOL_VERSION, config
from tearsheet.ai.client import AIClient, AIUsageLimit, ToolState
from tearsheet.protocol import ERROR_CODES, METHODS, schema
from tearsheet.server import Server
from tests.fakes.ai import FakeConnector
from tests.test_pipeline import NOW, FakeData, clean_ai


class Harness:
    def __init__(
        self,
        tmp_path,
        *,
        ai_default=clean_ai,
        data_cls=FakeData,
        delay_s: float = 0.0,
        log_predictions: bool | None = None,
    ):
        self.messages: list[dict] = []
        self.paths = config.Paths(tmp_path / "data").ensure()
        self.ai_default = ai_default

        @asynccontextmanager
        async def data_factory(run_id, conn, rawstore):
            yield data_cls()

        def ai_factory(conn, tool):
            state = ToolState(conn, "claude")
            state.record_check(version="1.0", model_ids=["fake-small"], form="full", passed=True)
            return AIClient(
                FakeConnector(default=self.ai_default, delay_s=delay_s), state, retry_wait_s=0
            )

        self.server = Server(
            self.paths,
            write=self.messages.append,
            data_factory=data_factory,
            ai_factory=ai_factory,
            now=lambda: NOW,
            log_predictions=log_predictions,
        )

    async def call(self, method: str, params: dict | None = None, *, id_: int = 1) -> dict:
        start = len(self.messages)
        await self.server.handle(
            json.dumps({"jsonrpc": "2.0", "id": id_, "method": method, "params": params or {}})
        )
        # Most replies are written before handle() returns; grade_due's comes from a task.
        for _ in range(2000):
            reply = next((m for m in self.messages[start:] if m.get("id") == id_), None)
            if reply is not None:
                return reply
            await asyncio.sleep(0.005)
        raise AssertionError(f"no reply to {method}")

    async def finish(self) -> None:
        await self.server.wait_for_job()

    def notes(self, method: str) -> list[dict]:
        return [m["params"] for m in self.messages if m.get("method") == method]


def run(coro):
    return asyncio.run(coro)


def test_hello_comes_first(tmp_path):
    h = Harness(tmp_path)
    run(h.server.start())
    first = h.messages[0]
    assert first["method"] == "hello" and "id" not in first
    assert first["params"]["engine_version"] == ENGINE_VERSION
    assert first["params"]["protocol_version"] == PROTOCOL_VERSION
    assert len(first["params"]["methodology_hash"]) == 64
    h.server.close()


def test_run_report_then_report_ready_and_get_report(tmp_path):
    h = Harness(tmp_path)

    async def go():
        await h.server.start()
        started = await h.call("run_report", {"query": "T0"})
        await h.finish()
        ready = h.notes("report_ready")
        got = await h.call("get_report", {"report_id": ready[0]["report_id"]}, id_=2)
        listed = await h.call("list_reports", {}, id_=3)
        return started, ready, got, listed

    started, ready, got, listed = run(go())
    assert started["result"]["run_id"].startswith("run-")
    assert ready[0]["run_id"] == started["result"]["run_id"]
    progress = h.notes("progress")
    assert {p["state"] for p in progress} >= {"started", "done"}
    assert progress[0]["step"] == 1 and progress[0]["step_name"] == "resolve"
    html = got["result"]["html"]
    assert "tearsheet://flag/" in html  # app mode
    assert got["result"]["ticker"] == "T0"
    assert listed["result"][0]["report_id"] == ready[0]["report_id"]
    assert listed["result"][0]["rating"] in ("Buy", "Hold", "Sell")
    h.server.close()


def test_one_job_at_a_time(tmp_path):
    h = Harness(tmp_path, delay_s=0.05)  # slow enough that the first run is still going

    async def go():
        await h.server.start()
        await h.call("run_report", {"query": "T0"})
        second = await h.call("run_report", {"query": "T1"}, id_=2)
        await h.finish()
        return second

    second = run(go())
    assert second["error"]["code"] == -32000
    assert second["error"]["data"]["code"] == "RUN_IN_PROGRESS"
    h.server.close()


def test_a_company_outside_the_index_is_not_covered(tmp_path):
    h = Harness(tmp_path)

    async def go():
        await h.server.start()
        return await h.call("run_report", {"query": "Zzzz Widgets"})

    reply = run(go())
    assert reply["error"]["data"]["code"] == "NOT_COVERED"
    h.server.close()


def test_a_usage_limit_sends_run_failed_with_the_reset_time(tmp_path):
    def limited(request):
        if request.task == "narrate":
            return AIUsageLimit(
                "You've hit your limit. Resets 3am", reset_at="2026-11-06T03:00:00-05:00"
            )
        return clean_ai(request)

    h = Harness(tmp_path, ai_default=limited)

    async def go():
        await h.server.start()
        await h.call("run_report", {"query": "T0"})
        await h.finish()

    run(go())
    failed = h.notes("run_failed")
    assert (
        failed
        and failed[0]["code"] == "USAGE_LIMIT"
        and failed[0]["reset_at"].startswith("2026-11-06")
    )
    assert h.notes("report_ready")  # the partial report is still saved
    h.server.close()


def test_flag_reread_settings_and_keys(tmp_path, monkeypatch):
    h = Harness(tmp_path)

    async def go():
        await h.server.start()
        await h.call("run_report", {"query": "T0"})
        await h.finish()
        report_id = h.notes("report_ready")[0]["report_id"]
        claim = h.server.db.conn.execute(
            "SELECT claim_id FROM claims WHERE removed = 0 AND report_id = ? LIMIT 1", (report_id,)
        ).fetchone()[0]
        flagged = await h.call("flag_claim", {"claim_id": claim, "note": "looks off"}, id_=2)
        reread = await h.call("reread_filing", {"accession": "0001-26-000001"}, id_=3)
        key = await h.call("set_key", {"service": "fred", "key": "abc123secret"}, id_=4)
        setting = await h.call("set_setting", {"key": "goal1_round", "value": "2"}, id_=5)
        bad = await h.call("set_setting", {"key": "massive_calls_per_minute", "value": "9"}, id_=6)
        settings = await h.call("get_settings", {}, id_=7)
        return flagged, reread, key, setting, bad, settings

    flagged, reread, key, setting, bad, settings = run(go())
    assert flagged["result"]["review_id"].startswith("rev-")
    assert reread["result"]["deleted"] > 0
    assert key["result"] == {"ok": True}
    assert config.get_key("fred") == "abc123secret"
    assert all("abc123secret" not in json.dumps(m) for m in h.messages)
    assert setting["result"] == {"ok": True}
    assert bad["error"]["code"] == -32602
    s = settings["result"]
    assert s["keys"]["fred"] == "set" and s["keys"]["massive"] == "missing"
    assert s["raw_cap"] > 0 and "backup_in_icloud" in s and s["services"]
    from tearsheet.protocol import SettingsResult

    SettingsResult.model_validate(s)
    assert set(s["lockdown"]) <= {"claude", "codex"}
    h.server.close()


def test_unknown_methods_and_bad_requests(tmp_path):
    h = Harness(tmp_path)

    async def go():
        await h.server.start()
        await h.server.handle("not json")
        await h.call("no_such_method", {}, id_=2)
        await h.call("get_report", {"report_id": 5, "extra": 1}, id_=3)
        await h.call("get_report", {"report_id": "rep-none"}, id_=4)

    run(go())
    errors = {m.get("id"): m["error"]["code"] for m in h.messages if "error" in m}
    assert errors == {None: -32700, 2: -32601, 3: -32602, 4: -32000}
    h.server.close()


def test_a_method_that_isnt_a_name_is_a_bad_request_not_a_crash(tmp_path):
    h = Harness(tmp_path)

    async def go():
        await h.server.start()
        await h.server.handle(json.dumps({"jsonrpc": "2.0", "id": 7, "method": ["x"]}))
        await h.server.handle(json.dumps({"jsonrpc": "2.0", "id": 8, "method": {"a": 1}}))

    run(go())
    errors = {m.get("id"): m["error"]["code"] for m in h.messages if "error" in m}
    assert errors == {7: -32600, 8: -32600}
    h.server.close()


def test_stored_data_the_engine_cant_read_is_logged_not_called_bad_parameters(tmp_path, caplog):
    h = Harness(tmp_path)

    async def broken(params):
        json.loads("{bad")

    h.server.m_get_line = broken  # type: ignore[method-assign]

    async def go():
        await h.server.start()
        return await h.call("get_line", {}, id_=9)

    with caplog.at_level("ERROR"):
        reply = run(go())
    assert reply["error"]["code"] == -32000
    assert reply["error"]["data"]["code"] == "ENGINE_ERROR"
    assert "Expecting property name" not in reply["error"]["message"]
    assert "request get_line failed" in caplog.text
    h.server.close()


def test_every_method_and_error_code_is_declared():
    assert set(METHODS) >= {
        "run_report",
        "cancel",
        "resume",
        "get_report",
        "list_reports",
        "list_predictions",
        "flag_claim",
        "reread_filing",
        "set_key",
        "get_settings",
        "set_setting",
        "grade_due",
    }
    assert set(ERROR_CODES) == {
        "NOT_COVERED",
        "RUN_IN_PROGRESS",
        "NO_TOOL",
        "NOT_RESUMABLE",
        "USAGE_LIMIT",
        "AUTH_EXPIRED",
        "LOCKDOWN_FAILED",
        "AI_UNAVAILABLE",
        "BUDGET_EXHAUSTED",
        "SEC_BLOCKED",
        "NO_REPORT",
        "TAKE_IN_PROGRESS",
        "ASK_IN_PROGRESS",
        "KEY_MALFORMED",
        "KEY_CANCELLED",
        "KEY_NOT_SAVED",
        "KEY_LOST",
        "ENGINE_ERROR",
    }
    s = schema()
    assert "Hello" in s["$defs"] and "RunReportParams" in s["$defs"]


WATCH_METHODS = {
    "get_watchlist",
    "watch_counts",
    "watch_events",
    "watch_prices",
    "create_watchlist",
    "rename_watchlist",
    "order_watchlists",
    "delete_watchlist",
    "restore_watchlist",
    "erase_watchlist",
    "add_to_watchlist",
    "remove_from_watchlist",
    "restore_watch_items",
    "order_watchlist",
    "set_watch_note",
    "set_watch_alerts",
    "mark_watch_seen",
}


def test_the_watchlist_methods_are_declared_and_handled_with_no_new_error_codes():
    assert WATCH_METHODS <= set(METHODS)
    assert all(callable(getattr(Server, f"m_{name}", None)) for name in WATCH_METHODS)
    # 7 brought the watchlist; 8 added export_all.
    assert PROTOCOL_VERSION >= 7
    # Refusals are INVALID_PARAMS with a sentence; the codes stay as they were.
    assert "WATCH" not in " ".join(ERROR_CODES)
    s = schema()
    assert {"WatchPage", "WatchRow", "WatchChanged", "WatchReason"} <= set(s["$defs"])


def test_serve_writes_only_protocol_messages_to_standard_output(tmp_path):
    lines = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "list_reports", "params": {}}) + "\n"
    # Its own temp folder, so the start-up sweep never looks at the Mac's.
    (tmp_path / "tmp").mkdir(exist_ok=True)
    out = subprocess.run(
        [sys.executable, "-m", "tearsheet.cli", "--data-dir", str(tmp_path / "d"), "serve"],
        input=lines,
        capture_output=True,
        text=True,
        timeout=60,
        env={**os.environ, "TMPDIR": str(tmp_path / "tmp")},
    )
    messages = [json.loads(line) for line in out.stdout.splitlines()]
    assert messages[0]["method"] == "hello"
    assert messages[1] == {"jsonrpc": "2.0", "id": 1, "result": []}
    assert all(m.get("jsonrpc") == "2.0" for m in messages)


@pytest.mark.parametrize("state", ["started", "done", "skipped", "retrying", "failed"])
def test_progress_states(state):
    from tearsheet.protocol import Progress

    assert Progress(run_id="r", step=1, step_name="resolve", state=state).state == state


def test_grade_due_with_no_predictions(tmp_path):
    h = Harness(tmp_path)

    async def go():
        await h.server.start()
        return await h.call("grade_due", {})

    reply = run(go())
    assert reply["result"] == {"graded": 0, "note": "No predictions are logged yet."}
    h.server.close()


def test_the_log_lists_each_grade_with_its_hit(tmp_path):
    from tearsheet.protocol import PredictionSummary
    from tests.test_db import insert_prediction

    h = Harness(tmp_path)

    async def go():
        await h.server.start()
        conn = h.server.db.conn
        with conn:
            insert_prediction(conn, prediction_id="p1", run_id="r1")
            conn.execute(
                "INSERT INTO grades VALUES ('p1', 3, '2026-04-01T00:00:00+00:00', 1, 100.0, ?)",
                (
                    json.dumps(
                        {
                            "hit": True,
                            "excess": 0.04,
                            "company_return": 0.07,
                            "end_date": "2026-03-31",
                            "range": {"inside": False},
                        }
                    ),
                ),
            )
        return await h.call("list_predictions", {})

    reply = run(go())
    [row] = reply["result"]
    PredictionSummary.model_validate(row)
    assert row["grades"] == [
        {
            "horizon_months": 3,
            "graded_at": "2026-04-01T00:00:00+00:00",
            "grading_version": 1,
            "start_price": 100.0,
            "hit": True,
            "excess": 0.04,
            "company_return": 0.07,
            "end_date": "2026-03-31",
            "inside_range": False,
        }
    ]
    h.server.close()


def test_settings_show_each_tools_lock_down_state(tmp_path):
    from tearsheet.ai.client import ToolState

    h = Harness(tmp_path)

    async def go():
        await h.server.start()
        conn = h.server.db.conn
        ToolState(conn, "claude").record_check(
            version="2.1.0", model_ids=["m"], form="full", passed=True
        )
        ToolState(conn, "codex").record_check(
            version="codex-cli 0.165.0", model_ids=[], form="full", passed=False
        )
        return await h.call("get_settings", {})

    lockdown = run(go())["result"]["lockdown"]
    assert lockdown["claude"]["passed"] is True and lockdown["claude"]["version"] == "2.1.0"
    assert lockdown["codex"]["passed"] is False
    assert lockdown["codex"]["blocked_reason"] == "lockdown_failed"
    h.server.close()


def test_author_tools_are_off_until_the_setting_is_on(tmp_path):
    """The Goal 1 round and the Alpha Vantage row are only for Tearsheet's author
    (launch-readiness S3): get_settings reports the author_tools setting, off by default."""
    from tearsheet import config as cfg

    h = Harness(tmp_path)

    async def go():
        await h.server.start()
        before = (await h.call("get_settings", {}))["result"]["author_tools"]
        cfg.Settings(h.server.db.conn).set("author_tools", "on")
        return before, (await h.call("get_settings", {}, id_=2))["result"]["author_tools"]

    assert run(go()) == (False, True)
    with pytest.raises(ValueError):
        cfg.Settings(h.server.db.conn).set("author_tools", "yes")
    h.server.close()


def test_a_report_from_the_app_logs_its_prediction_for_the_log_screen(tmp_path, monkeypatch):
    from tearsheet import config as cfg
    from tests.test_pipeline import WithFilingList

    h = Harness(tmp_path, data_cls=WithFilingList, log_predictions=True)
    monkeypatch.setattr(cfg, "home_folder", lambda: tmp_path)

    async def go():
        await h.server.start()
        cfg.Settings(h.server.db.conn).set("backup_dir", str(tmp_path / "backups"))
        await h.call("run_report", {"query": "T0"})
        await h.finish()
        return await h.call("list_predictions", {}, id_=2)

    listed = run(go())["result"]
    assert len(listed) == 1 and listed[0]["ticker"] == "T0" and listed[0]["grades"] == []
    assert list((tmp_path / "backups").glob("tearsheet-*.sqlite"))
    h.server.close()


def test_the_app_with_injected_test_data_logs_nothing(tmp_path):
    h = Harness(tmp_path)

    async def go():
        await h.server.start()
        await h.call("run_report", {"query": "T0"})
        await h.finish()
        return await h.call("list_predictions", {}, id_=2)

    assert run(go())["result"] == []
    h.server.close()


def test_the_safety_checks_stop_and_progress_and_the_test_copy_code():
    """First-run design item 17."""
    from pydantic import ValidationError

    from tearsheet.protocol import (
        ALL_MODELS,
        CancelSafetyCheckResult,
        NoParams,
        RunFailedNote,
        SafetyRunning,
        SettingsResult,
    )

    assert METHODS["cancel_safety_check"] is NoParams
    assert CancelSafetyCheckResult(stopping=True).stopping is True
    running = SafetyRunning(tool="codex", n=3, total=25, started_at="2026-11-08T20:00:00+00:00")
    assert running.model_dump() == {
        "tool": "codex",
        "n": 3,
        "total": 25,
        "started_at": "2026-11-08T20:00:00+00:00",
    }
    with pytest.raises(ValidationError):
        SafetyRunning(tool="other", n=0, total=25, started_at="x")
    assert {CancelSafetyCheckResult, SafetyRunning} <= set(ALL_MODELS)
    defs = schema()["$defs"]
    assert "CancelSafetyCheckResult" in defs and "SafetyRunning" in defs
    note = RunFailedNote(run_id="r", step=None, message="Reports are off.", code="TEST_COPY")
    assert note.code == "TEST_COPY"
    # Raised to 4 for these messages, and to 5 for the big line's (batch.py).
    assert PROTOCOL_VERSION >= 4
    assert schema()["description"] == f"App-engine protocol, version {PROTOCOL_VERSION}."
    # Settings from an engine before the field (and the app's fixtures) still parse.
    old = {
        "keys": {"massive": "set"},
        "rejected_keys": [],
        "raw_bytes": 0,
        "raw_cap": 5.0,
        "backup_dir": "/b",
        "backup_in_icloud": False,
        "primary_tool": None,
        "sec_contact_email": None,
        "goal1_round": 1,
        "setup_done": False,
        "fred_skipped": False,
        "services": [],
        "price_download": {"state": "no_key", "companies_ready": 0, "companies": 500},
    }
    assert SettingsResult.model_validate(old).safety_running is None
    with_check = SettingsResult.model_validate({**old, "safety_running": running.model_dump()})
    assert with_check.safety_running == running


def test_the_dig_deeper_methods_are_declared_and_handled():
    from tearsheet.protocol import DigPage, DigSnapshot

    assert {"get_dig_deeper", "refresh_dig_deeper"} <= set(METHODS)
    assert callable(getattr(Server, "m_get_dig_deeper", None))
    assert callable(getattr(Server, "m_refresh_dig_deeper", None))
    # 9 brought Dig deeper.
    assert PROTOCOL_VERSION >= 9
    assert {"DigPage", "DigSnapshot", "DigNewsItem"} <= set(schema()["$defs"])
    # Every field is always sent, so the app's types have no optional fields.
    for model in (DigPage, DigSnapshot):
        assert set(model.model_json_schema()["required"]) == set(model.model_fields)


def test_the_dig_take_methods_and_notes_are_declared_and_handled():
    from tearsheet.protocol import DigTake, TakeDone, TakeList, TakeParams, TakeProgress

    assert {"write_take", "cancel_take", "list_takes"} <= set(METHODS)
    assert METHODS["write_take"] is TakeParams
    for name in ("write_take", "cancel_take", "list_takes"):
        assert callable(getattr(Server, f"m_{name}", None))
    # 10 brought the AI take.
    assert PROTOCOL_VERSION >= 10
    assert {"DigTake", "TakeList", "TakeStarted", "TakeProgress", "TakeDone"} <= set(
        schema()["$defs"]
    )
    # Every field is always sent, so the app's types have no optional fields.
    for model in (DigTake, TakeList, TakeProgress, TakeDone):
        for name, info in model.model_fields.items():
            assert info.is_required(), f"{model.__name__}.{name}"
    assert TakeParams.model_validate({"cik": 1}).tool is None


def test_the_take_line_methods_and_note_are_declared_and_handled():
    from tearsheet.protocol import LineSkip, TakeLineParams, WatchRow

    names = {
        "start_take_line",
        "get_take_line",
        "carry_on_take_line",
        "clear_take_line",
        "remove_from_take_line",
    }
    assert names <= set(METHODS)
    assert METHODS["start_take_line"] is TakeLineParams
    for name in names:
        assert callable(getattr(Server, f"m_{name}", None))
    # 11 brought the take line.
    assert PROTOCOL_VERSION >= 11
    assert "no_report" in LineSkip.model_json_schema()["properties"]["kind"]["enum"]
    assert {"take_at", "take_queued"} <= set(WatchRow.model_fields)


def test_protocol_12_says_when_a_snapshot_is_from_an_earlier_report():
    from tearsheet.protocol import DigPage

    # 12: a Dig deeper page says its newest snapshot was built from an earlier report.
    assert PROTOCOL_VERSION >= 12
    assert DigPage.model_fields["report_changed"].is_required()


def test_protocol_version_is_13():
    from tearsheet.protocol import (
        ALL_MODELS,
        LineItem,
        PlanProgress,
        QueriesParams,
        ReportSummary,
        SectionStatus,
        Updated,
    )
    from tearsheet.server import OFF_LOOP

    # 13: the line plans and writes updated versions (a section refresh), and the report list
    # says how much of an update was rewritten.
    assert PROTOCOL_VERSION >= 13
    asked = QueriesParams.model_validate({"queries": ["T0"]})
    assert (asked.existing, asked.sections) == ("full", None)
    one = QueriesParams.model_validate(
        {"queries": ["T0"], "existing": "update", "sections": ["news", "risks"]}
    )
    assert one.sections == ["news", "risks"]
    with pytest.raises(ValueError):
        QueriesParams.model_validate({"queries": ["T0"], "sections": ["prices"]})
    item = LineItem(ticker="T0", name="Company 0", official=True)
    assert (item.kind, item.sections, item.statuses, item.calls, item.calls_max) == (
        "full",
        None,
        None,
        None,
        None,
    )
    assert set(SectionStatus.model_fields) == {
        "key",
        "title",
        "written_at",
        "out_of_date",
        "why",
        "from_report_id",
        "calls",
    }
    assert set(Updated.model_fields) == {"rewritten", "sections"}
    assert ReportSummary.model_fields["updated"].default is None
    assert set(PlanProgress.model_fields) == {"done", "total"}
    assert {SectionStatus, Updated, PlanProgress} <= set(ALL_MODELS)
    # The plan checks ask SEC for each company's filing list: off the request loop.
    assert {"plan_line", "add_to_line"} <= OFF_LOOP
    # Their own TypeScript names, apart from the plan's `sections` list (R17).
    defs = schema()["$defs"]
    assert defs["Updated"]["properties"]["sections"]["title"] == "SectionCount"
    assert defs["LineItem"]["properties"]["sections"]["title"] == "LineSections"
    assert defs["LineItem"]["properties"]["kind"]["title"] == "LineKind"


def test_protocol_14_answers_the_logs_totals(tmp_path):
    from tearsheet.protocol import LogTotals
    from tearsheet.server import OFF_LOOP
    from tests.test_grading import log_batch, log_prediction

    assert PROTOCOL_VERSION >= 14
    # Worked out off the request loop, so the engine keeps answering meanwhile.
    assert "get_log_totals" in OFF_LOOP
    h = Harness(tmp_path)

    async def go():
        await h.server.start()
        empty = await h.call("get_log_totals")
        log_batch(h.server.db, buys=(30, -0.10), sells=(30, 0.10))
        log_prediction(h.server.db, "new", 1, "2026-01-08T15:00:00+00:00")
        return empty["result"], (await h.call("get_log_totals", id_=2))["result"]

    empty, full = run(go())
    assert empty == {
        "label": "Too early to tell",
        "why": "No prediction has been logged yet.",
        "batches": [],
    }
    answer = LogTotals.model_validate(full)
    assert answer.label == "Does not work"
    new, old = answer.batches
    assert (new.result, new.half_year, new.start_date) == (
        "Pending",
        "January to June 2026",
        "2026-01-08",
    )
    assert [(s.months, s.graded) for s in new.spans] == [(3, 0), (6, 0), (12, 0)]
    assert new.spans[2].hit_rate is None and new.spans[2].random_ratings is None
    assert (old.result, old.predictions, old.buys, old.sells, old.left_out) == (
        "Fails",
        90,
        30,
        30,
        0,
    )
    twelve = old.spans[2]
    assert twelve.graded == 90
    assert twelve.buys_vs_peers.value == pytest.approx(-0.10)
    assert twelve.sells_vs_peers.value == pytest.approx(0.10)
    assert twelve.buys_minus_sells.high < 0
    assert twelve.buys_vs_fund.value == pytest.approx(-0.05)
    assert twelve.hit_rate.low <= twelve.hit_rate.value <= twelve.hit_rate.high
    assert twelve.range_aim == 0.8
    assert twelve.range_coverage is None and twelve.range_in_band is None
    h.server.close()


def test_the_log_says_which_prediction_was_left_out(tmp_path):
    from datetime import date

    from tests.test_grading import log_prediction, with_no_price_after

    h = Harness(tmp_path)

    async def go():
        await h.server.start()
        with_no_price_after(h.server.db, market_until=date(2026, 3, 31))
        log_prediction(h.server.db, "waiting", 1, "2026-01-08T15:00:00+00:00")
        return await h.call("list_predictions")

    listed = {r["prediction_id"]: r["left_out"] for r in run(go())["result"]}
    assert listed == {"gone": True, "waiting": False}
    h.server.close()


def test_a_prediction_is_not_left_out_unless_the_engine_says_so():
    from tearsheet.protocol import PredictionSummary

    row = PredictionSummary(
        prediction_id="p",
        cik=1,
        ticker="T1",
        run_at="2026-11-05T02:00:00+00:00",
        rating="Hold",
        bear=None,
        base=None,
        bull=None,
        grades=[],
    )
    assert row.left_out is False


def test_the_analyst_source_setting_and_the_side_views_own_model(tmp_path):
    from tearsheet.protocol import ALL_MODELS, AnalystsView, ReportAnalysts, SettingsResult

    # 15: the source of analyst ratings is chosen in Settings, and the side view can say "off".
    assert PROTOCOL_VERSION >= 15
    h = Harness(tmp_path)

    async def go():
        before = await h.call("get_settings", {}, id_=1)
        good = await h.call("set_setting", {"key": "analyst_source", "value": "helper"}, id_=2)
        bad = await h.call("set_setting", {"key": "analyst_source", "value": "someone"}, id_=3)
        return before, good, bad, await h.call("get_settings", {}, id_=4)

    before, good, bad, after = run(go())
    assert before["result"]["analyst_source"] == "off"
    assert good["result"] == {"ok": True}
    assert "error" in bad and "helper" in bad["error"]["message"]
    assert after["result"]["analyst_source"] == "helper"
    assert SettingsResult.model_fields["analyst_source"].default == "off"
    h.server.close()

    assert AnalystsView in ALL_MODELS and "AnalystsView" in schema()["$defs"]
    assert set(ReportAnalysts.model_fields) <= set(AnalystsView.model_fields)
    empty = dict.fromkeys(ReportAnalysts.model_fields)
    said = {"report_id": "r", "ticker": "T0", "state": "off", "note": "Off.", "stale": []}
    off = {**empty, **said, "asof": "2026-11-06", "asof_text": "6 Nov 2026", "rebuilt": False}
    massive = {"source": "helper", "summary": None, "summary_notes": [], "changes_line": None}
    assert AnalystsView.model_validate({**off, **massive}).state == "off"
    with pytest.raises(ValueError):  # Dig deeper's stored model is as it was
        ReportAnalysts.model_validate(off)


def test_the_side_view_carries_massives_summary_in_fields_of_its_own(tmp_path):
    from tearsheet.protocol import (
        ALL_MODELS,
        AnalystSummaryRow,
        AnalystsView,
        ReportAnalysts,
        SettingsResult,
    )

    # 16: Massive's analyst add-on is a source, and its figures travel in a summary.
    assert PROTOCOL_VERSION >= 16
    h = Harness(tmp_path)

    async def go():
        await h.call("set_setting", {"key": "analyst_source", "value": "massive"}, id_=1)
        return await h.call("get_settings", {}, id_=2)

    settings = SettingsResult.model_validate(run(go())["result"])
    assert settings.analyst_source == "massive"
    h.server.close()

    added = {"source", "summary", "summary_notes", "changes_line"}
    assert set(AnalystsView.model_fields) - set(ReportAnalysts.model_fields) == added
    assert all(AnalystsView.model_fields[name].is_required() for name in added)
    assert set(AnalystSummaryRow.model_fields) == {"label", "text", "readout"}
    assert AnalystSummaryRow in ALL_MODELS and "AnalystSummaryRow" in schema()["$defs"]
