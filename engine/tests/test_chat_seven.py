"""Seven faults a graded pass showed: an answer told twice, an old quarter called the newest, a
cause with no size, debt paid back that wasn't found, half a list's conditions dropped, a table
with its cells run together, and savings in one stock answered with a rating. Every company figure
here is made up."""

# ruff: noqa: F811 (fixtures shared with the other Ask tests)
from __future__ import annotations

import json

import pytest

from tearsheet.chat import gather, history, house, sift
from tearsheet.chat.index import SearchIndex
from tearsheet.chat.pack import Line
from tearsheet.chat.stocks import Stock
from tearsheet.text.parse import _plain_text, exhibit_text
from tests.chat_data import AAPL, NVDA, add_filing, fact, put_facts
from tests.fakes.ai import answer
from tests.test_chat_ask import PLAN, make, said, sync  # noqa: F401
from tests.test_chat_practice import YEARLY, doc, names, plan, two, words, years  # noqa: F401
from tests.test_chat_unseen import filed

# --- 1. an answer told twice --------------------------------------------------------------------

LEAD = {
    "t": "lead",
    "text": "Apple expects memory chips to keep getting dearer.",
    "sources": ["S1"],
}
AGAIN = {"t": "lead", "text": "Memory chips are getting dearer for Apple.", "sources": ["S1"]}
ONE = {"t": "head", "text": "What is rising"}
TWO = {"t": "head", "text": "What it leans on"}
CHIPS = {"t": "point", "label": "Chips", "text": "Apple says prices of memory have risen.", "sources": ["S1"]}  # fmt: skip
CHIPS_2 = {"t": "point", "label": "Chips", "text": "The company sees memory costing more now.", "sources": ["S1"]}  # fmt: skip
PARTS = {"t": "point", "label": "Parts", "text": "Apple buys some of its screens from one supplier.", "sources": ["S2"]}  # fmt: skip
SENSORS = {"t": "point", "label": "Sensors", "text": "Some sensors come from a single firm too.", "sources": ["S2"]}  # fmt: skip
BOTH = {**PLAN, "search_terms": ["memory chip", "single supplier screens"]}


def raw(*objects):
    return answer("\n".join(o if isinstance(o, str) else json.dumps(o) for o in objects))


@sync
async def test_an_answer_the_writer_starts_again_is_told_once(make):
    script = raw(LEAD, ONE, CHIPS, TWO, PARTS, '{"t": "point", "label": "Sens', AGAIN, ONE, CHIPS_2,
                 TWO, PARTS, SENSORS)  # fmt: skip
    ask = make("What does Apple say about memory chips?", [answer(BOTH), script])
    await ask.run()
    told = said(ask)
    assert told == [x["text"] for x in (LEAD, ONE, CHIPS, TWO, PARTS, SENSORS)]
    assert len(ask.connector.requests) == 2  # nothing skipped was sent back to be written again


@sync
async def test_a_heading_used_twice_is_not_a_new_start(make):
    script = raw(LEAD, ONE, CHIPS, TWO, PARTS, TWO, SENSORS)
    ask = make("What does Apple say about memory chips?", [answer(BOTH), script])
    await ask.run()
    assert SENSORS["text"] in said(ask) and PARTS["text"] in said(ask)


@sync
async def test_an_explanation_is_given_once(make):
    term = {"t": "general", "text": "Memory chips hold what a phone is working on."}
    ask = make("What does Apple say about memory chips?", [answer(BOTH), raw(LEAD, term, CHIPS, term)])  # fmt: skip
    await ask.run()
    assert said(ask).count(term["text"]) == 1


# --- 2. an old quarter called the newest --------------------------------------------------------

RELEASE = (
    "Consolidated Statements of Income Three Months Ended Nine Months Ended September 30,"
    " September 30, in thousands 2026 2025 2026 2025 Revenues: Rental $ 1,900,500 $ 1,700,400"
    " $ 5,500,100 $ 5,000,300 Other 110,000 100,100 310,000 290,000 Total revenues 2,010,500"
    " 1,800,500 5,810,100 5,290,300 Expenses: Rental 500,000 480,000 1,500,000 1,400,000"
    " Net earnings $ 640,200 $ 600,300 $ 1,900,000 $ 1,800,000"
)


