"""Ask in the engine: one question at a time in its own job, its lines sent as they pass, the
answer saved as it was shown, and stop and delete."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from datetime import date
from types import SimpleNamespace

import pytest

from tearsheet import config
from tearsheet.ai.client import AIUnavailable, AIUsageLimit
from tearsheet.chat import restated
from tearsheet.chat.index import SearchIndex
from tearsheet.protocol import METHODS, AskAnswer, AskLineNote, AskState, Chat, ChatList
from tearsheet.sources import Doc
from tests.chat_data import AAPL, NOW, NVDA, add_filing, add_stance, seed
from tests.fakes.ai import FakeConnector, answer
from tests.test_ai_client import make_client
from tests.test_chat_ask import GOOD, PLAN, fact, lines
from tests.test_protocol import Harness, run


@pytest.fixture
def h(tmp_path):
    h = Harness(tmp_path)
    h.server.now = lambda: NOW
    h.server.checker_factory = lambda conn, ai: None
    seed(h.server.db.conn)
    add_stance(h.server.db.conn, "rep-a", [("results", "results-1", "positive")])
    index = SearchIndex(h.server.paths.db)
    index.fill()
    index.close()
    yield h
    h.server.close()


def with_ai(h, *script, **fake):
    made = []

    def factory(conn, tool, mode):
        client = make_client(
            h.server.db, FakeConnector(list(script), **fake), budget=config.ASK_CALL_BUDGET[mode]
        )
        made.append(client)
        return client

    h.server.ask_ai_factory = factory
    return made


async def ask(h, question="What does Apple say about memory chips?", id_=1, **more):
    reply = await h.call("ask", {"question": question, **more}, id_=id_)
    await h.server.wait_for_ask()
    return reply["result"]


def test_a_question_is_answered_sent_and_saved(h):
    with_ai(h, answer(PLAN), lines(GOOD, {"t": "show", "id": "B1"}))

    async def go():
        started = await ask(h)
        return (
            started,
            await h.call("list_chats", {}, id_=2),
            await h.call("get_chat", {"chat_id": started["chat_id"]}, id_=3),
        )

    started, listed, got = run(go())
    assert [n["step"] for n in h.notes("ask_step")] == ["understand", "look", "write"]
    sent = [AskLineNote.model_validate(n) for n in h.notes("ask_line")]
    assert sent[0].line.text == GOOD["text"] and sent[0].sources[0].id == "S1"
    assert sent[1].block.kind == "passage" and sent[1].block.text
    done = h.notes("ask_done")[0]
    assert (done["status"], done["code"]) == ("done", None)
    chat = Chat.model_validate(got["result"])
    message = chat.messages[0]
    assert message.answer == AskAnswer.model_validate(done["answer"])
    assert message.companies == [AAPL] and message.status == "done"
    rows = ChatList.model_validate(listed["result"])
    assert rows.running is None and rows.chats[0].title == "What does Apple say about memory chips?"
    assert rows.chats[0].chat_id == started["chat_id"]


@pytest.mark.parametrize("question", ["Should I buy Apple?", "What does Apple do?"])
def test_an_answer_from_a_report_reaches_the_page(h, question):
    """A report's sentences carry the filing passages they rest on."""
    plan = {"companies": ["AAPL"], "lookups": ["report_section"], "sections": ["results"]}
    with_ai(h, answer(plan), lines(fact("Apple's revenue rose on strong phone sales.", "S1")))
    run(ask(h, question))
    done = h.notes("ask_done")
    assert len(done) == 1 and done[0]["status"] == "done"
    # What was shown on the way is in the finished answer, which adds a chart and the small line.
    kept = [x["text"] for x in done[0]["answer"]["lines"]]
    shown = [n["line"]["text"].split("**")[-1] for n in h.notes("ask_line") if n["line"]["text"]]
    assert shown and all(any(text in k for k in kept) for text in shown)
    links = [x for s in done[0]["answer"]["sources"] for x in s["links"]]
    assert links and all(x["text"] and x["url"] for x in links)


