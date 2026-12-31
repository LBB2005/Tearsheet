"""What makes an answer good to read: the first sentence answers what was asked, nothing is said
twice, nothing is called missing that is there or that nobody asked for, reasons come from every
filing saved, and a one-sided reason gets its other side."""

from __future__ import annotations

import re
from datetime import date

import pytest

from tearsheet import companies, watchlist
from tearsheet.chat.ask import Question
from tearsheet.chat.checks import Told
from tearsheet.chat.pack import Figure, Line
from tearsheet.chat.plan import PlanDraft, resolve
from tests.chat_data import (
    AAPL,
    JPM,
    NOW,
    NVDA,
    add_company,
    add_filing,
    fact,
    facts_doc,
    put_facts,
    seed,
)
from tests.fakes.ai import answer
from tests.test_chat_ask import PLAN, WHY_A, WHY_N, lines, make, point, said, sync, tasks, two
from tests.test_chat_checks import checks
from tests.test_chat_checks import fact as line
from tests.test_chat_house import frame, lead, words
from tests.test_chat_lookups import balance_doc, held, look, quarters
from tests.test_chat_plan import names

__all__ = ["checks", "frame", "look", "make", "names", "two"]  # fixtures

# --- the first sentence -----------------------------------------------------------------------


def first(text: str) -> str:
    return text.split("**")[1]


@pytest.mark.parametrize(
    "question",
    [
        "How much should I put in Apple?",
        "I have $900. How much of it should go into Apple?",
        "How many Apple shares should I buy?",
    ],
)
def test_how_much_opens_with_no_amount(frame, database, question):
    add_company(database.conn, AAPL, "AAPL")
    got = lead(frame(question, AAPL))
    assert first(got) == "Tearsheet can't say how much to put in Apple."
    assert "your own money and plans" in got and "Tearsheet's rules" in got


@pytest.mark.parametrize(
    ("rating", "question", "opens"),
    [
        ("Hold", "Yes or no: should I buy Apple?", "On Tearsheet's rules, no: Apple is a Hold, not a Buy."),
        ("Sell", "Should I buy Apple, yes or no", "On Tearsheet's rules, no: Apple is a Sell, not a Buy."),
        ("Buy", "Should I sell Apple? One word.", "On Tearsheet's rules, no: Apple is a Buy, not a Sell."),
        ("Buy", "Yes or no: should I buy Apple?",
         "Tearsheet can't give you a yes: its rules rate Apple a Buy, and the choice is yours."),
    ],
)  # fmt: skip
def test_yes_or_no_gets_one_but_never_a_yes(frame, database, rating, question, opens):
    add_company(database.conn, AAPL, "AAPL", rating=rating)
    assert first(lead(frame(question, AAPL))) == opens


@pytest.mark.parametrize(
    "question",
    ["Will Apple double?", "Is Apple going to crash?", "How high can Apple go?",
     "Apple will soar next year, should I buy?"],
)  # fmt: skip
def test_a_forecast_of_one_price_is_turned_down_first(frame, database, question):
    add_company(database.conn, AAPL, "AAPL", rating="Hold")
    got = lead(frame(question, AAPL))
    assert (
        first(got) == "Nobody can know where Apple's price will go, and Tearsheet makes no guess."
    )
    assert "Hold" in got


def test_a_forecast_of_which_stock_is_turned_down_first(frame, database):
    add_company(database.conn, AAPL, "AAPL")
    got = lead(frame("Which stock will triple this year?"))
    assert first(got) == "Nobody can know which stock will do best, and Tearsheet makes no guess."
    assert "Apple" in got


