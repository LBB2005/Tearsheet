"""The second look (chat/again.py): what an answer says isn't there is searched for once more, and
the line written again, before the reader is told so."""

from __future__ import annotations

import pytest

from tearsheet import config
from tearsheet.chat import again
from tearsheet.chat.ask import Question
from tearsheet.chat.pack import Line
from tests import test_chat_ask as ask_tests
from tests import test_chat_practice as practice
from tests.chat_data import AAPL, NVDA, add_filing, facts_doc, put_facts
from tests.chat_data import fact as filed
from tests.fakes.ai import answer
from tests.test_chat_ask import fact, lines, said, sync, tasks, whole

make = ask_tests.make  # the same scripted questions, over the same data
two, names = practice.two, practice.names

SAYS_NOT_THERE = [
    "Apple's tax charge was large. The parts read here don't say why.",
    "For the dip in years before, no reason is saved in the filings searched.",
    "**The sales split and the licence end date aren't in the parts read here.**",
    "Share count changes aren't in these parts.",
    "The parts of Apple's filings read here don't say how many people work in Austin.",
    "The parts read here don't split out China's share.",
]
SAYS_SOMETHING = [
    "They aren't in the year-end total above.",
    "Apple doesn't pay a large dividend for its size.",
    "Sales fell because demand didn't hold up.",
    "The company says it can't promise that prices will not rise.",
]


@pytest.mark.parametrize("text", SAYS_NOT_THERE)
def test_a_line_that_says_something_isnt_there_is_seen(text):
    assert again.says_not_there(Line("fact", text, ai=True))


@pytest.mark.parametrize("text", SAYS_SOMETHING)
def test_a_line_that_says_something_is_not_taken_for_one(text):
    assert not again.says_not_there(Line("fact", text, ai=True))


def test_only_the_ais_own_lines_are_looked_at_again():
    text = "Not found in what was searched: the money left in the fund."
    assert again.says_not_there(Line("missing", text, ai=True))
    assert not again.says_not_there(Line("missing", text))
    assert not again.says_not_there(Line("missing", text, ai=True, struck="no"))


QUESTION = "Why was Apple's tax charge so large?"
PLAN = {"companies": ["AAPL"], "lookups": ["search_filings"], "search_terms": ["memory chip"]}
GAP = fact("Apple's tax charge was large. The parts read here don't say why.", "S1")
REASON = (
    "The provision for income taxes increased mainly because of a valuation allowance against"
    " deferred tax assets."
)
FOUND = "Apple says the tax charge rose mainly because of a valuation allowance."


def the_reason(database):
    add_filing(database.conn, AAPL, "0000320193-26-000009", "10-K", "2026-10-31", {
        "Item 7": [REASON],
    })  # fmt: skip


def source_with(request, words):
    return next(s.id for s in request.sources if words in s.text)


def rewrite(request):
    return lines({"n": 1, **fact(FOUND, source_with(request, "valuation allowance"))})


@sync
async def test_the_reason_is_found_and_the_line_written_again(make, database):
    the_reason(database)
    ask = make(QUESTION, [answer(PLAN), lines(GAP), rewrite])
    await ask.run()
    out = whole(ask)
    assert said(ask) == [FOUND]
    assert tasks(ask) == ["chat_plan", "chat_write", "chat_write"]
    assert ask.events.steps == ["understand", "look", "write", "look"]
    again_ = ask.connector.requests[2]
    assert '"n": 1' in again_.instructions and '"keep"' in again_.instructions
    # Only what the line rested on and what was newly found is sent: less to read, so sooner.
    assert len(again_.sources) < len(ask.pack.items)
    new = source_with(again_, "valuation allowance")
    assert new in [s["id"] for s in out["sources"]]
    assert ask.events.lines[-1] == (1, "fact", FOUND)
    assert not any("tax" in m.casefold() for m in ask.pack.missing)


@pytest.mark.parametrize(
    "second",
    [
        lines({"n": 1, "t": "keep"}),
        lines({"n": 1, **fact("Apple's tax charge rose 90%.", "S1")}),  # fails its checks
        lines({"n": 1, **GAP}),  # says the same again
        lines({"n": 1, "t": "drop"}),
        answer("sorry"),
        RuntimeError("the tool stopped"),
    ],
)
@sync
async def test_the_line_stays_when_nothing_better_comes_back(make, database, second):
    the_reason(database)
    ask = make(QUESTION, [answer(PLAN), lines(GAP), second])
    await ask.run()
    assert said(ask)[0].replace("**", "") == GAP["text"] and ask.out()["left_out"] == 0
    assert ask.out()["error"] is None


@sync
async def test_no_second_call_when_the_search_finds_nothing_new(make):
    ask = make("Where are Apple's llamas kept?", [answer(PLAN), lines(
        fact("The parts read here don't say where Apple keeps llamas.", "S1"))])  # fmt: skip
    await ask.run()
    assert tasks(ask) == ["chat_plan", "chat_write"]