def test_an_answer_the_page_cannot_read_still_ends(h, monkeypatch):
    from tearsheet.chat.pack import Item

    whole = Item.out
    monkeypatch.setattr(Item, "out", lambda self: {**whole(self), "links": [{"id": "x"}]})
    with_ai(h, answer(PLAN), lines(GOOD))

    async def go():
        started = await ask(h)
        return await h.call("get_chat", {"chat_id": started["chat_id"]}, id_=2)

    got = run(go())
    done = h.notes("ask_done")[0]
    assert (done["status"], done["code"], done["answer"]["lines"]) == ("failed", "ENGINE_ERROR", [])
    assert Chat.model_validate(got["result"]).messages[0].status == "failed"


def test_stop_straight_after_asking_still_ends(h):
    with_ai(h, answer(PLAN), lines(GOOD))

    async def go():
        await h.server.m_ask(METHODS["ask"](question="What does Apple say about memory?"))
        assert (await h.server.m_stop_ask(None))["ok"]
        await h.server.wait_for_ask()

    run(go())
    assert [n["status"] for n in h.notes("ask_done")] == ["stopped"]


def test_a_follow_up_goes_in_the_same_chat(h):
    made = with_ai(h, answer(PLAN), lines(GOOD))

    async def go():
        first = await ask(h)
        await ask(h, "And is it a problem?", id_=2, chat_id=first["chat_id"])
        return await h.call("get_chat", {"chat_id": first["chat_id"]}, id_=3)

    got = run(go())
    assert [m["question"] for m in got["result"]["messages"]] == [
        "What does Apple say about memory chips?",
        "And is it a problem?",
    ]
    assert "Asked: What does Apple say" in made[1].connector.requests[1].instructions


def test_an_old_answer_does_not_move_with_the_data(h):
    with_ai(h, answer(PLAN), lines(GOOD))

    async def go():
        started = await ask(h)
        with h.server.db.conn:
            h.server.db.conn.execute("DELETE FROM paragraphs")
            h.server.db.conn.execute("DELETE FROM filing_companies")
        return await h.call("get_chat", {"chat_id": started["chat_id"]}, id_=2)

    answered = run(go())["result"]["messages"][0]["answer"]
    assert answered["lines"][0]["text"] == GOOD["text"]
    assert "Memory chip prices have risen" in answered["sources"][0]["text"]


def test_should_i_buy_is_whole_even_with_no_ai_tool(h):
    def none(conn, tool, mode):
        raise AIUnavailable("Claude Code isn't here.")

    h.server.ask_ai_factory = none

    async def go():
        await ask(h, "Should I buy Apple?")
        await ask(h, "", id_=2, skill="should_i_buy", ciks=[AAPL])

    run(go())
    assert len(h.notes("ask_done")) == 2
    for done in h.notes("ask_done"):
        out = AskAnswer.model_validate(done["answer"])
        assert done["status"] == "failed" and out.error and out.kind == "advice"
        assert not out.by_ai and out.lines[0].style == "lead" and out.blocks


@pytest.mark.parametrize("skill, ciks, subject", [
    ("changed", [AAPL], ""), ("compare", [AAPL, NVDA], ""), ("search", [], "memory chip"),
    ("explain", [AAPL], "operating margin"), ("watchlist", [], ""),
])  # fmt: skip
def test_every_skill_runs_and_its_blocks_fit_the_protocol(h, skill, ciks, subject):
    from tests.test_watchlist import watch

    watch(h.server.db.conn, "AAPL")
    shows = [{"t": "show", "id": f"B{n}"} for n in range(1, 9)]
    made = with_ai(h, lines(*shows))

    async def go():
        started = await ask(h, subject, skill=skill, ciks=ciks)
        return await h.call("get_chat", {"chat_id": started["chat_id"]}, id_=2)

    chat = Chat.model_validate(run(go())["result"])
    assert chat.messages[0].answer.blocks, h.notes("ask_done")
    assert (chat.messages[0].skill, chat.messages[0].subject) == (skill, subject)
    assert [r.task for r in made[0].connector.requests] == ["chat_write"]