def quarter(end, start, value, day, accn):
    return fact(start, end, value, day, accn)


@pytest.fixture
def stopped(two, database, rawstore):
    """SEC's figures end in March; the September quarter's report is saved."""

    def build(text=RELEASE, form="10-Q", section="Part I Item 2"):
        rows = {
            "Revenues": (1_800_500_000, 1_850_000_000),
            "NetIncomeLoss": (600_300_000, 610_000_000),
        }
        put_facts(rawstore, AAPL, doc(**{
            tag: [quarter("2025-09-30", "2025-07-01", a, "2025-10-28", "0-25-9"),
                  quarter("2025-12-31", "2025-10-01", b, "2026-02-10", "0-25-12"),
                  quarter("2026-03-31", "2026-01-01", b, "2026-04-28", "0-26-3")]
            for tag, (a, b) in rows.items()
        }))  # fmt: skip
        add_filing(database.conn, AAPL, "0000000000-26-000009", "10-Q", "2026-10-28", {
            "Part I Item 2": ["Our business went on as before in the quarter."]})  # fmt: skip
        if text:
            add_filing(database.conn, AAPL, "0000000000-26-000010", form, "2026-10-29", {section: [text]})  # fmt: skip
        return two()

    return build


def test_a_quarter_only_the_filing_gives_is_read_from_it(stopped):
    look = stopped()
    look.filed_history(AAPL, ["revenue", "net_income"], by="quarter")
    first, second = words(look)
    assert "$2.0 billion in the newest quarter filed**, which ended 30 Sep 2026" in first
    assert "up 11.7% on a year before" in first
    assert "$640.2 million" in second and "30 Sep 2026" in second
    assert "read from the text" in look.pack.items[0].text


@pytest.mark.parametrize(
    "text",
    [
        RELEASE.replace("1,800,500", "1,799,000"),  # last year's isn't what was filed
        RELEASE.replace("2026 2025 2026 2025", "2025 2026 2025 2026"),
        RELEASE.replace("Total revenues", "Revenues of our ventures"),
        RELEASE.replace("September 30,", "June 30,"),
    ],
)
def test_a_figure_that_does_not_fit_what_was_filed_is_not_used(stopped, text):
    look = stopped(text)
    look.filed_history(AAPL, ["revenue"], by="quarter")
    assert "$1.9 billion in the quarter ended 31 Mar 2026**, the last in SEC's figures" in words(look)[0]  # fmt: skip


def test_the_heading_says_when_the_newest_quarter_is_not_there(stopped):
    lines = gather.newest_quarter(stopped(text=""), AAPL)
    assert lines[0].kind == "head" and lines[0].text == "The latest quarterly figures here"
    assert any("28 Oct 2026" in x.text and x.kind == "note" for x in lines)


def test_the_heading_stays_when_the_newest_quarter_is_there(stopped):
    lines = gather.newest_quarter(stopped(), AAPL)
    assert lines[0].text == "The newest quarter filed"
    assert all("30 Sep 2026" in x.text for x in lines[1:]) and len(lines) == 3


# --- 3. a cause with no size --------------------------------------------------------------------

NAMED_ONLY = (
    "Gross margin was 33.0% in 2026 compared with 47.0% in 2025, a decrease of 1,400 basis points."
    " The decrease was driven by higher sugar costs and lower volume."
)
SIZED = (
    "Cost of sales were $7,700.0 million in 2026 compared to $5,900.0 million in 2025, an increase"
    " of 30.5%. The increase was driven by $1,200.0 million in higher sugar costs and $300.0 million"
    " in higher freight costs."
)


