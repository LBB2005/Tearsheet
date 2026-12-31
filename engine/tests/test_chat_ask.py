"""One question from start to finish (chat/ask.py), with scripted AI answers."""

from __future__ import annotations

import asyncio
import functools
import json

import pytest

from tearsheet.ai.client import AIAuthError, AIToolUseAttempt, AIUnavailable, AIUsageLimit
from tearsheet.chat.ask import (
    FULLER,
    NEEDS_AI,
    NO_WORDS,
    NOT_CHECKED,
    PLAIN,
    Ask,
    Events,
    Question,
    lead_words,
)
from tearsheet.chat.download import Downloaded
from tearsheet.chat.gather import NOT_COVERED
from tearsheet.chat.house import CHANGE, SMALL_LINE
from tearsheet.chat.index import SearchIndex
from tearsheet.chat.skills import BY_ID
from tearsheet.methodology import load
from tearsheet.protocol import AskAnswer
from tests.chat_data import AAPL, JPM, NOW, NVDA, add_company, facts_doc, put_facts, seed
from tests.chat_data import fact as filed
from tests.fakes.ai import FakeConnector, answer
from tests.test_ai_client import make_client


def sync(test):
    """The suite has no async plugin: run the test's coroutine here."""

    @functools.wraps(test)
    def run(*args, **kwargs):
        asyncio.run(test(*args, **kwargs))

    return run


class Seen(Events):
    def __init__(self):
        self.steps, self.lines, self.marks, self.clears = [], [], [], 0

    def step(self, name, text):
        self.steps.append(name)

    def line(self, n, line):
        self.lines.append((n, line.kind, line.text))

    def struck(self, n, reason):
        self.marks.append((n, reason))

    def cleared(self):
        self.clears += 1


def lines(*objects):
    return answer("\n".join(json.dumps(o) for o in objects))


def said(ask):
    """The answer's words, without its charts and the small line at its end."""
    return [x["text"] for x in ask.out()["lines"] if x["kind"] not in ("show", "note")]


def whole(ask):
    """What every finished answer has: the answer first, something to look at, the small line."""
    out = ask.out()
    assert out["lines"][0]["style"] == "lead" and out["lines"][0]["text"]
    assert any(x["block"] for x in out["lines"])
    assert out["lines"][-1]["text"] == SMALL_LINE
    assert not any(x["kind"] in ("gap", "head") and not x["text"] for x in out["lines"])
    AskAnswer.model_validate(out)
    return out


def fact(text, *sources):
    return {"t": "fact", "text": text, "sources": list(sources)}


PLAN = {"companies": ["AAPL"], "lookups": ["search_filings"], "search_terms": ["memory chip"]}
GOOD = fact("Apple expects memory chip prices to keep rising.", "S1")


@pytest.fixture
def make(database, tmp_path):
    seed(database.conn)
    index = SearchIndex(tmp_path / "data" / "tearsheet.sqlite")
    index.fill()
    index.close()

    def build(question, script, *, checker=None, fetch=None, budget=3, **fake):
        if isinstance(question, str):
            question = Question(question)
        connector = FakeConnector(script, **fake)
        ask = Ask(
            question,
            db_path=tmp_path / "data" / "tearsheet.sqlite",
            raw_dir=tmp_path / "data" / "raw",
            lists=load().names,
            ai=lambda: make_client(database, connector, budget=budget),
            checker=lambda ai: make_client(database, checker, budget=budget) if checker else None,
            fetch=fetch,
            now=NOW,
            events=Seen(),
        )
        ask.connector = connector
        return ask

    return build


def tasks(ask):
    return [r.task for r in ask.connector.requests]


@sync
async def test_fast(make):
    ask = make("What does Apple say about memory chips?", [answer(PLAN), lines(GOOD)])
    await ask.run()
    out = whole(ask)
    assert tasks(ask) == ["chat_plan", "chat_write"]
    assert ask.events.steps == ["understand", "look", "write"]
    assert said(ask) == [GOOD["text"]]
    assert ask.events.lines == [(1, "fact", GOOD["text"])]
    assert "S1" in [s["id"] for s in out["sources"]]
    assert "sec.gov" in out["sources"][0]["url"]
    assert (out["check"], out["by_ai"], out["left_out"], out["offer_depth"]) == (
        "none", True, 0, False)  # fmt: skip
    assert out["searched"][0].startswith("Searched 1 filing")