def test_one_question_at_a_time_and_stop_keeps_what_was_shown(h):
    more = [GOOD, *[fact(f"Apple relies on one supplier {w}.", "S1") for w in ("now", "still")]]
    with_ai(h, answer(PLAN), lines(*more), piece_delay_s=0.01)

    async def go():
        started = await h.call("ask", {"question": "Apple memory chips?"}, id_=1)
        while not h.notes("ask_line"):
            await asyncio.sleep(0.005)
        second = await h.call("ask", {"question": "Nvidia?"}, id_=2)
        state = await h.call("get_ask", {}, id_=3)
        check = await h.call("run_safety_check", {"tool": "claude"}, id_=4)
        stopped = await h.call("stop_ask", {}, id_=5)
        await h.server.wait_for_ask()
        chat = await h.call("get_chat", {"chat_id": started["result"]["chat_id"]}, id_=6)
        return second, state, check, stopped, chat

    second, state, check, stopped, chat = run(go())
    assert second["error"]["data"]["code"] == "ASK_IN_PROGRESS"
    assert AskState.model_validate(state["result"]).blocked.startswith("Tearsheet is answering")
    assert check["error"]["data"]["code"] == "ASK_IN_PROGRESS"
    assert stopped["result"] == {"ok": True}
    message = chat["result"]["messages"][0]
    assert message["status"] == "stopped" and message["answer"]["lines"][0]["text"] == GOOD["text"]
    assert message["answer"]["error"] == "You stopped this answer."
    assert h.notes("ask_done")[0]["code"] == "CANCELLED"


def test_delete_removes_the_chat_even_mid_answer(h):
    with_ai(h, answer(PLAN), lines(GOOD, GOOD), piece_delay_s=0.01)

    async def go():
        started = await h.call("ask", {"question": "Apple memory chips?"}, id_=1)
        while not h.notes("ask_line"):
            await asyncio.sleep(0.005)
        gone = await h.call("delete_chat", {"chat_id": started["result"]["chat_id"]}, id_=2)
        return gone, await h.call("get_chat", {"chat_id": started["result"]["chat_id"]}, id_=3)

    gone, got = run(go())
    assert gone["result"] == {"ok": True}
    assert got["error"]["message"] == "This chat was deleted."
    for table in ("chats", "chat_messages"):
        assert h.server.db.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0


def test_a_chat_can_be_renamed_and_pinned(h):
    with_ai(h, answer(PLAN), lines(GOOD))

    async def go():
        first = (await ask(h))["chat_id"]
        second = (await ask(h, "Should I buy Apple?", id_=2))["chat_id"]
        assert (
            await h.call("rename_chat", {"chat_id": first, "title": "  Memory   chips "}, id_=3)
        )["result"]["ok"]
        for id_ in (4, 5):  # pinning twice is the same as once
            assert (await h.call("pin_chat", {"chat_id": first, "pinned": True}, id_=id_))["result"]
        pinned = ChatList.model_validate((await h.call("list_chats", {}, id_=6))["result"])
        await h.call("pin_chat", {"chat_id": first, "pinned": False}, id_=7)
        after = ChatList.model_validate((await h.call("list_chats", {}, id_=8))["result"])
        return first, second, pinned.chats, after.chats

    first, second, pinned, after = run(go())
    # Neither moves the chat in the list: only a question does.
    assert [(c.chat_id, c.pinned) for c in pinned] == [(second, False), (first, True)]
    assert pinned[1].title == "Memory chips"
    assert not any(c.pinned for c in after)


def test_a_chat_that_is_gone_or_has_no_name_is_not_renamed_or_pinned(h):
    with_ai(h, answer(PLAN), lines(GOOD))

    async def go():
        chat = (await ask(h))["chat_id"]
        blank = await h.call("rename_chat", {"chat_id": chat, "title": "   "}, id_=2)
        await h.call("pin_chat", {"chat_id": chat, "pinned": True}, id_=3)
        await h.call("delete_chat", {"chat_id": chat}, id_=4)
        return (
            blank,
            await h.call("rename_chat", {"chat_id": chat, "title": "x"}, id_=5),
            await h.call("pin_chat", {"chat_id": chat, "pinned": True}, id_=6),
        )

    blank, renamed, pinned = run(go())
    assert "Type a name" in blank["error"]["message"]
    assert "deleted" in renamed["error"]["message"] and "deleted" in pinned["error"]["message"]
    left = h.server.db.conn.execute("SELECT COUNT(*) FROM pinned_chats").fetchone()[0]
    assert left == 0


