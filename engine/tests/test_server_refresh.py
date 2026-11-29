"""The line plans and writes updated versions (a section refresh), through the engine: protocol
13's plan checks, its update entries and the report list's count of rewritten sections. Every
run here uses the fake data and the fake AI tool; nothing is fetched live."""

from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
from datetime import date, timedelta

import pytest

from tearsheet import config
from tearsheet.data import membership
from tearsheet.http import HTTPFailure, InvalidResponse, SECBlocked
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


# --- every kind of entry: updates, numbers only, up to date, and when slots open ---------------


def _log_official(conn, tmp_path, cik: int, at) -> None:
    """An official prediction for the company at `at`, so its 30 days run from then."""
    from tearsheet.predictions import log_if_official
    from tests.test_predictions import prediction

    p = prediction(at, run_id=f"pred-run-{cik}-{at:%m%d}", cik=cik)
    assert log_if_official(conn, p, backup_dir=tmp_path / "backups") is not None


def test_an_update_with_nothing_to_do_and_no_open_slot_is_up_to_date(tmp_path):
    h, _ = refresh_server(tmp_path, base_age_days=1)
    _log_official(h.server.db.conn, tmp_path, 1000, NOW - timedelta(days=1))
    plan = plan_line(h, {"queries": ["T0", "T1"], "existing": "update"})
    assert [(i["ticker"], i["kind"]) for i in plan["items"]] == [("T1", "full")]
    assert plan["skipped"] == [{"query": "T0", "reason": "T0 is up to date.", "kind": "up_to_date"}]
    assert CountedBase.asked == [1000]
    # Its slot opens again 30 days after its prediction; T1 has never been predicted.
    opens = (NOW - timedelta(days=1) + timedelta(days=30)).astimezone().date()
    assert plan["next_slots"] == [{"day": opens.isoformat(), "count": 1}]
    h.server.close()


def test_one_company_asked_with_no_ticks_yet_is_never_left_out_as_up_to_date(tmp_path):
    """The Refresh confirm asks for one company with `sections: []` (nothing ticked yet), so a
    company with nothing out of date and its slot closed still comes back as an update, with
    every section's status, for the confirm to offer the numbers only, any section or a full
    report. The queue (no ticks) leaves the same company out as up to date."""
    h, base_id = refresh_server(tmp_path, base_age_days=1)
    _log_official(h.server.db.conn, tmp_path, 1000, NOW - timedelta(days=1))

    async def go():
        await h.server.start()
        confirm = await h.call(
            "plan_line", {"queries": ["T0"], "existing": "update", "sections": []}
        )
        queue = await h.call("plan_line", {"queries": ["T0"], "existing": "update"}, id_=2)
        return confirm["result"], queue["result"]

    confirm, queue = run(go())
    assert confirm["skipped"] == []
    [item] = confirm["items"]
    assert (item["kind"], item["sections"], item["calls"], item["official"]) == (
        "update",
        [],
        0,
        False,
    )
    assert [s["key"] for s in item["statuses"]] == [k.value for k in REPORT_ORDER]
    assert not any(s["out_of_date"] for s in item["statuses"])
    assert {s["from_report_id"] for s in item["statuses"]} == {base_id}
    assert item["calls_max"] > 0  # each carried section's check, if the rating changes
    assert queue["items"] == []
    assert [s["kind"] for s in queue["skipped"]] == ["up_to_date"]
    h.server.close()


def test_an_open_slot_with_nothing_out_of_date_is_a_numbers_only_entry(tmp_path):
    """A numbers-only entry rewrites whatever is out of date at its turn (sections None), so a
    filing that comes out before then is still written; today it would make no AI call."""
    h, _ = refresh_server(tmp_path, base_age_days=1)
    plan = plan_line(h, {"queries": ["T0"], "existing": "update"})
    assert plan["skipped"] == []
    item = plan["items"][0]
    assert (item["kind"], item["sections"], item["calls"], item["official"]) == (
        "update",
        None,
        0,
        True,
    )
    assert [s["out_of_date"] for s in item["statuses"]] == [False] * len(REPORT_ORDER)
    assert plan["next_slots"] == []  # its slot is open now
    h.server.close()