BAD = fact("Apple says prices rose 40%.", "S1")


@sync
async def test_a_line_that_fails_goes_back_once_and_keeps_its_place(make):
    fixed = {"n": 1, **fact("Apple says chip prices have risen.", "S1")}
    ask = make("Apple memory chips?", [answer(PLAN), lines(BAD, GOOD), lines(fixed)])
    await ask.run()
    whole(ask)
    assert said(ask) == [fixed["text"], GOOD["text"]] and ask.out()["left_out"] == 0
    again = ask.connector.requests[2].instructions
    assert '"n": 1' in again and "Wrong: " in again and "40%" in again


@pytest.mark.parametrize(
    "second",
    [
        {"n": 1, **BAD},
        {"n": 1, "t": "drop"},
        {"n": 7, **fact("Apple says chip prices have risen.", "S1")},  # a number it wasn't given
        "sorry",
    ],
)
@sync
async def test_a_line_that_fails_twice_is_left_out_and_counted(make, second):
    ask = make("Apple memory chips?", [answer(PLAN), lines(BAD, GOOD), lines(second)])
    await ask.run()
    whole(ask)
    assert said(ask) == [GOOD["text"]] and ask.out()["left_out"] >= 1


@sync
async def test_nothing_that_passes_still_shows_what_is_saved(make):
    ask = make("Apple memory chips?", [answer(PLAN), lines(BAD), lines({"n": 1, **BAD})])
    await ask.run()
    out = ask.out()
    text = " ".join(x["text"] for x in out["lines"])
    assert PLAIN in text and "rate Apple a Hold" in text and "40%" not in text
    assert any(x["block"] for x in out["lines"]) and out["offer_depth"] and not out["by_ai"]


@sync
async def test_a_general_question_takes_explanations_only(make):
    general = {"t": "general", "text": "It sets a share's price against the profit behind it."}
    ask = make(
        "What is a price to earnings ratio?",
        [answer({"kind": "general"}), lines(general, fact("Apple is large.", "S1")), lines("no")],
    )
    await ask.run()
    assert [x["kind"] for x in ask.out()["lines"]] == ["general"]


@sync
async def test_a_meaning_sent_as_the_lead_is_kept_as_an_explanation(make):
    lead = {
        "t": "lead",
        "text": "It is the cash left after a company pays its bills.",
        "sources": [],
    }
    ask = make("What does free cash flow mean?", [answer({"kind": "general"}), lines(lead)])
    await ask.run()
    [line] = ask.out()["lines"]
    assert line["kind"] == "general" and line["text"] == lead["text"]


@sync
async def test_a_general_question_with_no_good_answer_says_so(make):
    bad = {"t": "general", "text": "It is usually about 15."}
    ask = make("What is a P/E?", [answer({"kind": "general"}), lines(bad), lines({"n": 1, **bad})])
    await ask.run()
    assert [x["text"] for x in ask.out()["lines"]] == [NO_WORDS]


@sync
async def test_no_report_still_answers_with_what_is_saved(make):
    ask = make("How has JPM been rated?", [answer({"companies": ["JPM"], "lookups": ["reports"]}),
                                           lines("nothing")])  # fmt: skip
    await ask.run()
    text = " ".join(x["text"] for x in ask.out()["lines"])
    assert "no rating yet on JPMorgan Chase" in text and "41.0%" in text


# --- the AI fails: the answer is finished without it, then the trouble is said ---------------------

DOWN = [AIUnavailable("down"), AIUsageLimit("limit", reset_at=None), AIAuthError("sign in", fix="x"),
        RuntimeError("anything")]  # fmt: skip


@pytest.mark.parametrize("error", DOWN)
@pytest.mark.parametrize("step", ["planning", "writing"])
@sync
async def test_the_answer_is_whole_when_the_ai_fails(make, error, step):
    script = [error] * 4 if step == "planning" else [answer(PLAN), *[error] * 4]
    ask = make("What does Apple say about memory chips?", script)
    with pytest.raises(type(error)):
        await ask.run()
    out = ask.out("why")
    text = " ".join(x["text"] for x in out["lines"])
    assert "rate Apple a Hold" in text and any(x["block"] for x in out["lines"])
    assert out["error"] == "why" and not out["by_ai"]
    AskAnswer.model_validate(out)