def test_a_usage_limit_is_said_and_saved(h):
    with_ai(h, AIUsageLimit("Your plan’s usage limit is reached.", reset_at=None))
    run(ask(h))
    done = h.notes("ask_done")[0]
    assert (done["status"], done["code"]) == ("failed", "USAGE_LIMIT")
    assert done["answer"]["error"] == done["message"]


def test_a_question_that_takes_too_long_is_stopped(h, monkeypatch):
    monkeypatch.setitem(config.ASK_TIME_LIMIT_S, "fast", 0.2)
    with_ai(h, answer(PLAN), delay_s=5)
    run(ask(h))
    done = h.notes("ask_done")[0]
    assert done["status"] == "stopped" and "took longer" in done["message"]
    out = AskAnswer.model_validate(done["answer"])
    assert any(x.style == "lead" for x in out.lines) and out.blocks and not out.by_ai


def test_bad_requests(h):
    async def go():
        return [
            await h.call("ask", {"question": "  "}, id_=1),
            await h.call("ask", {"question": "x", "skill": "hack"}, id_=2),
            await h.call("ask", {"question": "", "skill": "compare", "ciks": [AAPL]}, id_=3),
            await h.call("ask", {"question": "x", "chat_id": "chat-none"}, id_=4),
        ]

    said = [r["error"]["message"] for r in run(go())]
    assert said[0] == "Type a question first." and "hack" in said[1]
    assert said[2:] == ["Choose at least 2 companies.", "This chat was deleted."]
    assert not h.server._asking()


def test_a_question_cut_off_by_a_crash_opens_as_stopped(h, tmp_path):
    from tearsheet.chat import store

    store.begin(h.server.db.conn, chat_id=None, question="q", mode="fast", skill=None)
    store.sweep(h.server.db.conn)
    row = h.server.db.conn.execute("SELECT status FROM chat_messages").fetchone()
    assert row[0] == "stopped"


def test_a_test_copy_asks_no_ai(h, monkeypatch):
    monkeypatch.setattr(config, "test_mode", lambda: True)
    run(ask(h))
    assert h.notes("ask_done")[0]["code"] == "TEST_COPY"


def test_the_index_is_brought_up_to_date_at_start(h):
    add_filing(h.server.db.conn, NVDA, "0001045810-26-000009", "10-Q", "2026-11-01",
               {"Part I Item 2": ["Export licences for some countries are still being decided."]})  # fmt: skip
    h.server.ask_index_enabled = True
    h.server._start_ask_index()
    h.server.ask_index_thread.join(20)
    index = SearchIndex(h.server.paths.db)
    assert index.ready() and index.search(["export licences"])
    index.close()


def test_older_measures_are_worked_out_again_at_start(h, monkeypatch):
    done = []

    def fill(db, raw, stop):
        done.append((db, raw, stop, restated.filled.is_set()))

    monkeypatch.setattr(restated, "fill_apart", fill)
    h.server.ask_index_enabled = True
    h.server._start_ask_index()
    h.server.ask_figures_thread.join(20)
    # A question about the whole index waits while it runs, and never after.
    assert done == [(h.server.paths.db, h.server.paths.raw, h.server.ask_index_stop, False)]
    assert restated.filled.is_set()


def test_questions_do_not_wait_for_ever_when_the_older_measures_fail(h, monkeypatch):
    def fill(*_):
        raise OSError("no process could be started")

    monkeypatch.setattr(restated, "fill_apart", fill)
    h.server.ask_index_enabled = True
    h.server._start_ask_index()
    h.server.ask_figures_thread.join(20)
    assert restated.filled.is_set()