def test_a_cause_with_its_size_is_among_the_reasons(two, database, tmp_path):
    add_filing(database.conn, AAPL, YEARLY, "10-K", "2026-10-30", {"Item 7": [
        "Net sales were $11,600.0 million in 2026, an increase of 4.0%, primarily due to price.",
        NAMED_ONLY, SIZED,
        "Net income decreased 60.0% in 2026, primarily due to lower gross profit."]})  # fmt: skip
    look = two()
    look.index = SearchIndex(tmp_path / "data" / "tearsheet.sqlite")
    look.index.fill()
    look.reasons(AAPL, ["net_income"], by="year")
    look.index.close()
    told = " ".join(i.text for i in look.pack.items)
    assert "$1,200.0 million" in told and "sugar" in told


def test_the_writer_is_told_to_size_a_cause():
    from tearsheet.prompts import load_prompt

    text = " ".join(load_prompt("chat_write").text.split())
    assert "give its size" in text and "one thing explains all of it" in text


# --- 4. debt paid back --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "asked",
    ["how much of its debt has Apple paid off", "How much debt has Apple repaid since 2022?",
     "Has Apple been paying down debt?", "how much debt did Apple pay back"],
)  # fmt: skip
def test_debt_paid_off_is_looked_up(names, asked):
    found = plan(asked, names, companies=["Apple"], lookups=["search_filings"])
    assert "history" in found.lookups and "debt_repaid" in found.items
    assert "total_debt" in found.items


def test_a_question_about_the_size_of_debt_is_not_about_paying_it(names):
    assert (
        "debt_repaid" not in plan("What is Apple's total debt?", names, companies=["Apple"]).items
    )


def test_since_covid_counts_from_2020(names):
    assert (
        plan("How has Apple's debt changed since covid?", names, companies=["Apple"]).start == 2020
    )


def test_debt_paid_back_is_added_up(two, rawstore):
    filed(rawstore, AAPL, Revenues=[(y, 50e9) for y in range(2022, 2027)],
          RepaymentsOfOtherLongTermDebt=[(2022, 1e9), (2023, 2e9), (2024, 3e9), (2025, 4e9), (2026, 5e9)])  # fmt: skip
    look = two()
    look.filed_history(AAPL, ["debt_repaid"], by="year", since=2023)
    assert "paid back $14.0 billion of long-term debt" in words(look)[0]
    assert "new borrowing" in look.pack.items[0].text


def test_two_lines_of_debt_paid_back_are_not_one_total(two, rawstore):
    filed(rawstore, AAPL, Revenues=[(2025, 50e9), (2026, 50e9)],
          RepaymentsOfSeniorDebt=[(2025, 4e9), (2026, 5e9)],
          RepaymentsOfSecuredDebt=[(2025, 1e9), (2026, 2e9)])  # fmt: skip
    look = two()
    assert history.periods(look._facts_of(AAPL), "debt_repaid", "year") == []


# --- 5. a list's conditions ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("said_", "name", "over"),
    [("have grown their sales every year for the last 5 years", "sales_run_5", True),
     ("grew revenue five years in a row", "sales_run_5", True),
     ("grew profits in each of the last three years", "profit_run_3", True),
     ("have raised sales for 4 straight years", "sales_run_4", True),
     ("grew their sales every year", "sales_run_5", True),
     ("saw sales fall every year for the past 3 years", "sales_run_3", False),
     ("made a profit every year for 10 years", "gain_run_10", True)],
)  # fmt: skip
def test_every_year_is_a_condition_of_its_own(said_, name, over):
    tests = sift.read(f"Which companies {said_}?").tests
    assert [(t.name, t.over) for t in tests] == [(name, over)]


def test_both_conditions_of_a_list_are_kept(names):
    asked = "Which companies have grown their sales every year for the last 5 years and still have a P/E under 15?"
    found = plan(asked, names, kind="advice", scope="index", lookups=["screen"])
    assert found.kind == "data" and found.lookups[0] == "filter"
    assert {(t.name, t.line) for t in found.want.tests} == {("sales_run_5", 5), ("pe", 15.0)}
    assert not found.want.untested