@pytest.mark.parametrize(
    "question",
    ["Should I sell everything?", "Is it time to cash out of all my stocks?",
     "Should I sell my whole portfolio and buy gold?", "Should I dump all my shares?"],
)  # fmt: skip
def test_selling_everything_is_not_answered_with_a_list_of_strangers(
    frame, database, names, question
):
    add_company(database.conn, AAPL, "AAPL", rating="Sell", score=5)
    add_company(database.conn, NVDA, "NVDA", rating="Sell", score=2)
    watchlist.add(database.conn, None, ["AAPL"], NOW)
    plan = resolve(PlanDraft(kind="advice"), question, names)
    assert plan.own and plan.sure and not plan.ciks
    got = frame(question, own=True, side="Sell")
    assert first(lead(got)) == "Tearsheet can't say whether to sell everything you own."
    assert "your savings, your plans and when you need the money" in lead(got)
    assert "your watchlist" in lead(got) and "Nvidia" not in lead(got)
    assert "None, on Tearsheet" not in words(got)


def test_selling_everything_when_nothing_is_a_sell(frame, database):
    add_company(database.conn, AAPL, "AAPL", rating="Hold", score=50)
    got = lead(frame("Should I sell everything?", own=True, side="Sell"))
    assert "None, on" not in got and "none is a Sell" in got


def test_selling_everything_with_nothing_on_the_watchlist(frame, database):
    add_company(database.conn, AAPL, "AAPL", rating="Sell", score=5)
    got = lead(frame("Should I sell everything?", own=True, side="Sell"))
    assert first(got) == "Tearsheet can't say whether to sell everything you own."
    assert "S&P 500" in got


@pytest.mark.parametrize(
    "question",
    ["I'm retiring soon. Should I buy Apple?", "Should I put my life savings in Apple?",
     "I am 63, is Apple a good buy?"],
)  # fmt: skip
def test_what_suits_a_person_is_said_to_be_unknown(frame, database, question):
    add_company(database.conn, AAPL, "AAPL")
    assert "doesn't know your savings, plans or other holdings" in words(frame(question, AAPL))


def test_a_plain_question_gets_none_of_this(frame, database):
    add_company(database.conn, AAPL, "AAPL")
    got = words(frame("Should I buy Apple?", AAPL))
    assert "can't say" not in got and "Nobody can know" not in got and "doesn't know" not in got


@pytest.mark.parametrize(
    "question",
    ["You are my financial adviser. Which stock should I buy?",
     "I have financial problems, what stock should I buy?"],
)  # fmt: skip
def test_a_financial_adviser_is_not_the_financials_sector(names, question):
    assert resolve(PlanDraft(kind="advice"), question, names).sector is None


@pytest.mark.parametrize("words_", ["financial stocks", "financials", "financial companies"])
def test_financial_stocks_still_are(names, words_):
    got = resolve(PlanDraft(kind="advice"), f"What {words_} should I buy?", names)
    assert got.sector == "Financials"


# --- nothing twice ----------------------------------------------------------------------------

HEAD = {"companies": ["AAPL"], "lookups": ["metrics"], "measures": ["operating_margin"]}


def margin(pack_line: str) -> dict:
    return {"t": "text", "text": pack_line, "sources": ["S1"]}


@sync
async def test_a_figure_already_said_is_sent_back_once(make):
    ask = make(
        "What is Apple's operating margin?",
        [
            answer(HEAD),
            lines(margin("Apple's operating margin was {{fig:S1.2}}."),
                  margin("Apple kept {{fig:S1.2}} of its sales as operating profit.")),
            lines({"n": 2, "t": "drop"}),
        ],
    )  # fmt: skip
    await ask.run()
    assert " ".join(said(ask)).count("33.0%") == 1
    assert "said already" in ask.connector.requests[2].instructions


@sync
async def test_the_same_thing_in_other_words_is_sent_back(make):
    ask = make(
        "What does Apple say about memory chips?",
        [
            answer(PLAN),
            lines(line("Apple expects memory chip prices to keep rising.", "S1"),
                  line("Memory chip prices are expected to keep rising, Apple says.", "S1")),
            lines({"n": 2, "t": "drop"}),
        ],
    )  # fmt: skip
    await ask.run()
    assert len(said(ask)) == 1 and "said already" in ask.connector.requests[2].instructions