@pytest.mark.parametrize("error", [AIToolUseAttempt("tool"), AIAuthError("sign in", fix="x")])
@sync
async def test_an_answer_that_broke_the_rules_is_taken_back(make, error):
    ask = make("Apple memory chips?", [answer(PLAN), lines(GOOD)], after_pieces=error)
    with pytest.raises(type(error)):
        await ask.run()
    assert ask.events.clears == 1 and not ask.out()["by_ai"]
    assert GOOD["text"] not in said(ask) and said(ask)


@sync
async def test_time_up_at_any_point_still_answers(make):
    for script in ([], [answer(PLAN)], [answer(PLAN), lines(GOOD)]):
        ask = make("What does Apple say about memory chips?", script, piece_delay_s=0.02)
        ask.connector.default = answer("{}")
        ask.connector.delay_s = 0.2 if len(script) < 2 else 0
        job = asyncio.create_task(ask.run())
        await asyncio.sleep(0.1)
        job.cancel()
        with pytest.raises(asyncio.CancelledError):
            await job
        await ask.without_ai()
        assert said(ask) and ask.out()["lines"][-1]["text"] == SMALL_LINE


# --- "Should I buy it?": code writes the frame, the AI each company's reasons ------------------------


def point(name, text, *sources, **more):
    return {"t": "point", "label": name, "text": text, "sources": list(sources), **more}


@pytest.fixture
def two(make, database):
    add_company(database.conn, AAPL, "AAPL", score=60)
    add_company(database.conn, NVDA, "NVDA", score=90)

    def build(*script, question="Which should I buy, Apple or Nvidia?", **more):
        return make(question, list(script), **more)

    return build


WHY_A = point(
    "Apple", "Apple keeps selling more phones. Chip costs are the risk.", "S1", "S4", "S5"
)
WHY_N = point("Nvidia", "Sales at Nvidia rose on strong demand.", "S2", "S7")


@sync
async def test_a_buying_question_makes_one_call(two):
    ask = two(lines(WHY_A, WHY_N))
    await ask.run()
    out = whole(ask)
    assert tasks(ask) == ["chat_write"] and out["kind"] == "advice" and out["by_ai"]
    points = {x["label"]: x["text"] for x in out["lines"] if x["label"]}
    assert points["Apple: Buy"] == WHY_A["text"] and points["Nvidia: Buy"] == WHY_N["text"]
    # The frame was up before the AI wrote a word, with a place kept for each company.
    kinds = [k for _, k, _ in ask.events.lines]
    assert kinds.count("gap") == 2 and kinds.index("gap") < len(kinds) - 2
    n = next(n for n, k, _ in ask.events.lines if k == "gap")
    assert ask.events.lines[-2][0] == n


@sync
@pytest.mark.parametrize(
    ("text", "mode", "fuller"),
    [
        ("Should I buy Apple or Nvidia?", "fast", False),
        ("Should I buy Apple or Nvidia?", "depth", True),
        ("Should I buy Apple or Nvidia, and what could go wrong?", "fast", True),
    ],
)
async def test_more_is_asked_for_in_depth_or_about_risks(two, text, mode, fuller):
    ask = two(lines(WHY_A, WHY_N), question=Question(text, mode=mode))
    await ask.run()
    assert (FULLER in ask.connector.requests[0].instructions) is fuller


@sync
async def test_points_in_another_order_go_to_their_own_company(two):
    ask = two(lines(WHY_N, WHY_A))
    await ask.run()
    points = [(x["label"], x["text"]) for x in ask.out()["lines"] if x["label"]][:2]
    assert dict(points)["Nvidia: Buy"] == WHY_N["text"]


@pytest.mark.parametrize(
    "script",
    [
        [lines(WHY_A), lines({"n": 99})],  # one passed over
        [lines(WHY_A, point("Nvidia", "You should buy it.", "S2")), lines("no")],  # advice
        [lines(WHY_A, WHY_A, point("Tesla", "Cars sell well.", "S1")), lines("no")],  # not asked
        [lines(WHY_A, point("Nvidia", "Sales rose 40%.", "S2")), AIUnavailable("down")],
    ],
)
@sync
async def test_code_writes_the_reasons_the_ai_could_not(two, script):
    ask = two(*script, *[AIUnavailable("down")] * 3)
    try:
        await ask.run()
    except AIUnavailable:
        pass
    out = whole(ask)
    points = {x["label"]: x["text"] for x in out["lines"] if x["label"]}
    assert points["Apple: Buy"] == WHY_A["text"]
    assert points["Nvidia: Buy"].startswith("It keeps 25.0% of its sales as operating profit")