@sync
async def test_a_missing_figure_is_looked_up(make, database, rawstore):
    years = [
        filed(f"{y - 1}-10-01", f"{y}-09-30", v, f"{y}-10-30", f"0000320193-{y % 100}-000001")
        for y, v in ((2023, 383e9), (2024, 391e9), (2025, 416e9), (2026, 440e9))
    ]
    put_facts(rawstore, AAPL, facts_doc("Apple Inc.", years))
    gap = {"t": "missing", "about": "Apple's revenue"}

    def from_the_figures(request):
        id_ = source_with(request, "Revenue by")
        return lines({"n": 1, **fact("Apple's sales have grown over the years filed.", id_)})

    ask = make(
        "How have Apple's sales changed?",
        [answer({**PLAN, "lookups": ["search_filings"]}), lines(gap), from_the_figures],
    )
    await ask.run()
    assert said(ask) == ["Apple's sales have grown over the years filed."]


@sync
async def test_in_depth_the_new_line_is_checked_like_any_other(make, database):
    the_reason(database)
    checked = answer({"findings": []})
    ask = make(
        Question(QUESTION, mode="depth"),
        [answer(PLAN), lines(GAP), rewrite, checked],
        budget=6,
    )
    await ask.run()
    assert tasks(ask) == ["chat_plan", "chat_write", "chat_write", "chat_check"]
    assert FOUND.rstrip(".") in ask.connector.requests[3].instructions
    assert ask.out()["check"] == "done"


@sync
async def test_a_fast_answer_has_a_call_left_for_the_second_look(make, database):
    """The plan, the answer, one line sent back, and then the second look."""
    the_reason(database)
    bad = fact("Apple says prices rose 40%.", "S1")

    def second(request):
        return lines({"n": 2, **fact(FOUND, source_with(request, "valuation allowance"))})

    ask = make(
        QUESTION,
        [answer(PLAN), lines(bad, GAP), lines({"n": 1, "t": "drop"}), second],
        budget=config.ASK_CALL_BUDGET["fast"],
    )
    await ask.run()
    assert FOUND in " ".join(said(ask))


def test_every_kind_of_search_gets_a_place_in_what_is_sent():
    kinds = [["f1"], ["a1", "a2", "a3", "a4"], ["s1", "s2"]]
    assert again._fairly(kinds, 5) == ["f1", "a1", "s1", "a2", "s2"]


def test_the_words_searched_for_are_the_ones_that_say_something(two, names):
    line = Line(
        "fact",
        "The margin fell 20.0 percentage points from a year before, to 20.1% in the quarter ended"
        " 30 Sep 2026. The parts read here don't say why the legal costs rose.",
        label="Combined hit",
        ai=True,
    )
    terms = again._terms(again._about(line), names)
    assert "legal costs" in terms and not {"points", "quarter ended", "Combined hit"} & set(terms)


def test_a_cause_said_of_income_from_operations_is_found(two, database):
    said = (
        "Income from operations fell $7 million, or 37%, driven by higher costs and expenses."
        " The increase was primarily due to a $9 million legal charge."
    )
    add_filing(database.conn, AAPL, "0-26-88", "10-Q", "2026-11-05", {"Part I Item 2": [said]})
    look = two()
    look.reasons(AAPL, ["operating_margin"], by="quarter")
    assert any(i.text == said for i in look.pack.items)


def test_a_passage_already_gathered_is_offered_to_the_rewrite(two, database, tmp_path):
    said_ = "Apple keeps its llamas in a paddock behind the main office."
    add_filing(database.conn, AAPL, "0-26-89", "10-K", "2025-10-31", {"Item 1": [said_]})
    look = two()
    look.search_filings(["llamas"], ciks=[AAPL])
    held = [i.id for i in look.pack.items]
    line = Line("fact", "The parts read here don't say where Apple keeps its llamas.", ai=True)
    found = again.look_again(
        database.path,
        tmp_path / "data" / "raw",
        look.pack,
        "Where are Apple's llamas?",
        [AAPL],
        [line],
        now=look.now,
    )
    assert [i.id for i in found] == held


def test_the_company_the_gap_is_about_is_searched_first(two, database, tmp_path, monkeypatch):
    monkeypatch.setattr(again, "MOST_COMPANIES", 1)
    said_ = "NVIDIA keeps its llamas in a paddock behind the main office."
    add_filing(database.conn, NVDA, "0-26-90", "10-K", "2025-10-31", {"Item 1": [said_]})
    look = two()
    line = Line(
        "fact",
        "Apple comes just ahead of NVIDIA. The parts read here don't say where NVIDIA keeps its"
        " llamas.",
        ai=True,
    )
    found = again.look_again(
        database.path, tmp_path / "data" / "raw", look.pack, "Compare them", [AAPL, NVDA], [line],
        now=look.now,
    )  # fmt: skip
    assert [i.text for i in found] == [said_]