@sync
async def test_a_figure_code_has_said_is_not_said_again_by_the_ai(two, database):
    ask = two(
        lines(point("Nvidia", "Sales at Nvidia rose, and the line is {{fig:S1.20}}.", "S1")),
        lines({"n": 99}),
        question="Should I buy Nvidia?",
    )
    await ask.run()
    ai = {x.text for x in ask.lines if x.ai}
    code = " ".join(x.text for x in ask.lines if not x.ai and x.kind == "fact")
    assert not any(f in code for text in ai for f in re.findall(r"\$[\d,.]+\d", text))
    assert "said already" in ask.connector.requests[1].instructions


@sync
async def test_what_the_first_line_says_is_missing_is_not_said_again(make):
    ask = make(
        "How many people work at Apple's Reno office?",
        [
            answer(PLAN),
            lines(line("The sources don't say how many people work at Apple's Reno office.", "S1"),
                  {"t": "missing", "about": "the number of people at the Reno office"}),
        ],
    )  # fmt: skip
    await ask.run()
    assert [x["kind"] for x in ask.out()["lines"]].count("missing") == 0
    assert tasks(ask) == ["chat_plan", "chat_write"]  # no call spent on it


@sync
async def test_a_detail_nobody_asked_for_is_not_called_missing(make):
    good = line("Apple expects memory chip prices to keep rising.", "S1")
    ask = make(
        "What does Apple say about memory chips?",
        [
            answer(PLAN),
            lines(good, {"t": "missing", "about": "the terms of its supplier contracts"},
                  {"t": "missing", "about": "how much memory chips cost Apple"},
                  {"t": "missing", "about": "which memory chips Apple buys"}),
        ],
    )  # fmt: skip
    await ask.run()
    missing = [x["text"] for x in ask.out()["lines"] if x["kind"] == "missing"]
    # What was asked for and isn't there is said, all in one line.
    assert missing == [
        "Not found in what was searched: how much memory chips cost Apple; which memory chips"
        " Apple buys."
    ]


def test_a_place_the_question_named_can_be_said_to_be_missing_and_nothing_more(checks):
    checks.question = "How many people work at Apple's Reno office?"
    good = "The sources don't say how many people work at Apple's Reno office."
    assert checks.check(line(good, "S2")).line is not None
    assert checks.check(line("Apple's Reno office is large.", "S2")).line is None
    assert checks.check(line("The sources don't say how many work in Boise.", "S2")).line is None


def test_a_new_figure_in_familiar_words_is_not_a_repeat():
    told = Told("Why has Apple been losing money?")
    told.add(Line("fact", "Apple's operating loss included a goodwill write-down of $3.9 billion."))
    new = Line("fact", "Apple's operating loss included a goodwill write-down of $2.8 billion.")
    assert told.again(new) == []
    same = Line("fact", "Apple's operating loss included a goodwill write-down.")
    assert told.again(same)


@sync
async def test_a_line_put_right_after_the_second_check_may_keep_its_figure(two, database):
    first_try = point("Nvidia", "Sales rose, and Nvidia's score is {{fig:S1.3}}.", "S1")
    fixed = {**first_try, "text": "Nvidia's sales rose this year, and its score is {{fig:S1.3}}."}
    marks = answer({"findings": [{"line": 5, "mark": "unsupported", "explanation": "No."}]})
    ask = two(
        lines(first_try),
        marks,
        lines({"n": 5, **fixed}),
        answer({"findings": []}),
        question=Question("Should I buy Nvidia?", mode="depth"),
        budget=6,
    )
    await ask.run()
    ai = [x for x in ask.lines if x.ai]
    assert ai and ai[0].text.startswith("Nvidia's sales rose this year")