@sync
async def test_a_buying_question_with_no_ai_at_all_is_whole(two):
    ask = two(*[AIUnavailable("down")] * 4)
    with pytest.raises(AIUnavailable):
        await ask.run()
    out = whole(ask)
    assert not out["by_ai"] and len([x for x in out["lines"] if x["style"] == "point"]) >= 5


def test_the_first_sentence_is_the_answer():
    assert lead_words("It rose. Then it fell.") == "**It rose.** Then it fell."
    assert lead_words("It rose.") == "It rose."


# --- ordinary chat ----------------------------------------------------------------------------


def say(text, **more):
    return {"t": "say", "text": text, **more}


CHAT = answer({"kind": "chat"})


@sync
async def test_a_greeting_gets_a_reply_in_one_call(make):
    ask = make("whats up", [lines(say("Not much! What are you looking into today?"))])
    await ask.run()
    out = ask.out()
    AskAnswer.model_validate(out)
    assert tasks(ask) == ["chat_talk"]
    assert (out["kind"], out["by_ai"], out["offer_depth"]) == ("chat", True, False)
    assert [(x["kind"], x["text"]) for x in out["lines"]] == [
        ("say", "Not much! What are you looking into today?")
    ]
    assert not out["blocks"] and not out["sources"] and not out["next"]


@sync
async def test_an_everyday_question_is_answered(make):
    poem = "Rain on the window,\nthe kettle begins to sing.\nNobody is late."
    ask = make("Write me a poem", [CHAT, lines(say(poem), say("Want it **longer**?"))])
    await ask.run()
    assert tasks(ask) == ["chat_plan", "chat_talk"]
    # Its lines stay apart, and it is not made to look like an answer from the data.
    assert said(ask) == [poem, "Want it longer?"]
    assert ask.events.steps == ["understand", "write"]


@sync
async def test_an_old_word_for_it_is_ordinary_chat_too(make):
    ask = make("What is 12 times 8?", [answer({"kind": "out_of_scope"}), lines(say("96."))])
    await ask.run()
    assert said(ask) == ["96."] and ask.out()["kind"] == "chat"


@sync
async def test_everyday_advice_and_lists_are_fine(make):
    ask = make(
        "How do I sleep better?",
        [
            CHAT,
            lines(
                say("You should avoid coffee after 2 pm."),
                {"t": "point", "label": "Light", "text": "Keep the room dark."},
            ),
        ],
    )
    await ask.run()
    out = ask.out()
    assert out["left_out"] == 0 and out["lines"][1]["style"] == "point"
    assert out["lines"][1]["label"] == "Light"


@pytest.mark.parametrize(
    "wrong",
    [
        "Apple made $94 billion last quarter.",
        "Nvidia's sales fell again.",
        "Bitcoin is at $90,000.",
        "The S&P 500 is up 12% this year.",
        "Nvidia is undervalued.",
        "You should buy stocks while they are low.",
        "Read more at https://example.com/made-up.",
    ],
)
@sync
async def test_chat_never_states_a_company_or_market_fact_or_gives_advice(make, wrong):
    fixed = {"n": 1, **say("Name a company and I can look that up.")}
    ask = make("Tell me something about money", [CHAT, lines(say(wrong)), lines(fixed)])
    await ask.run()
    assert said(ask) == ["Name a company and I can look that up."]


@sync
async def test_chat_can_say_what_ask_covers(make):
    text = "I can look at any company in the S&P 500, like Apple, and read its 10-K for you."
    ask = make("what can you do?", [lines(say(text))])
    await ask.run()
    assert said(ask) == [text]


@sync
async def test_chat_knows_what_was_said_before(make):
    question = Question("Make it shorter", earlier=[("Write me a poem", [], "Rain on the window")])
    ask = make(question, [CHAT, lines(say("Rain. Kettle. Home."))])
    await ask.run()
    assert "Rain on the window" in ask.connector.requests[-1].instructions


