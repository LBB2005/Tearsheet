"""The line plans and writes updated versions (a section refresh), through the engine: protocol
13's plan checks, its update entries and the report list's count of rewritten sections. Every
run here uses the fake data and the fake AI tool; nothing is fetched live."""

from __future__ import annotations

import asyncio
import json
from datetime import date, timedelta

import pytest

from tearsheet import config
from tearsheet.data import membership
from tearsheet.section_refresh import REPORT_ORDER, SourceDoc
from tests.test_batch import _line_notes, fake_holdings
from tests.test_pipeline import NOW
from tests.test_protocol import Harness, run
from tests.test_section_refresh import FULL, Base, current_prompts, run_base, seed_report


@pytest.fixture(autouse=True)
def fake_list(monkeypatch):
    """The look-up list is the fake companies', as the fake data's step 1 sees them."""
    monkeypatch.setattr(membership, "load_bundled", fake_holdings)


class CountedBase(Base):
    """Base data that counts its SEC filing-list checks. While `gate` is set and not yet open,
    each check waits for it, as a slow SEC would."""

    asked: list[int] = []
    gate: asyncio.Event | None = None

    async def current_sources(self, cik, **kwargs):
        CountedBase.asked.append(cik)
        if CountedBase.gate is not None:
            await CountedBase.gate.wait()
        return await super().current_sources(cik, **kwargs)


def refresh_server(tmp_path, *, base_age_days: int = 21) -> tuple[Harness, str]:
    """A Server on Base data with the fake AI tool, and one stored base report on T0 written
    `base_age_days` before the server's day. Gives the harness and the base's report ID."""
    CountedBase.asked, CountedBase.gate = [], None
    h = Harness(tmp_path, data_cls=CountedBase)
    # As the section-refresh tests' database has it.
    config.Settings(h.server.db.conn).set("news_articles", "on")
    base = run_base(h.server.db, tmp_path, age_days=base_age_days)
    return h, base.report_id


def plan_line(h: Harness, params: dict) -> dict:
    async def go():
        await h.server.start()
        return await h.call("plan_line", params)

    return run(go())["result"]


async def reply_to(h: Harness, id_: int) -> dict:
    for _ in range(2000):
        reply = next((m for m in h.messages if m.get("id") == id_), None)
        if reply is not None:
            return reply
        await asyncio.sleep(0.005)
    raise AssertionError(f"no reply to request {id_}")


def test_plan_line_says_what_an_update_would_rewrite(tmp_path):
    server, base_id = refresh_server(tmp_path, base_age_days=21)
    plan = plan_line(server, {"queries": ["T0"], "existing": "update"})
    item = plan["items"][0]
    assert item["kind"] == "update" and [
        s["key"] for s in item["statuses"] if s["out_of_date"]
    ] == ["news"]
    assert item["calls"] <= item["calls_max"]
    statuses = {s["key"]: s for s in item["statuses"]}
    assert list(statuses) == [k.value for k in REPORT_ORDER]
    news = statuses["news"]
    assert (news["title"], news["why"], news["from_report_id"]) == (
        "News and views",
        "21 days old",
        base_id,
    )
    assert news["written_at"] == (NOW - timedelta(days=21)).isoformat()
    assert statuses["business"]["why"] == "No new 10-K"
    # Auto: the entry rewrites whatever is out of date when its turn comes.
    assert item["sections"] is None
    assert item["calls"] == news["calls"]
    # Up to: a skeptic check and a rewrite for each carried section, if the rating changes.
    assert item["calls_max"] == item["calls"] + sum(
        1 + s["calls"] for key, s in statuses.items() if key != "news"
    )
    assert plan["line"]["waiting"] == []  # planning changes nothing
    assert CountedBase.asked == [1000]  # one filing-list check, for the company with a report
    server.server.close()


def test_a_company_without_a_report_is_a_full_entry_even_when_updating(tmp_path):
    h, base_id = refresh_server(tmp_path)
    conn = h.server.db.conn

    async def go():
        await h.server.start()
        # Ticks are only for one company: with two, each entry rewrites what is out of date.
        both = await h.call(
            "plan_line", {"queries": ["T0", "T1"], "existing": "update", "sections": ["news"]}
        )
        asked = list(CountedBase.asked)
        # Full reports, the default, ask SEC nothing at plan time.
        full = await h.call("plan_line", {"queries": ["T0", "T1"]}, id_=2)
        asked_for_full = CountedBase.asked[len(asked) :]
        # A company whose only report is hidden has nothing visible to update.
        with conn:
            conn.execute(
                "INSERT INTO hidden_reports (report_id, hidden_at) VALUES (?, ?)",
                (base_id, NOW.isoformat()),
            )
        hidden = await h.call("plan_line", {"queries": ["T0"], "existing": "update"}, id_=3)
        return both["result"], asked, full["result"], asked_for_full, hidden["result"]

    both, asked, full, asked_for_full, hidden = run(go())
    entries = {i["ticker"]: i for i in both["items"]}
    assert (entries["T0"]["kind"], entries["T0"]["sections"]) == ("update", None)
    t1 = entries["T1"]
    assert (t1["kind"], t1["sections"], t1["statuses"], t1["calls"], t1["calls_max"]) == (
        "full",
        None,
        None,
        None,
        None,
    )
    assert asked == [1000]  # T1 has no report: nothing to ask SEC about
    assert [i["kind"] for i in full["items"]] == ["full", "full"]
    assert asked_for_full == []
    assert hidden["items"][0]["kind"] == "full"
    h.server.close()