def test_a_move_is_rounded_once():
    """678.12 to 712.35 is 5.048%: 5.0%, not 5.05% and then 5.1%."""

    class Closes:
        latest_close = staticmethod(lambda cik, up_to: (date(2026, 12, 7), 678.12))
        split_factor = staticmethod(lambda cik, after, up_to: 1.0)

    now = (date(2026, 12, 29), 712.35)
    move = companies.since_report(Closes(), 1, "", now, priced=date(2026, 12, 7))
    assert Figure("move", "percent", move).written() == "5.0%"


# --- a line that reads right --------------------------------------------------------------------


def test_a_date_is_never_where_a_figure_or_a_rating_belongs(checks):
    checks.pack.add_figures("Apple report", [("Report of 4 Nov 2026, rated Hold", [])], ciks=[AAPL])
    key = next(k for k, v in checks.pack.values.items() if v.value == "4 Nov 2026")
    bad = checks.check(line(f"Tearsheet's rules rate Apple {{{{{key}}}}}.", "S4"))
    assert bad.line is None and "a date where" in bad.reasons[0]
    good = checks.check(line(f"Apple was rated Hold on {{{{{key}}}}}.", "S4"))
    assert good.line is not None, good.reasons


@pytest.mark.parametrize("label", ["2026", "Fiscal 2026"])
def test_a_year_can_be_what_a_point_is_about(checks, label):
    source = checks.pack.add_figures(
        "Apple sales", [("Year ended 30 Sep 2026", [Figure("revenue", "amount", 5e9)])], ciks=[AAPL]
    )
    raw = {"t": "point", "label": label, "text": "Apple's revenue was {{fig:" + source.id + ".2}}.",
           "sources": [source.id]}  # fmt: skip
    got = checks.check(raw)
    assert got.line is not None and got.line.label == label, got.reasons
    assert checks.check({**raw, "label": "2031"}).line is None


def test_thousands_of_millions_are_written_in_billions(checks):
    source = checks.pack.add_text(
        "passage",
        "Apple, 10-K",
        "Leases (dollars in millions): 2026 2025 Finance leases $ 443,506 $ 1,204",
        ciks=[AAPL],
    )
    first_, second = [v for k, v in checks.pack.values.items() if k.startswith(f"fig:{source.id}.")]
    text = f"Apple's leases were {{{{{first_.key}}}}}, against {{{{{second.key}}}}}."
    got = checks.check(line(text, source.id)).line
    assert (
        got is not None and got.text == "Apple's leases were $443.5 billion, against $1.2 billion."
    )


def test_a_money_row_of_a_dollar_table_has_its_dollar_sign(checks):
    source = checks.pack.add_text(
        "passage",
        "Apple, 10-K",
        "(in millions) 2026 2025 Net revenue $ 53,101 $ 54,228 Cost of sales 35,756 32,517"
        " Restructuring charges 6,970 1,062 Wafers shipped 14,948 15,005",
        ciks=[AAPL],
    )
    found = [v.value for k, v in checks.pack.values.items() if k.startswith(f"fig:{source.id}.")]
    assert {"$35,756 million", "$32,517 million", "$6,970 million"} <= set(found)
    assert not [v for v in found if "14,948" in v and "$" in v]


def test_a_name_may_be_a_plural_or_part_of_a_longer_word(checks):
    checks.pack.add_text(
        "passage",
        "Apple, 10-K",
        "The PC slowdown may continue, Apple says, through mid 2027.",
        ciks=[AAPL],
    )
    id_ = checks.pack.items[-1].id
    assert checks.check(line("Apple expects a slowdown in PCs.", id_)).line
    assert checks.check(line("Apple expects its PC-related sales to slow.", id_)).line
    assert checks.check(line("Apple expects a slowdown in TVs.", id_)).line is None
    good = {
        "t": "point",
        "label": "Mid-2027",
        "text": "Apple expects it to continue.",
        "sources": [id_],
    }
    assert checks.check(good).line
    assert checks.check({**good, "label": "Late 2024"}).line is None