@pytest.mark.parametrize("text", ["hey", "Hello!", "whats up", "thanks!", "what can you do?"])
@sync
async def test_small_talk_without_the_ai_is_still_answered(make, text):
    ask = make(text, [AIUnavailable("not there")] * 3)
    with pytest.raises(AIUnavailable):
        await ask.run()
    out = ask.out()
    AskAnswer.model_validate(out)
    assert out["lines"][0]["kind"] == "say" and not out["by_ai"]


@sync
async def test_chat_whose_lines_all_fail_still_says_something(make):
    bad = say("Nvidia's sales fell again.")
    ask = make("Tell me a story", [CHAT, lines(bad), lines({"n": 1, **bad})])
    await ask.run()
    assert len(ask.out()["lines"]) == 1 and ask.out()["lines"][0]["text"]


@sync
async def test_in_depth_does_not_check_ordinary_chat_against_filings(make):
    ask = make(Question("hello", mode="depth"), [lines(say("Hi there."))])
    await ask.run()
    assert tasks(ask) == ["chat_talk"] and ask.out()["check"] == "none"


@sync
async def test_a_planner_that_fails_falls_back_to_code(make):
    ask = make("Does Apple mention memory chips?", [answer("no"), answer("no"), lines(GOOD)])
    await ask.run()
    assert [x.text for x in ask.lines if x.kind == "fact"] == [GOOD["text"]]


@sync
async def test_a_follow_up_uses_the_companies_before(make):
    question = Question("And its memory costs?", earlier=[("Apple margins?", [AAPL], "They rose.")])
    ask = make(question, [answer({**PLAN, "companies": []}), lines(GOOD)])
    await ask.run()
    assert ask.plan.ciks == [AAPL]
    assert "They rose." in ask.connector.requests[1].instructions


@sync
async def test_a_skill_makes_no_planning_call(make):
    question = Question("memory chip", skill=BY_ID["search"], ciks=[AAPL])
    ask = make(question, [lines(GOOD)])
    await ask.run()
    assert tasks(ask) == ["chat_write"]


@sync
async def test_a_stop_keeps_what_was_shown(make):
    more = [GOOD, *[fact(f"Apple relies on one supplier {w}.", "S1") for w in ("now", "still")]]
    ask = make("Apple memory chips?", [answer(PLAN), lines(*more)], piece_delay_s=0.01)
    job = asyncio.create_task(ask.run())
    while not ask.lines:
        await asyncio.sleep(0.005)
    job.cancel()
    with pytest.raises(asyncio.CancelledError):
        await job
    assert ask.lines[0].text == GOOD["text"] and ask.out()["lines"]


# --- In depth --------------------------------------------------------------------------------


def depth(text="What does Apple say about memory chips?", **more):
    return Question(text, mode="depth", **more)


SECOND = fact("Apple depends on a single supplier for some of its screens.", "S2")
BOTH = {**PLAN, "search_terms": ["memory chip", "single supplier"]}


WRONG = {"line": 2, "mark": "unsupported", "explanation": "The filing says some, not all."}


@sync
async def test_in_depth_checks(make):
    checker = FakeConnector([answer({"findings": []})])
    ask = make(depth(), [answer(BOTH), lines(GOOD, SECOND)], checker=checker, budget=6)
    await ask.run()
    assert ask.events.steps == ["understand", "look", "write", "check"]
    assert whole(ask)["check"] == "done" and said(ask) == [GOOD["text"], SECOND["text"]]
    assert "1. Apple expects" in checker.requests[0].instructions


@sync
async def test_a_struck_line_is_written_again_and_checked_again(make):
    checker = FakeConnector([answer({"findings": [WRONG]}), answer({"findings": []})])
    again = {"n": 2, **fact("Apple depends on one supplier for certain sensors.", "S2")}
    again["text"] = "Apple depends on a sole supplier for certain screens."
    ask = make(
        depth(), [answer(BOTH), lines(GOOD, SECOND), lines(again)], checker=checker, budget=6
    )
    await ask.run()
    assert tasks(ask) == ["chat_plan", "chat_write", "chat_write"]
    assert ask.events.marks == [(2, WRONG["explanation"])]
    assert said(ask) == [GOOD["text"], again["text"]]
    assert whole(ask)["check"] == "done" and len(checker.requests) == 2
    assert "1. Apple expects" not in checker.requests[1].instructions