def _update_through_the_line(h: Harness) -> tuple[dict, dict, list]:
    async def go():
        await h.server.start()
        added = await h.call(
            "add_to_line", {"queries": ["T0"], "existing": "update", "sections": ["news"]}
        )
        await h.server.wait_for_line()
        listed = await h.call("list_reports", {}, id_=2)
        return added, listed

    added, listed = run(go())
    return added["result"], _line_notes(h)[-1], listed["result"]


def test_the_line_writes_an_updated_version(tmp_path):
    h, base_id = refresh_server(tmp_path)
    added, line, _ = _update_through_the_line(h)
    item = added["items"][0]
    assert (item["kind"], item["sections"]) == ("update", ["news"])
    assert item["calls"] == {s["key"]: s for s in item["statuses"]}["news"]["calls"]
    finished = line["finished"]
    assert [(i["ticker"], i["outcome"], i["kind"], i["sections"]) for i in finished] == [
        ("T0", "ready", "update", ["news"])
    ]
    conn = h.server.db.conn
    run_id, report_id = finished[0]["run_id"], finished[0]["report_id"]
    assert (
        conn.execute("SELECT updates_report_id FROM runs WHERE run_id = ?", (run_id,)).fetchone()[0]
        == base_id
    )
    origins = dict(
        conn.execute(
            "SELECT key, status FROM section_origins WHERE report_id = ?", (report_id,)
        ).fetchall()
    )
    assert origins == {
        "business": "carried",
        "risks": "carried",
        "results": "carried",
        "news": "rewritten",
        "trends": "carried",
        "watch": "carried",
    }
    # Exactly the ticks, confirmed when the entry was added to the line.
    plan = json.loads(
        conn.execute(
            "SELECT json FROM step_outputs WHERE run_id = ? AND step = 'update'", (run_id,)
        ).fetchone()[0]
    )
    assert (plan["ticked"], plan["confirmed_at"]) == (["news"], NOW.isoformat())
    h.server.close()


def test_list_reports_says_how_much_of_an_update_was_rewritten(tmp_path):
    h, base_id = refresh_server(tmp_path)
    _, line, listed = _update_through_the_line(h)
    by_id = {r["report_id"]: r for r in listed}
    assert by_id[line["finished"][0]["report_id"]]["updated"] == {"rewritten": 1, "sections": 6}
    assert by_id[base_id]["updated"] is None  # a full report
    h.server.close()


class FilingLists:
    """SEC's filing lists and nothing else: any other ask (a filing, prices, company facts)
    fails the test. The first check waits for `gate`, as a slow SEC would."""

    asked: list[int] = []
    gate: asyncio.Event | None = None

    async def current_sources(self, cik, *, today, trend_peers, predecessors=None):
        FilingLists.asked.append(cik)
        if FilingLists.gate is not None:
            await FilingLists.gate.wait()
        return {
            "10-K": SourceDoc("K1", date(2026, 2, 15)),
            "10-Q": SourceDoc("Q1", date(2026, 10, 30)),
        }

    def __getattr__(self, name):
        raise AssertionError(f"the plan check asked for {name}")