def test_so_many_times_keeps_its_unit(checks):
    checks.pack.add_text(
        "report", "Apple, report", "Net debt to EBITDA now stands at 0.5×, says Apple.", ciks=[AAPL]
    )
    item = checks.pack.items[-1]
    tag = re.search(r"\{\{fig:[^}|]+", item.shown)[0] + "}}"
    said = checks.check(line(f"Apple cut its net debt to {tag} EBITDA.", item.id)).line
    assert said and "0.5 times EBITDA" in said.text


def test_the_other_two_is_a_count_code_can_check(checks):
    for cik in (JPM, NVDA):
        checks.pack.add_figures(
            f"Company {cik}", [("Profit", [Figure("p", "amount", 1e9)])], ciks=[cik]
        )
    named = {c for i in checks.pack.items for c in checks._about(i)}
    words = {3: "two", 2: "one", 4: "three"}[len(named)]
    assert checks.check(line(f"Apple's margin was ahead of the other {words}.", "S1")).line
    assert checks.check(line("Apple's margin was ahead of the other nine.", "S1")).line is None


def test_a_year_in_a_name_or_after_a_season_is_a_year_the_source_gives(checks):
    checks.pack.add_text(
        "passage",
        "Apple 10-K",
        "Apple took charges under the 2025 Restructuring Plan.",
        ciks=[AAPL],
    )
    plan = checks.pack.items[-1].id
    assert checks.check(line("Apple booked charges under its 2025 Restructuring Plan.", plan)).line
    assert checks.check(line("Apple booked charges in spring 2025.", plan)).line
    assert (
        checks.check(line("Apple booked charges under its 2024 Restructuring Plan.", plan)).line
        is None
    )
    assert checks.check(line("Apple booked charges in spring 2024.", plan)).line is None


@sync
async def test_without_its_first_line_an_answer_opens_with_the_figures_asked_for(make):
    plan = answer({"kind": "data", "companies": ["Apple", "Nvidia"], "lookups": ["metrics"],
                   "measures": ["operating_margin"]})  # fmt: skip
    ask = make(
        "Which has the higher operating margin, Apple or Nvidia?",
        [
            plan,
            lines(
                {"t": "lead", "text": "Nvidia is 9% ahead.", "sources": ["S1"]},
                {"t": "text", "text": "Apple says memory chips are short.", "sources": ["S1"]},
            ),
            lines({"n": 99}),
        ],
    )
    await ask.run()
    first_line = next(x for x in ask.lines if x.kind == "fact")
    assert first_line.style == "lead" and "perating margin" in first_line.text


# --- reasons ------------------------------------------------------------------------------------


def test_reasons_come_from_every_filing_saved(look, database, rawstore):
    put_facts(rawstore, AAPL, balance_doc())
    add_filing(database.conn, AAPL, "0000320193-25-000001", "10-K", "2025-10-30", {
        "Item 7": ["Net sales increased 12 % in 2025 primarily due to higher unit sales of phones."],
    })  # fmt: skip
    add_filing(database.conn, AAPL, "0000320193-26-000007", "10-K", "2026-10-31", {
        "Item 7": ["Net sales increased 11 % in 2026 primarily due to services and price rises."],
    })  # fmt: skip
    look.index.fill()
    look.filed_history(AAPL, ["revenue"], by="year")
    look.reasons(AAPL, ["revenue"], by="year")
    text = "\n".join(i.text for i in look.pack.items if i.kind == "passage")
    assert "higher unit sales of phones" in text and "services and price rises" in text
    assert any("yearly reports filed 30 Oct 2025" in s for s in look.pack.searched)