@pytest.mark.parametrize("still", ["not written", "struck again"])
@sync
async def test_a_struck_line_that_cannot_be_mended_is_never_shown(make, still):
    checker = FakeConnector([answer({"findings": [WRONG]}), answer({"findings": [WRONG]})])
    again = {"n": 2, "t": "drop"} if still == "not written" else {"n": 2, **SECOND, "text": "Apple depends on a sole supplier."}  # fmt: skip
    ask = make(
        depth(), [answer(BOTH), lines(GOOD, SECOND), lines(again)], checker=checker, budget=6
    )
    await ask.run()
    assert said(ask) == [GOOD["text"]] and whole(ask)["left_out"] >= 1


@sync
async def test_the_answer_itself_struck_leaves_the_next_line_first(make):
    checker = FakeConnector([answer({"findings": [{**WRONG, "line": 1}]})])
    ask = make(
        depth(), [answer(BOTH), lines(GOOD, SECOND), lines({"n": 1, "t": "drop"})],
        checker=checker, budget=6,
    )  # fmt: skip
    await ask.run()
    assert whole(ask)["lines"][0]["text"] == SECOND["text"]


@sync
async def test_an_unknown_company_searches_nothing(make):
    plan = {"companies": ["Contoso"], "lookups": ["search_filings"], "search_terms": ["ceo"]}
    ask = make("What did Contoso say about its CEO?", [answer(plan)])
    await ask.run()
    assert tasks(ask) == ["chat_plan"]
    assert [x.text for x in ask.lines] == [NOT_COVERED.format("“Contoso” isn’t one")]
    assert ask.out()["next"][0] == "What are the best stocks to buy?"


@sync
async def test_a_second_check_that_fails_is_said(make):
    checker = FakeConnector([AIUnavailable("down")] * 3)
    ask = make(depth(), [answer(BOTH), lines(GOOD)], checker=checker, budget=6)
    await ask.run()
    assert whole(ask)["check"] == "failed" and said(ask) == [GOOD["text"]]


@sync
async def test_in_depth_downloads_and_names_what_failed(make):
    asked = []

    async def fetch(ciks, progress):
        asked.extend(ciks)
        progress(1, len(ciks))
        return Downloaded(new=2, failed=[NVDA], checked=1)

    checker = FakeConnector([answer({"findings": []})])
    plan = {**PLAN, "companies": ["AAPL", "NVDA"]}
    ask = make(
        depth("Apple and Nvidia on memory chips"), [answer(plan), lines({**GOOD, "sources": ["S2"]})],
        checker=checker, fetch=fetch, budget=6,
    )  # fmt: skip
    await ask.run()
    assert asked == [AAPL, NVDA] and "download" in ask.events.steps
    said = " ".join(ask.out()["searched"])
    assert "Downloaded 2 new filings from SEC." in said
    assert "couldn’t be read today for Nvidia" in said


@sync
async def test_the_whole_index_is_never_downloaded(make):
    async def fetch(ciks, progress):
        raise AssertionError("asked SEC")

    plan = {"scope": "index", "lookups": ["search_filings"], "search_terms": ["memory chip"]}
    ask = make(
        depth("Which companies mention memory chips?"),
        [answer(plan), lines({**GOOD, "sources": ["S2"]})],
        checker=FakeConnector([answer({"findings": []})]), fetch=fetch, budget=6,
    )  # fmt: skip
    await ask.run()
    assert "up to 25 companies at a time" in " ".join(ask.out()["searched"])


@sync
async def test_fast_never_downloads(make):
    async def fetch(ciks, progress):
        raise AssertionError("asked SEC")

    ask = make("Apple memory chips?", [answer(PLAN), lines(GOOD)], fetch=fetch)
    await ask.run()
    assert "download" not in ask.events.steps and JPM not in ask.plan.ciks


@sync
async def test_buying_something_not_covered(make):
    ask = make("Should I buy bitcoin?", [answer({"kind": "advice"})])
    await ask.run()
    assert [x.text for x in ask.lines] == [NOT_COVERED.format("“bitcoin” isn’t one")]
    assert not ask.out()["blocks"]


@sync
async def test_a_company_not_covered_beside_one_that_is(make):
    ask = make("Should I buy Contoso or Apple?", [lines()] * 2)
    await ask.run()
    out = whole(ask)
    assert "Apple" in out["lines"][0]["text"]
    assert out["lines"][1]["text"] == NOT_COVERED.format("“Contoso” isn’t one")