def test_plan_line_answers_off_the_loop_and_sends_progress(tmp_path):
    FilingLists.asked, FilingLists.gate = [], None
    h = Harness(tmp_path, data_cls=FilingLists)

    def no_ai(conn, tool):
        raise AssertionError("the plan check made an AI call")

    h.server.ai_factory = no_ai
    for i in range(12):
        seed_report(
            h.server.db.conn,
            cik=1000 + i,
            created_at=NOW - timedelta(days=10),
            filings=["K1", "Q1"],
            sections=FULL,
            prompts=current_prompts(),
            name=f"c{i:02d}",
        )
    queries = [f"T{i}" for i in range(12)]

    async def go():
        FilingLists.gate = asyncio.Event()
        await h.server.start()
        for id_, params in ((1, {"queries": queries}), (2, {"queries": ["T0"]})):
            await h.server.handle(
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": id_,
                        "method": "plan_line",
                        "params": {**params, "existing": "update"},
                    }
                )
            )
        await asyncio.sleep(0.02)
        waiting = [m for m in h.messages if m.get("id") in (1, 2)]
        line = await h.call("get_line", {}, id_=3)  # answered while SEC is slow
        FilingLists.gate.set()
        return waiting, line, await reply_to(h, 1), await reply_to(h, 2)

    waiting, line, first, second = run(go())
    assert waiting == [] and line["result"]["waiting"] == []
    assert [i["kind"] for i in first["result"]["items"]] == ["update"] * 12
    assert [i["kind"] for i in second["result"]["items"]] == ["update"]
    # One plan check at a time: the second began once the first had asked about all twelve.
    assert FilingLists.asked == [*range(1000, 1012), 1000]
    assert h.notes("plan_progress") == [
        {"done": 10, "total": 12},
        {"done": 12, "total": 12},
        {"done": 1, "total": 1},
    ]
    h.server.close()


async def _add_held_by_sec(h: Harness, queries: list[str], meanwhile) -> dict:
    """An update add_to_line whose SEC check waits until `meanwhile` (a request) has been
    answered. Gives the add's reply."""
    CountedBase.gate = asyncio.Event()
    await h.server.start()
    await h.server.handle(
        json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "add_to_line",
                "params": {"queries": queries, "existing": "update"},
            }
        )
    )
    await asyncio.sleep(0.02)
    assert not [m for m in h.messages if m.get("id") == 1], "the add didn't wait for SEC"
    await meanwhile()
    CountedBase.gate.set()
    added = await reply_to(h, 1)
    await h.server.wait_for_line()
    return added


def test_a_cancel_all_during_an_adds_sec_check_adds_nothing(tmp_path):
    from tearsheet import wording

    h, _ = refresh_server(tmp_path)

    async def go():
        async def cancel_all():
            await h.call("clear_line", {}, id_=2)

        return await _add_held_by_sec(h, ["T0", "T1"], cancel_all)

    added = run(go())
    assert added["error"]["message"] == wording.LINE_CLEARED_WHILE_CHECKING
    line = h.server.line
    assert line.waiting == [] and line.writing is None and line.finished == []
    # No report started: the base is still the only run.
    assert h.notes("report_ready") == []
    assert h.server.db.conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 1
    h.server.close()


def test_a_company_taken_out_during_an_adds_sec_check_stays_out(tmp_path):
    h, _ = refresh_server(tmp_path)

    async def go():
        async def take_out_t0():
            await h.call("remove_from_line", {"ticker": "T0"}, id_=2)

        return await _add_held_by_sec(h, ["T0", "T1"], take_out_t0)

    added = run(go())
    assert [i["ticker"] for i in added["result"]["items"]] == ["T1"]
    finished = _line_notes(h)[-1]["finished"]
    assert [(i["ticker"], i["outcome"], i["kind"]) for i in finished] == [("T1", "ready", "full")]
    # Only T1's report ran: the base and one more.
    assert h.server.db.conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 2
    h.server.close()


def test_list_reports_with_a_cik_gives_every_version_of_that_company(tmp_path):
    h = Harness(tmp_path)
    conn = h.server.db.conn
    target, other = 7001, 7002
    sections = {"business": ["s1"]}

    def seed(cik, days_ago, **kw):
        return seed_report(
            conn,
            cik=cik,
            created_at=NOW - timedelta(days=days_ago),
            filings=["K1"],
            sections=sections,
            **kw,
        )

    oldest = seed(target, 400)
    hidden = seed(target, 200, hidden=True)
    newest = seed(target, 1)
    for i in range(60):  # more than the default limit of 50, all newer than the oldest
        seed(other, 2 + i)

    async def go():
        await h.server.start()
        plain = await h.call("list_reports", {}, id_=2)
        own = await h.call("list_reports", {"cik": target}, id_=3)
        capped = await h.call("list_reports", {"cik": target, "limit": 1}, id_=4)
        hidden_own = await h.call("list_reports", {"cik": target, "hidden": True}, id_=5)
        return plain["result"], own["result"], capped["result"], hidden_own["result"]

    plain, own, capped, hidden_own = run(go())
    assert len(plain) == 50 and oldest not in {r["report_id"] for r in plain}  # as before
    assert [r["report_id"] for r in own] == [newest, oldest]  # newest first, hidden left out
    assert {r["cik"] for r in own} == {target}
    assert [r["report_id"] for r in capped] == [newest]  # an explicit limit still applies
    assert [r["report_id"] for r in hidden_own] == [hidden]
    h.server.close()