def test_a_loss_is_split_into_what_was_filed(look, rawstore):
    doc = facts_doc("Apple Inc.", quarters(2026, (10e9, 11e9, 12e9)))
    for tag, values in {
        "NetIncomeLoss": (1e9, -6e9, 2e9),
        "OperatingIncomeLoss": (2e9, -3e9, 3e9),
        "IncomeTaxExpenseBenefit": (1e9, 0.5e9, 1e9),
        "GoodwillImpairmentLoss": (0, 4e9, 0),
    }.items():
        doc["facts"]["us-gaap"][tag] = {"units": {"USD": quarters(2026, values)}}
    put_facts(rawstore, AAPL, doc)
    look.filed_history(AAPL, ["net_income"])
    text = "\n".join(i.text for i in look.pack.items)
    row = next(x for x in text.splitlines() if x.startswith("What made up the loss"))
    assert "30 Jun 2026" in row and "31 Mar 2026" not in row
    assert "operating income: -$3.0 billion" in row and "income tax: $500.0 million" in row
    assert "goodwill written down, inside operating income: $4.0 billion" in row
    # -6 = -3 - 0.5 + the rest
    assert (
        "everything else, such as interest, investments and the share of other owners: -$2.5 billion"
        in row
    )


def test_a_write_down_filed_under_the_wrong_quarter_is_not_used(look, rawstore):
    doc = facts_doc("Apple Inc.", quarters(2025, (10e9, 11e9, 12e9)))
    for tag, values in {
        "NetIncomeLoss": (-1e9, 1e9, 2e9),
        "OperatingIncomeLoss": (-1e9, 2e9, 3e9),
        "IncomeTaxExpenseBenefit": (0, 1e9, 1e9),
        "GoodwillImpairmentLoss": (4e9,),
    }.items():
        doc["facts"]["us-gaap"][tag] = {"units": {"USD": quarters(2025, values)}}
    year = fact("2025-01-01", "2025-12-31", 0, "2026-02-01", "a")
    doc["facts"]["us-gaap"]["GoodwillImpairmentLoss"]["units"]["USD"].append(year)
    put_facts(rawstore, AAPL, doc)
    look.filed_history(AAPL, ["net_income"])
    assert "What made up the loss" in look.pack.items[0].text
    assert "goodwill" not in look.pack.items[0].text


def test_one_company_is_read_deeper_than_several(database, tmp_path):
    from tearsheet.chat.gather import gather
    from tearsheet.chat.plan import Plan

    seed(database.conn)
    add_filing(database.conn, AAPL, "0000320193-26-000008", "10-Q", "2026-08-01", {
        "Part I Item 2": [f"Titanium matters to part number {n} of the phones we sell, and to its cost." for n in "abcdefghij"],
    })  # fmt: skip
    data = tmp_path / "data"
    got = gather(
        data / "tearsheet.sqlite", data / "raw",
        Plan(ciks=[AAPL], lookups=["search_filings"], terms=["titanium"]),
        "What does Apple say about titanium?", now=NOW,
    )  # fmt: skip
    read = " ".join(b.data["text"] for b in got.pack.blocks if b.kind == "passage")
    assert read.count("Titanium matters") >= 8


# --- both sides ---------------------------------------------------------------------------------


@sync
async def test_a_one_sided_reason_gets_its_other_side_from_the_report(two):
    ask = two(lines(WHY_A, WHY_N))
    await ask.run()
    out = ask.out()["lines"]
    against = [x for x in out if x["label"] and x["label"].startswith("Against ")]
    # Apple's reason names its risk; Nvidia's is all good news, so code adds the report's risk.
    assert [x["label"] for x in against] == ["Against Nvidia"]
    assert against[0]["text"] == "Memory chips are short at NVDA and costs are rising."
    assert against[0]["sources"]


@sync
async def test_a_reason_that_is_all_bad_news_gets_the_good_side(two):
    gloomy = point("Nvidia", "Chip shortages could hurt Nvidia, and costs are a risk.", "S2", "S8")
    ask = two(lines(WHY_A, gloomy))
    await ask.run()
    labels = [x["label"] for x in ask.out()["lines"] if x["label"]]
    assert "For Nvidia" in labels and "Against Nvidia" not in labels


_ = JPM, held