def test_in_depth_downloads_new_filings_and_finds_them(h):
    text = "Tariffs on servers would raise the cost of every system the company ships. " * 3
    release = Doc("earnings 8-K", "8-K", "0001045810-26-000010", "https://www.sec.gov/r",
                  "https://www.sec.gov/Archives/edgar/data/1045810/000104581026000010/i.htm",
                  date(2026, 11, 5), f"<html><body><p>{text}</p></body></html>".encode())  # fmt: skip

    class Live:
        async def filing_documents(self, cik, *, today, predecessors=()):
            if cik == AAPL:
                raise RuntimeError("SEC is down")
            return [release]

    @asynccontextmanager
    async def data(id_, conn, rawstore):
        yield SimpleNamespace(live=Live())

    h.server.ask_data_factory = data
    plan = {
        "companies": ["AAPL", "NVDA"],
        "lookups": ["search_filings"],
        "search_terms": ["tariffs"],
    }
    line = fact("Nvidia says tariffs on servers would raise its costs.", "S1")
    with_ai(h, answer(plan), lines(line), answer({"findings": []}))
    run(ask(h, "Apple and Nvidia on tariffs", mode="depth"))
    done = h.notes("ask_done")[0]
    assert done["status"] == "done" and done["answer"]["lines"][0]["text"] == line["text"]
    said = " ".join(done["answer"]["searched"])
    assert "Downloaded 1 new filing from SEC." in said
    assert "couldn’t be read today for Apple Inc." in said
    assert done["answer"]["check"] == "done"


def test_the_plan_warns_before_in_depth(h):
    from tearsheet.batch import usage_readings

    info = {
        "type": "five_hour",
        "utilization": 0.86,
        "status": "allowed_warning",
        "resets_at": None,
    }
    h.server.last_ask_usage = usage_readings([info])
    assert "at 86%" in run(h.call("get_ask", {}))["result"]["usage"]
    h.server.last_ask_usage = usage_readings([{**info, "utilization": 0.4, "status": "allowed"}])
    assert run(h.call("get_ask", {}, id_=2))["result"]["usage"] is None


def test_a_fault_in_one_lookup_does_not_cost_the_answer(h, monkeypatch):
    from tearsheet.chat.lookups import Lookups

    def broken(self, *args, **more):
        raise KeyError("oops")

    monkeypatch.setattr(Lookups, "search_filings", broken)
    with_ai(h, answer({**PLAN, "lookups": ["search_filings", "prices"]}), lines(), lines())
    run(ask(h))
    done = h.notes("ask_done")[0]
    assert done["status"] == "done" and any(x["block"] for x in done["answer"]["lines"])
    assert "oops" not in str(done)


def test_a_fault_in_the_engine_is_said_in_plain_words(h, monkeypatch):
    import tearsheet.chat.ask as asking

    def broken(*args, **more):
        raise NameError("name 're' is not defined")

    monkeypatch.setattr(asking, "gather", broken)
    with_ai(h, answer(PLAN))
    run(ask(h))
    done = h.notes("ask_done")[0]
    assert (done["status"], done["code"]) == ("failed", "ENGINE_ERROR")
    assert "engine log" in done["message"] and "not defined" not in str(done)


def test_a_thank_you_does_not_lose_the_company_being_talked_about(h):
    from tearsheet.chat import store

    conn = h.server.db.conn

    def turn(question, ciks, kind, *said, chat=None):
        chat, message = store.begin(conn, chat_id=chat, question=question, mode="fast", skill=None)
        rows = [{"kind": k, "text": t} for k, t in said]
        store.finish(conn, message, status="done", ciks=ciks, lookups={},
                     answer={"kind": kind, "lines": rows})  # fmt: skip
        return chat

    chat = turn("Apple margins?", [AAPL], "data", ("fact", "They rose."))
    turn("thanks", [], "chat", ("say", "You are welcome."), chat=chat)
    _, message = store.begin(conn, chat_id=chat, question="And its debt?", mode="fast", skill=None)
    assert store.earlier(conn, chat, message) == [
        ("Apple margins?", [AAPL], "They rose."),
        ("thanks", [AAPL], "You are welcome."),
    ]