class Lists:
    """SEC's filing lists by company (`lists`, else the K1 and Q1 below), and nothing else.
    `fail` maps a company to the error its filing list gives."""

    asked: list[int] = []
    lists: dict[int, dict[str, SourceDoc]] = {}
    fail: dict[int, Exception] = {}

    async def current_sources(self, cik, *, today, trend_peers, predecessors=None):
        Lists.asked.append(cik)
        if cik in Lists.fail:
            raise Lists.fail[cik]
        return Lists.lists.get(
            cik,
            {
                "10-K": SourceDoc("K1", date(2026, 2, 15)),
                "10-Q": SourceDoc("Q1", date(2026, 10, 30)),
            },
        )

    def __getattr__(self, name):
        raise AssertionError(f"the plan check asked for {name}")


def lists_server(tmp_path, *, fail=None) -> Harness:
    Lists.asked, Lists.lists, Lists.fail = [], {}, dict(fail or {})
    return Harness(tmp_path, data_cls=Lists)


def _seed(h: Harness, cik: int, days_ago: float, **kwargs) -> str:
    kwargs.setdefault("filings", ["K1", "Q1"])
    kwargs.setdefault("sections", FULL)
    kwargs.setdefault("prompts", current_prompts())
    return seed_report(
        h.server.db.conn,
        cik=cik,
        created_at=NOW - timedelta(days=days_ago),
        name=f"c{cik}-{days_ago:g}",
        **kwargs,
    )


def test_out_of_date_goes_oldest_first(tmp_path):
    """The "Out of date" quick add: every company with a report, checked with SEC, oldest
    first by its oldest out-of-date section. A section no version wrote has no date and goes
    first; a numbers-only entry goes by its newest version's date."""
    h = lists_server(tmp_path)
    conn = h.server.db.conn
    _seed(h, 1000, 10)  # news 10 days old
    _seed(h, 1001, 30)  # news 30 days old
    _seed(h, 1002, 5)  # nothing out of date, its slot open: the numbers only
    _seed(h, 1003, 3, filings=["K1", "Q0"])  # a new 10-Q since
    _seed(h, 1004, 2)  # nothing out of date, its slot closed: up to date
    _log_official(conn, tmp_path, 1004, NOW - timedelta(days=2))
    # T5 has no report; T6's only report is hidden: neither is in the group.
    _seed(h, 1006, 40, hidden=True)
    # T7's trends were cut, and no version wrote them; its slot is closed.
    _seed(h, 1007, 1, sections={**FULL, "trends": []})
    _log_official(conn, tmp_path, 1007, NOW - timedelta(days=1))

    plan = plan_line(h, {"group": "out_of_date"})
    items = plan["items"]
    assert [i["ticker"] for i in items] == ["T7", "T1", "T0", "T2", "T3"]
    assert {i["kind"] for i in items} == {"update"}
    numbers_only = items[3]
    assert (numbers_only["sections"], numbers_only["calls"]) == (None, 0)
    assert [(s["query"], s["kind"]) for s in plan["skipped"]] == [("T4", "up_to_date")]
    assert sorted(Lists.asked) == [1000, 1001, 1002, 1003, 1004, 1007]
    h.server.close()


def test_line_groups_count_whats_out_of_date_without_asking_sec(tmp_path):
    """The "Out of date (N)" chip counts from what is stored: section ages, older prompts,
    sections no version wrote, confirmed errors and open slots. A newer filing needs SEC's
    list, so it isn't counted until the plan's check."""
    from tearsheet import goal1

    h = Harness(tmp_path)

    @asynccontextmanager
    async def no_sec(run_id, conn, rawstore):
        raise AssertionError("line_groups asked SEC")
        yield

    h.server.data_factory = no_sec
    conn = h.server.db.conn
    closed = [1000, 1001, 1002, 1003, 1004, 1006]
    _seed(h, 1000, 10)  # news 10 days old: counted
    _seed(h, 1001, 1)  # all current: not counted
    _seed(h, 1002, 1, prompts=dict(current_prompts(), narrate="narrate-0"))  # counted
    _seed(h, 1003, 1, sections={**FULL, "news": []})  # cut, and no version wrote it: counted
    wrong = _seed(h, 1004, 1)  # a confirmed error: counted
    goal1.add_review(
        conn,
        report_id=wrong,
        claim_id=f"{wrong}:business-s1",
        origin="spot_check",
        citation_index=0,
        label="wrong",
    )
    _seed(h, 1005, 1)  # all current, its slot open: counted
    _seed(h, 1006, 1, filings=["K0", "Q0"])  # newer filings, known only from SEC: not counted
    _seed(h, 1008, 10, hidden=True)  # only a hidden report: not counted
    for cik in closed:
        _log_official(conn, tmp_path, cik, NOW - timedelta(days=1))
    # T7 has no report (its slot is open): not counted either.

    async def go():
        await h.server.start()
        return await h.call("line_groups", {})

    groups = run(go())["result"]
    assert groups["out_of_date"] == 5
    assert groups["rest"] == 12  # a hidden report counts as a report for "the rest"
    h.server.close()


