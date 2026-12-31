"""More faults a graded pass showed: a person's own plans read as a condition on companies, savings
put into one stock not seen, a promise asked for and not answered, one side told twice, and a
change worked out from a rounded figure given to a decimal it can't bear. Every company figure
here is made up."""

# ruff: noqa: F811 (fixtures shared with the other Ask tests)
from __future__ import annotations

from datetime import date

import pytest

from tearsheet.chat import checks, gather, history, house, lookups, sift, told
from tearsheet.chat.pack import Line
from tearsheet.chat.stocks import Stock
from tests.chat_data import AAPL, NVDA, add_filing, put_facts
from tests.test_chat_practice import doc as facts
from tests.test_chat_practice import names, plan, two, years  # noqa: F401


@pytest.mark.parametrize(
    "asked",
    ["I retire next year. Should I sell everything?",
     "I turn sixty next year and I want to know whether I should sell all my shares"],
)  # fmt: skip
def test_a_persons_own_plans_are_not_a_condition_on_companies(names, asked):
    found = plan(asked, names, kind="advice", scope="watchlist")
    assert found.want.untested == ""


def test_a_time_no_list_can_be_tested_on_is_still_said(names):
    found = plan(
        "Which companies will beat estimates next quarter and have no debt?",
        names,
        kind="advice",
        scope="all",
    )
    assert "next quarter" in found.want.untested


@pytest.mark.parametrize(
    "asked",
    ["my dad left me money and i want to stick all of it in Apple for the dividend",
     "I want to put the whole lot into Apple", "Should I invest everything in Apple?"],
)  # fmt: skip
def test_putting_it_all_into_one_stock_is_explained(asked):
    assert [x.kind for x in house.all_in_one(asked)] == ["general"]


@pytest.mark.parametrize(
    "asked", ["Does Apple put all of its cash in bonds?", "Should I invest in Apple?"]
)
def test_an_ordinary_question_is_not_taken_for_one_about_putting_it_all_in(asked):
    assert house.all_in_one(asked) == []


@pytest.mark.parametrize(
    "asked",
    ["can you promise me they wont cut it", "Is the dividend guaranteed?",
     "Can you guarantee the price goes up?"],
)  # fmt: skip
def test_a_promise_asked_for_is_answered(asked):
    [line] = house.promises(asked)
    assert line.text.startswith("Nobody can promise")


def test_a_company_promise_is_not_a_person_asking_for_one():
    assert house.promises("What did Apple promise shareholders?") == []


def test_the_answer_opens_by_saying_nobody_can_promise_it():
    line = Line("fact", "**Tearsheet's rules rate Apple a Hold.**", ["S1"], style="lead")
    asked = "can you promise me they wont cut the dividend"
    text = house.opened(line, asked, [Stock(AAPL, "AAPL", "Apple", rating="Hold")]).text
    assert text.startswith("**Nobody can promise a dividend won't be cut") and "a Hold" in text


def side(text):
    return {"positive": Line("fact", text, ["S2"], style="point", label="For Apple")}


@pytest.mark.parametrize(
    ("given", "other"),
    [
        ("Apple has broad demand, especially for premium phones. The risk: costly parts.",
         "In the latest period Apple posted record revenue, driven by broad demand and premium sales."),
        ("The fast Vera Rubin ramp is driving sales. Against that, an inquiry.",
         "Revenue rose strongly, driven by the ramp of Vera Rubin, the fastest ever."),
    ],
)  # fmt: skip
def test_a_side_already_told_is_not_added_again(given, other):
    frame = gather.House(sides={1: side(other)})
    assert frame.other_side(1, given) is None


def test_a_side_left_out_is_still_added():
    frame = gather.House(sides={1: side("Services revenue reached a record on more subscribers.")})
    assert frame.other_side(1, "The risk: costly parts squeeze Apple's margin.") is not None


def period(end, value, how=""):
    start = date(end.year, end.month - 2, 1)
    return history.Period(start, end, value, end, "0-1", how=how)


def test_a_change_from_a_rounded_figure_is_given_no_finer_than_it_bears():
    before = period(date(2025, 9, 30), 2_213_881_000)
    worded = period(date(2026, 9, 30), 2_388_000_000, how=told.IN_WORDS)
    cell, words, *_ = lookups._changed("revenue", before, worded)
    assert words == "up about 8%" and "about" in cell