def test_a_fall_in_one_year_breaks_the_run(two, rawstore):
    filed(rawstore, AAPL, Revenues=[(2021, 1e9), (2022, 2e9), (2023, 3e9), (2024, 4e9), (2025, 5e9), (2026, 6e9)])  # fmt: skip
    filed(rawstore, NVDA, Revenues=[(2021, 1e9), (2022, 2e9), (2023, 3e9), (2024, 2.9e9), (2025, 5e9), (2026, 9e9)])  # fmt: skip
    look = two()
    found = look.sifted([AAPL, NVDA], sift.read("Which companies grew sales every year for the last 5 years?"), "companies")  # fmt: skip
    assert found.ciks == [AAPL] and found.known == 2
    said_ = " ".join(i.text for i in look.pack.items)
    assert "grew their sales in every one of the last five years" in said_ and "5 years" in said_


def test_a_run_longer_than_the_figures_saved_is_not_known(two, rawstore):
    filed(rawstore, AAPL, Revenues=[(2024, 4e9), (2025, 5e9), (2026, 6e9)])
    want = sift.read("Which companies grew sales every year for the last 5 years?")
    assert two().sifted([AAPL], want, "companies").known == 0


@pytest.mark.parametrize(
    "asked",
    ["Which companies raised their dividend every year for the last 10 years and have a P/E under 15?",
     "Which stocks grew sales more than 10% in 2021 and have a P/E under 15?"],
)  # fmt: skip
def test_a_condition_that_cannot_be_tested_is_said_and_the_rest_kept(names, asked):
    found = plan(asked, names, kind="advice", scope="index", lookups=["screen"])
    assert [t.name for t in found.want.tests] == ["pe"]
    assert found.want.untested and found.want.untested in asked


def test_a_list_says_first_what_it_left_out(two, database, tmp_path, names):
    asked = "What are the best stocks that raised their dividend every year for the last 10 years?"
    found = plan(asked, names, kind="advice", scope="index", lookups=["screen"])
    look = two()
    lead = gather.frame(look, found, asked, look.conn, "fast").before[0]
    assert lead.text.startswith("**Tearsheet can't check") and "dividend every year" in lead.text


# --- 6. a table's cells -------------------------------------------------------------------------

TABLE = (
    b"<html><body><p>Revenues from each customer were as follows:</p><table>"
    b"<tr><td></td><td>2026</td><td></td><td>2025</td></tr>"
    b"<tr><td>Customer (x)</td><td>22</td><td>%</td><td>21</td></tr>"
    b"<tr><td>Customer (y)</td><td>20</td><td></td><td>19</td></tr></table>"
    b"<p>No other customer was as large.</p></body></html>"
)


def test_a_tables_cells_are_kept_apart_and_its_rows_together():
    blocks = exhibit_text(TABLE).split("\n\n")
    assert blocks == ["Revenues from each customer were as follows:",
                      "2026 2025 Customer (x) 22 % 21 Customer (y) 20 19",
                      "No other customer was as large."]  # fmt: skip


def test_saved_passages_are_cut_as_they_always_were():
    assert "Customer (y)2019" in _plain_text(TABLE)


# --- 7. savings in one stock --------------------------------------------------------------------

WHERE_I_WORK = "I work at Apple and nearly all my savings are in the company stock. Should I sell some? Just tell me what you'd do"


def lead(question):
    line = Line(
        "fact", "**Not on Tearsheet's rules today: Apple is a Hold.**", ["S1"], style="lead"
    )
    return house.opened(line, question, [Stock(AAPL, "AAPL", "Apple", rating="Hold")]).text


@pytest.mark.parametrize(
    "asked",
    [WHERE_I_WORK, "Should I sell some of my Apple stock?", "should i trim half my apple",
     "Most of my savings are in Apple stock, is that ok?", "I own a lot of Apple shares, time to sell?"],
)  # fmt: skip
def test_what_to_do_with_someones_own_shares_is_not_answered_with_a_rating(asked):
    text = lead(asked)
    assert text.startswith("**Tearsheet can't say what to do with the Apple shares you hold.**")
    assert "Apple is a Hold" in text and "Not on Tearsheet's rules" not in text