def test_news_and_trends_with_nothing_to_write_from_settle(tmp_path):
    """Companies whose News lists links only and whose trends had no peer filings: the "Out
    of date" count (from what is stored) and the plan's SEC check agree. Current, such a
    company is up to date; its News is out of date once it is more than 7 days old."""
    from tests.test_section_refresh import EMPTY_NEWS_AND_TRENDS, NOTHING

    h = lists_server(tmp_path)
    conn = h.server.db.conn
    _seed(h, 1000, 1, sections=EMPTY_NEWS_AND_TRENDS, bodies=NOTHING)  # all current
    _seed(h, 1001, 10, sections=EMPTY_NEWS_AND_TRENDS, bodies=NOTHING)  # its news 10 days old
    for cik in (1000, 1001):
        _log_official(conn, tmp_path, cik, NOW - timedelta(days=1))

    async def go():
        await h.server.start()
        groups = await h.call("line_groups", {})
        plan = await h.call("plan_line", {"group": "out_of_date"}, id_=2)
        return groups["result"], plan["result"]

    groups, plan = run(go())
    assert groups["out_of_date"] == 1
    assert [i["ticker"] for i in plan["items"]] == ["T1"]
    statuses = {s["key"]: s for s in plan["items"][0]["statuses"]}
    assert [k for k, s in statuses.items() if s["out_of_date"]] == ["news"]
    assert statuses["news"]["why"] == "10 days old"
    assert statuses["trends"]["why"] == "No peer filings to write from"
    assert [(s["query"], s["kind"]) for s in plan["skipped"]] == [("T0", "up_to_date")]
    h.server.close()


@pytest.mark.parametrize(
    "error",
    [
        HTTPFailure("sec", "https://data.sec.gov/x.json", "HTTP 500 after 4 tries", 500),
        HTTPFailure("sec", "https://data.sec.gov/x.json", "HTTP 404", 404),
        InvalidResponse("sec", "https://data.sec.gov/x.json", "a body that is not valid JSON", 200),
    ],
)
def test_a_company_whose_filing_list_fails_is_left_out_unchecked(tmp_path, error):
    """One company's filing list failing leaves that company out, with why; the rest of the
    plan goes on, and so does its progress."""
    h = lists_server(tmp_path, fail={1001: error})
    for cik in (1000, 1001, 1002):
        _seed(h, cik, 10)

    async def go():
        await h.server.start()
        planned = await h.call("plan_line", {"queries": ["T0", "T1", "T2"], "existing": "update"})
        added = await h.call(
            "add_to_line", {"queries": ["T0", "T1", "T2"], "existing": "update"}, id_=2
        )
        # The line goes on to write them (Lists has no data for a report, so each fails).
        await h.server.wait_for_line()
        return planned["result"], added["result"]

    planned, added = run(go())
    for plan in (planned, added):
        assert [(i["ticker"], i["kind"]) for i in plan["items"]] == [
            ("T0", "update"),
            ("T2", "update"),
        ]
        assert plan["skipped"] == [
            {
                "query": "T1",
                "reason": "SEC's filing list didn't answer for T1, so it wasn't checked. "
                "Try again later.",
                "kind": "unchecked",
            }
        ]
    assert h.notes("plan_progress")[-1] == {"done": 3, "total": 3}
    assert [e.ticker for e in h.server.line.finished] == ["T0", "T2"]
    h.server.close()


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (
            SECBlocked("sec", "https://data.sec.gov/x.json", "SEC refused (HTTP 403)", 403),
            "SEC_BLOCKED",
        ),
        # No answer at all, after every retry: no internet, so every company would fail the same.
        (
            HTTPFailure("sec", "https://data.sec.gov/x.json", "no response after 4 tries"),
            "ENGINE_ERROR",
        ),
    ],
)
def test_sec_blocking_the_check_fails_the_whole_plan(tmp_path, error, code):
    h = lists_server(tmp_path, fail={1001: error})
    for cik in (1000, 1001, 1002):
        _seed(h, cik, 10)

    async def go():
        await h.server.start()
        planned = await h.call("plan_line", {"queries": ["T0", "T1", "T2"], "existing": "update"})
        added = await h.call(
            "add_to_line", {"queries": ["T0", "T1", "T2"], "existing": "update"}, id_=2
        )
        return planned, added

    planned, added = run(go())
    for reply in (planned, added):
        assert reply["error"]["data"]["code"] == code
    assert Lists.asked == [1000, 1001, 1000, 1001]  # it stopped at T1, both times
    assert h.server.line.waiting == [] and h.server.line.writing is None
    h.server.close()