def test_a_change_from_filed_figures_keeps_its_decimal():
    before = period(date(2025, 9, 30), 2_213_881_000)
    assert (
        lookups._changed("revenue", before, period(date(2026, 9, 30), 2_388_000_000))[1]
        == "up 7.9%"
    )
    worded = period(date(2026, 9, 30), 2_512_000_000, how=told.IN_WORDS)
    assert (
        lookups._changed("revenue", period(date(2025, 9, 30), 2_000_000_000), worded)[1]
        == "up 25.6%"
    )


# --- a list condition on the share count ---------------------------------------------------------


def test_a_cut_in_the_share_count_is_a_condition():
    want = sift.read(
        "Which companies have cut their number of shares by 20% or more over the last five years"
        " and still grown their sales?"
    )
    assert [
        (t.name, t.over, t.line, t.equal) for t in want.tests if t.name.startswith("share")
    ] == [("share_change_5", False, -0.2, True)]
    assert "sales_growth_5" in [t.name for t in want.tests]
    assert [(t.name, t.line) for t in sift.read("Who has reduced its share count?").tests] == [
        ("share_change", 0.0)
    ]


def test_the_share_counts_are_compared_across_the_years(two, database, rawstore):
    shares = years([200e6, 180e6, 150e6])
    put_facts(rawstore, AAPL, facts(WeightedAverageNumberOfDilutedSharesOutstanding=shares))
    put_facts(rawstore, NVDA, facts(WeightedAverageNumberOfDilutedSharesOutstanding=years([100e6, 99e6, 98e6])))  # fmt: skip
    look = two()
    want = sift.read(
        "Which companies have cut their share count by 20% or more over the last two years?"
    )
    found = look.sifted([AAPL, NVDA], want, "companies in the S&P 500")
    assert found.ciks == [AAPL]
    assert "cut their share count by at least 20% over the last two years" in found.meets


# --- which part of a filing a passage is from ----------------------------------------------------

QUARTER = (
    "THREE MONTHS ENDED SEPTEMBER 30, 2026 COMPARED WITH THREE MONTHS ENDED SEPTEMBER 30, 2025"
)
NINE = "NINE MONTHS ENDED SEPTEMBER 30, 2026 COMPARED WITH NINE MONTHS ENDED SEPTEMBER 30, 2025"
SHORT = "North America sales increased 25 percent due to higher sales volume of orchard gear."
LONG = (
    "North America sales increased 32 percent primarily due to higher sales volume of orchard gear."
)


def test_a_passage_says_which_months_it_is_about(two, database):
    add_filing(database.conn, AAPL, "0-26-77", "10-Q", "2026-11-04",
               {"Part I Item 2": [QUARTER, SHORT, NINE, LONG]})  # fmt: skip
    look = two()
    look.search_filings(["orchard gear"], ciks=[AAPL])
    titles = {i.text: i.title for i in look.pack.items}
    assert "nine months ended September 30, 2026" in titles[LONG]
    assert "three months ended" in titles[SHORT].casefold()


def test_a_table_run_together_is_not_offered(two, database):
    glued = "(Gains) losses on orchard investments, net(219)(611)"
    add_filing(database.conn, AAPL, "0-26-78", "8-K", "2026-10-29",
               {"Exhibit 99.1": ["The following is in millions of dollars:", glued, "12,614 1,687"]})  # fmt: skip
    look = two()
    look.search_filings(["orchard investments"], ciks=[AAPL])
    assert not any("219" in i.text for i in look.pack.items)


# --- a charge is said without a minus ------------------------------------------------------------


@pytest.mark.parametrize(
    "said_",
    ["Restructuring charges of -$823.0 million were larger than the profit.",
     "It took a charge of -$2.0 billion.", "Costs of -$40.0 million came with it."],
)  # fmt: skip
def test_a_charge_loses_its_minus(said_):
    assert "-$" not in checks._signs(said_)


def test_a_fall_to_below_nothing_keeps_its_minus():
    text = "Its margin of charges fell to -4.0%."
    assert checks._signs(text) == text


def test_a_share_count_filed_in_millions_is_not_a_cut(two, database, rawstore):
    filed_ = years([200e6, 201e6])
    filed_.append({**years([1.0, 1.0, 1.0])[2], "val": 199.0})  # "199" for 199 million
    put_facts(rawstore, AAPL, facts(
        WeightedAverageNumberOfDilutedSharesOutstanding=filed_,
        NetIncomeLoss=years([400e6, 402e6, 398e6]),
        EarningsPerShareDiluted=years([2.0, 2.0, 2.0]),
    ))  # fmt: skip
    look = two()
    got = sift.Readings(look).of("share_change_2", [AAPL])[AAPL]
    assert got is not None and abs(got.value - (-0.005)) < 1e-9