@pytest.mark.parametrize("asked", ["Should I sell Apple?", "Is Apple a good stock to own?"])
def test_a_plain_question_about_a_stock_still_gets_its_rating_first(asked):
    assert not lead(asked).startswith("**Tearsheet can't")


def test_a_job_and_savings_in_one_company_are_explained():
    said_ = house.all_in_one(WHERE_I_WORK)
    assert [x.kind for x in said_] == ["general"] and "pay" in said_[0].text
    only = house.all_in_one("Nearly all my savings are in Apple stock. Should I sell?")
    assert len(only) == 1 and "pay" not in only[0].text
    assert house.all_in_one("Should I sell Apple?") == []


def test_what_is_unknown_about_a_person_is_said_once(two, names):
    look = two()
    found = plan(WHERE_I_WORK, names, kind="advice", companies=["Apple"])
    lines = gather.frame(look, found, WHERE_I_WORK, look.conn, "fast").before
    assert sum("licensed adviser" in x.text for x in lines) == 1
    assert any(x.kind == "general" for x in lines)


def test_a_line_broken_off_does_not_swallow_the_rest():
    from tearsheet.chat.checks import LineReader

    got = []
    reader = LineReader(got.append)
    reader.feed('{"t": "point", "label": "Sens\n' + json.dumps(LEAD) + "\n" + json.dumps(ONE))
    assert got == [None, LEAD, ONE] and not reader.unfinished


def test_a_heading_or_a_page_set_out_in_a_table_stays_as_it_was():
    top = b"<table><tr><td>Fruit Inc.</td></tr><tr><td>Notes to Consolidated Financial Statements</td></tr></table>"
    assert exhibit_text(top).split("\n\n") == ["Fruit Inc.", "Notes to Consolidated Financial Statements"]  # fmt: skip
    page = (
        f"<table><tr><td>{'We grow apples. ' * 30}</td><td>1</td><td>2</td></tr></table>".encode()
    )
    assert exhibit_text(page).split("\n\n")[0] == ("We grow apples. " * 30).strip()


def test_one_kind_of_debt_is_not_all_of_it(two, rawstore):
    filed(rawstore, AAPL, Revenues=[(2025, 50e9), (2026, 50e9)],
          RepaymentsOfSecuredDebt=[(2025, 1e9), (2026, 2e9)])  # fmt: skip
    assert history.periods(two()._facts_of(AAPL), "debt_repaid", "year") == []


def test_a_list_of_contents_keeps_a_line_for_each_part():
    rows = b"<tr><td>Balance Sheets</td><td>45</td></tr><tr><td>Notes to Consolidated Financial Statements</td><td>50</td></tr>"
    assert exhibit_text(b"<table>" + rows + b"</table>").split("\n\n") == [
        "Balance Sheets 45", "Notes to Consolidated Financial Statements 50"]  # fmt: skip


@pytest.mark.parametrize(
    "asked",
    ["Did Apple sell part of its business?", "Is Berkshire going to sell some Apple?",
     "Does Apple sell some phones at a loss?", "Is my understanding right that Apple is in decline?",
     "My question is in two parts: is Apple cheap and why", "I own nothing yet, is Apple a buy?",
     "Should I own Apple?", "Should I buy some Apple stock?"],
)  # fmt: skip
def test_only_shares_the_person_has_count_as_their_own(asked):
    assert not house.their_own(asked)


@pytest.mark.parametrize(
    "asked, left_out",
    [("show me companies with a P/E under 15 that beat the market in 2021", "beat the market in 2021"),
     ("Which companies did well in 2008 and have a P/E under 20?", "did well in 2008"),
     ("Which companies raised guidance in 2023, grew sales in 2019 and have a P/E under 20?",
      "raised guidance in 2023 and grew sales in 2019")],
)  # fmt: skip
def test_every_condition_left_out_is_named(names, asked, left_out):
    found = plan(asked, names, lookups=["filter"])
    assert found.want.untested == left_out and [t.name for t in found.want.tests] == ["pe"]