def _outage(status: int) -> HTTPFailure:
    return HTTPFailure("sec", "https://data.sec.gov/x.json", f"HTTP {status} after 4 tries", status)


def _plan_twice(h: Harness, queries: list[str]) -> tuple[dict, dict]:
    """plan_line, then add_to_line, for updates of `queries`: their replies."""

    async def go():
        await h.server.start()
        planned = await h.call("plan_line", {"queries": queries, "existing": "update"})
        added = await h.call("add_to_line", {"queries": queries, "existing": "update"}, id_=2)
        return planned, added

    return run(go())


def test_three_sec_outages_in_a_row_fail_the_plan(tmp_path):
    """SEC itself in trouble (a 5xx or a 429 after the retries, for three companies in a row):
    the plan stops with a plain message instead of waiting out every company's retries, and
    the next plan can start at once."""
    from tearsheet import wording

    h = lists_server(tmp_path, fail={1000: _outage(503), 1001: _outage(429), 1002: _outage(500)})
    for cik in (1000, 1001, 1002, 1003):
        _seed(h, cik, 10)
    planned, added = _plan_twice(h, ["T0", "T1", "T2", "T3"])
    for reply in (planned, added):
        assert reply["error"]["message"] == wording.LINE_SEC_NOT_ANSWERING
        assert reply["error"]["data"]["code"] == "ENGINE_ERROR"
    assert Lists.asked == [1000, 1001, 1002] * 2  # T3 never asked about
    assert h.server.line.waiting == [] and h.server.line.writing is None
    # The plan lock is free again: once SEC answers, a plan goes through.
    assert not h.server._plan_lock.locked()
    Lists.fail = {}
    again = run(h.call("plan_line", {"queries": ["T0"], "existing": "update"}, id_=3))
    assert [i["kind"] for i in again["result"]["items"]] == ["update"]
    h.server.close()


def test_an_answer_between_sec_outages_starts_the_count_again(tmp_path):
    """Any answer from SEC breaks the run: a filing list given, or a refusal of one company's
    (a 404). Those with a 5xx are left out unchecked and the plan goes on."""
    h = lists_server(
        tmp_path,
        fail={
            1000: _outage(503),
            1002: _outage(503),
            1003: _outage(503),
            1004: HTTPFailure("sec", "https://data.sec.gov/x.json", "HTTP 404", 404),
            1005: _outage(503),
            1006: _outage(503),
        },
    )
    for cik in range(1000, 1007):
        _seed(h, cik, 10)
    planned, added = _plan_twice(h, [f"T{i}" for i in range(7)])
    for reply in (planned, added):
        plan = reply["result"]
        assert [i["ticker"] for i in plan["items"]] == ["T1"]
        assert [(s["query"], s["kind"]) for s in plan["skipped"]] == [
            (f"T{i}", "unchecked") for i in (0, 2, 3, 4, 5, 6)
        ]
    h.server.close()


def test_one_companys_refusals_never_count_as_sec_not_answering(tmp_path):
    """A 404, an unreadable filing list or a request that failed before an answer (status 0)
    is that company's own: however many come in a row, the plan goes on."""
    url = "https://data.sec.gov/x.json"
    fail = {
        1000: HTTPFailure("sec", url, "HTTP 404", 404),
        1001: HTTPFailure("sec", url, "HTTP 404", 404),
        1002: InvalidResponse("sec", url, "a body that is not valid JSON", 200),
        1003: HTTPFailure("sec", url, "the request failed (TooManyRedirects)", 0),
        1004: HTTPFailure("sec", url, "HTTP 404", 404),
    }
    h = lists_server(tmp_path, fail=fail)
    for cik in range(1000, 1006):
        _seed(h, cik, 10)
    planned, _ = _plan_twice(h, [f"T{i}" for i in range(6)])
    plan = planned["result"]
    assert [i["ticker"] for i in plan["items"]] == ["T5"]
    assert {s["kind"] for s in plan["skipped"]} == {"unchecked"} and len(plan["skipped"]) == 5
    h.server.close()