@sync
async def test_with_the_ai_down_the_passages_found_come_first(make):
    ask = make("What does Apple say about memory chips?", [AIUnavailable("down")] * 3)
    with pytest.raises(AIUnavailable):
        await ask.run()
    out = ask.out()
    kinds = {b["id"]: b["kind"] for b in out["blocks"]}
    shown = [kinds[x["block"]] for x in out["lines"] if x["block"]]
    assert out["lines"][0]["text"] == PLAIN
    assert shown[0] == "passage" and "table" in shown


@sync
async def test_with_the_ai_down_a_meaning_is_not_looked_up(make):
    ask = make("What is a P/E ratio?", [AIUnavailable("down")] * 3)
    with pytest.raises(AIUnavailable):
        await ask.run()
    assert [x.text for x in ask.lines] == [NEEDS_AI] and not ask.out()["searched"]


@sync
async def test_a_comparison_that_is_not_about_buying(make):
    ask = make("How do Apple and Nvidia compare on margins?", [AIUnavailable("down")] * 3)
    with pytest.raises(AIUnavailable):
        await ask.run()
    said = [x["text"] for x in ask.out()["lines"]]
    lead = next(x for x in ask.out()["lines"] if x["style"] == "lead")["text"]
    assert lead == "**Operating margin: Apple 33.0% and Nvidia 66.0%.**"
    assert any(x.startswith("**Tearsheet's rules rate") for x in said)
    assert "Not on" not in " ".join(said)


# --- the backup answer: what was asked for comes first -----------------------------------------------

PAIR = {"companies": ["AAPL", "NVDA"]}
MARGINS = {**PAIR, "lookups": ["metrics"], "measures": ["operating_margin"]}


def backup(ask):
    """The backup answer's lines after its first note, each table or chart by its title."""
    out = ask.out()
    AskAnswer.model_validate(out)
    assert not out["by_ai"]
    titles = {b["id"]: b["title"] for b in out["blocks"]}
    rows = [titles[x["block"]] if x["block"] else x["text"] for x in out["lines"]]
    return rows[rows.index(PLAIN) + 1 :], out


@sync
async def test_the_backup_answer_starts_with_the_figures_asked_for(make):
    ask = make("Compare the margins of Apple and Nvidia", [answer(MARGINS), lines(BAD), lines(BAD)])
    await ask.run()
    rows, out = backup(ask)
    assert rows[0] == "**Operating margin: Apple 33.0% and Nvidia 66.0%.**"
    assert rows[1:3] == ["Measures side by side", "Where things stand"]
    first = next(x for x in out["lines"] if x["style"] == "lead")
    assert first["text"] == rows[0] and len(first["sources"]) == 2
    assert [x["style"] for x in out["lines"]].count("lead") == 1
    assert "Hold" in " ".join(rows[3:]) and rows[-1] == SMALL_LINE


@sync
async def test_the_backup_answer_puts_figures_before_filing_pages(make):
    plan = {**MARGINS, "lookups": ["search_filings", "metrics"], "search_terms": ["memory chip"]}
    ask = make("Memory chips and margins at Apple and Nvidia?", [answer(plan), lines(BAD), lines()])
    await ask.run()
    rows, _ = backup(ask)
    order = [
        rows.index(x)
        for x in ("Measures side by side", "What the filings say", "Where things stand")
    ]
    assert order == sorted(order) and order[0] == 1


@sync
async def test_the_backup_answer_shows_filed_figures_and_prices(make, rawstore):
    rows = [filed("2026-04-01", "2026-06-30", 90e9, "2026-07-30", "a"),
            filed("2026-07-01", "2026-09-30", 95e9, "2026-10-30", "b")]  # fmt: skip
    put_facts(rawstore, AAPL, facts_doc("Apple Inc.", rows))
    plan = {"companies": ["AAPL"], "lookups": ["history", "prices"], "items": ["revenue"]}
    ask = make("How have Apple's sales and shares done?", [answer(plan), lines(BAD), lines()])
    await ask.run()
    said, _ = backup(ask)
    assert said[0] == (
        "**Apple's revenue was $95.0 billion in the newest quarter filed**, which ended 30 Sep 2026."
    )
    assert said[1] == "Apple Inc.: revenue by quarter"
    assert (
        said[2] == ("**Apple closed at $110.00 on 9 Nov 2026**, up 37.5% since 1 Sep 2026.")
        and said[3] == "Apple Inc.: closing price"
    )


@sync
async def test_the_backup_answer_says_the_price_to_earnings_asked_for(make):
    for script in (
        [AIUnavailable("down")] * 3,
        [answer({**PAIR, "lookups": ["overview"]}), lines(BAD), lines()],
    ):
        ask = make("What are the P/E ratios of Apple and Nvidia?", script)
        try:
            await ask.run()
        except AIUnavailable:
            pass
        said, _ = backup(ask)
        assert said[0] == "No P/E ratio is saved for Apple and Nvidia."
        assert said[1] == "Side by side"


@sync
async def test_the_backup_answer_says_what_would_change_the_rating(make):
    plan = {"companies": ["AAPL"], "lookups": ["rating_rules", "track_record"]}
    ask = make("What price would make Apple a Buy?", [answer(plan), lines(BAD), lines()])
    await ask.run()
    said, _ = backup(ask)
    assert said[0] == CHANGE and "Ratings logged: " in " ".join(said)
    assert said.index("Where things stand") > 1


@sync
async def test_the_backup_answer_ranks_when_a_ranking_was_asked_for(make):
    plan = {
        "scope": "index",
        "lookups": ["rank"],
        "measures": ["operating_margin"],
        "order": "lowest",
    }
    ask = make("Which companies have the lowest margins?", [answer(plan), lines(BAD), lines()])
    await ask.run()
    said, _ = backup(ask)
    assert said[0].startswith("**Operating margin, lowest first: Apple 33.0%, ")
    assert said[1] == "Operating margin, lowest first"


@pytest.mark.parametrize("down", [AIUnavailable("down"), AIUsageLimit("limit", reset_at=None)])
@sync
async def test_with_the_ai_down_the_figures_asked_for_still_come_first(make, down):
    ask = make("Compare the operating margins of Apple and Nvidia", [down] * 4)
    with pytest.raises(type(down)):
        await ask.run()
    rows, _ = backup(ask)
    assert rows[:2] == [
        "**Operating margin: Apple 33.0% and Nvidia 66.0%.**", "Measures side by side",
    ]  # fmt: skip
    assert "What the filings say" not in rows


@sync
async def test_a_company_without_the_figure_is_named_not_guessed(make):
    plan = {**PAIR, "lookups": ["metrics"], "measures": ["net_debt_to_ebitda"]}
    ask = make("Net debt to EBITDA of Apple and Nvidia?", [answer(plan), lines(BAD), lines()])
    await ask.run()
    text = " ".join(x["text"] for x in ask.out()["lines"])
    assert "No saved measures for Apple" in text and "not available" not in text


@sync
async def test_an_ai_answer_without_a_table_gets_the_one_asked_for(make):
    plan = {**MARGINS, "lookups": ["overview", "metrics"]}
    good = fact("Nvidia keeps more of its sales as profit than Apple does.", "S1", "S2", "S3", "S4")
    ask = make("Compare the margins of Apple and Nvidia", [answer(plan), lines(good)])
    await ask.run()
    out = whole(ask)
    assert out["by_ai"] and [b["title"] for b in out["blocks"]] == ["Measures side by side"]


# --- the second check when the other tool can't do it -------------------------------------------


@sync
async def test_when_the_other_tool_fails_claude_does_the_second_check(make):
    other = FakeConnector([AIUnavailable("model not allowed")] * 3)
    ask = make(
        depth(), [answer(BOTH), lines(GOOD, SECOND), answer({"findings": [WRONG]}),
                  lines({"n": 2, "t": "drop"})],
        checker=other, budget=6,
    )  # fmt: skip
    await ask.run()
    assert whole(ask)["check"] == "done"
    assert said(ask) == [GOOD["text"]]  # what Claude's check struck is out
    assert len(other.requests) == 2  # its one retry; the tool that failed isn't asked again
    assert "chat_check" in tasks(ask)


@sync
async def test_an_answer_nobody_checked_says_so(make):
    other = FakeConnector([AIUnavailable("down")] * 3)
    ask = make(depth(), [answer(BOTH), lines(GOOD), AIUnavailable("down")], checker=other, budget=6)
    await ask.run()
    out = whole(ask)
    assert out["check"] == "failed" and said(ask) == [GOOD["text"]]
    assert NOT_CHECKED in [x["text"] for x in out["lines"]]
    assert "not checked" in NOT_CHECKED
