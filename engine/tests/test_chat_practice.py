"""The kinds of mistake a round of practice questions showed: sales by part, conditions on a list,
two ends of a list, figures side by side, the causes of a change, and how ratings are made.
Every company figure here is made up."""

# ruff: noqa: F811 (fixtures shared with the other Ask tests)
from __future__ import annotations

import pytest

from tearsheet.chat import history
from tearsheet.chat.advice import asked_side
from tearsheet.chat.names import Names
from tearsheet.chat.plan import PlanDraft, resolve
from tests.chat_data import (
    AAPL,
    NVDA,
    add_company,
    add_filing,
    add_measure,
    fact,
    facts_doc,
    lookups,
    put_facts,
)
from tests.test_chat_unseen import filed

YEARLY = "0000000000-26-000001"


def years(values, *, start=2024, filed_in="10-30", restated=None):
    """Years to September, each filed that October; `restated` files them all again on a day."""
    out = []
    for n, v in enumerate(values):
        y = start + n
        out.append(fact(f"{y - 1}-10-01", f"{y}-09-30", v, f"{y}-{filed_in}", f"0-{y % 100}-1"))
        if restated:
            out.append(fact(f"{y - 1}-10-01", f"{y}-09-30", restated[1][n], restated[0], "0-26-9"))
    return out


def doc(**tags):
    out = facts_doc("Test", [])
    out["facts"]["us-gaap"] = {
        tag: {
            "units": {
                "shares" if "Shares" in tag else "USD/shares" if "PerShare" in tag else "USD": rows
            }
        }
        for tag, rows in tags.items()
    }
    return out


@pytest.fixture
def two(database, tmp_path):
    add_company(database.conn, AAPL, "AAPL", price=250.0)
    add_company(database.conn, NVDA, "NVDA", price=100.0)

    def build(question=""):
        look = lookups(database, tmp_path)
        look.question = question
        return look

    return build


@pytest.fixture
def names(two, database):
    return Names(database.conn)


def words(look):
    return [b.words for b in look.pack.blocks if b.words]


def table(look):
    return next(b.data["rows"] for b in look.pack.blocks if b.kind == "table")


def plan(question, names, **draft):
    return resolve(PlanDraft(**draft), question, names)


# --- a figure's years, in today's shares --------------------------------------------------------


def test_earnings_per_share_before_a_split_are_in_todays_shares(two, database, rawstore):
    # Ten new shares for one in 2026: the years before were filed at ten times today's size.
    put_facts(rawstore, AAPL, doc(
        NetIncomeLoss=years([10e9, 12e9, 15e9]),
        EarningsPerShareDiluted=years([10.0, 12.0, 1.5]),
        WeightedAverageNumberOfDilutedSharesOutstanding=[],
    ))  # fmt: skip
    with database.conn as conn:
        conn.execute(
            "INSERT INTO corporate_actions VALUES (?, '', '2026-03-02', 'split', 10.0, 't')",
            (AAPL,),
        )
    look = two()
    look.filed_history(AAPL, ["diluted_eps"], by="year")
    bars = next(b for b in look.pack.blocks if b.kind == "bars").data["bars"]
    assert [b["text"] for b in bars] == ["$1.00", "$1.20", "$1.50"]


def test_quarters_filed_as_the_year_so_far_are_taken_apart(two, rawstore):
    so_far = [
        fact("2025-10-01", "2025-12-31", 1e9, "2026-01-30", "a"),
        fact("2025-10-01", "2026-03-31", 3e9, "2026-04-30", "b"),
        fact("2025-10-01", "2026-06-30", 7e9, "2026-07-30", "c"),
    ]
    put_facts(rawstore, AAPL, doc(PaymentsForRepurchaseOfCommonStock=so_far))
    found = history.periods(two()._facts_of(AAPL), "buybacks", "quarter")
    assert [p.value for p in found] == [1e9, 2e9, 4e9]


def test_a_figure_that_stopped_is_not_the_newest(two, database, rawstore):
    put_facts(rawstore, AAPL, doc(NetIncomeLoss=years([5e9, 6e9], start=2024)))
    add_filing(database.conn, AAPL, YEARLY, "10-K", "2026-10-30", {"Item 7": ["Sales rose."]})
    look = two()
    look.filed_history(AAPL, ["net_income"], by="year")
    assert "newest year filed" not in words(look)[0]
    assert "the last in SEC's figures" in words(look)[0]
    assert "after 30 Sep 2025" in look.pack.items[0].text


def test_a_banks_bad_loan_money_in_two_parts_is_added_up(two, rawstore):
    put_facts(rawstore, AAPL, doc(
        FinancingReceivableExcludingAccruedInterestCreditLossExpenseReversal=years([4e9, 5e9]),
        OffBalanceSheetCreditLossLiabilityCreditLossExpenseReversal=years([1e8, -2e8]),
    ))  # fmt: skip
    found = history.periods(two()._facts_of(AAPL), "loan_losses", "year")
    assert [p.value for p in found] == [4.1e9, 4.8e9]


# --- side by side -------------------------------------------------------------------------------


def test_the_one_with_the_most_is_named_first(two, rawstore):
    filed(rawstore, AAPL, Revenues=[(2025, 40e9), (2026, 50e9)])
    filed(rawstore, NVDA, Revenues=[(2025, 60e9), (2026, 90e9)])
    look = two("Which has the bigger sales, Apple or Nvidia?")
    look.together([AAPL, NVDA], "revenue", by="year", grew=False)
    assert words(look)[0].startswith("**Nvidia has the higher revenue, $90.0 billion, against $50")
    look = two("Which has the smaller sales, Apple or Nvidia?")
    look.together([AAPL, NVDA], "revenue", by="year", grew=False)
    assert "Apple has the lower revenue, $50.0 billion" in words(look)[0]
    look = two("Who is growing faster?")
    look.together([AAPL, NVDA], "revenue", by="year", grew=True)
    assert "Nvidia's revenue grew faster" in words(look)[0] and "50.0%" in words(look)[0]


def test_free_cash_flow_says_whose_dividends_it_covers(two, rawstore):
    for cik, made, paid in ((AAPL, 10e9, 3e9), (NVDA, 6e9, 9e9)):
        filed(
            rawstore, cik,
            NetCashProvidedByUsedInOperatingActivities=[(2026, made)],
            PaymentsToAcquirePropertyPlantAndEquipment=[(2026, 1e9)],
            PaymentsOfDividends=[(2026, paid)],
        )  # fmt: skip
    look = two()
    look.together([AAPL, NVDA], "free_cash_flow", by="year", grew=False)
    assert "$9.0 billion" in words(look)[0] and "$5.0 billion" in words(look)[0]
    assert "covers the dividends of Apple, but not those of Nvidia" in words(look)[0]


CASH = (
    "Cash flows from operating activities Net income 8,000 7,000 Net cash provided by operating"
    " activities {made} 9,000 Cash flows from investing activities Capital expenditures and"
    " investments (4,000) (3,000) Net cash used in investing activities (4,000) (3,000)"
    " Cash flows from financing activities Dividends paid (1,000) (900)"
)


@pytest.mark.parametrize(("made", "found"), [("10,000", [3e9, 4e9]), ("10,500", [])])
def test_capital_spending_is_read_from_the_statement_that_fits(
    two, database, rawstore, made, found
):
    filed(rawstore, AAPL, NetCashProvidedByUsedInOperatingActivities=[(2025, 9e9), (2026, 10e9)])
    add_filing(database.conn, AAPL, YEARLY, "10-K", "2026-10-30", {
        "auditor's report": [CASH.format(made=made)],
    })  # fmt: skip
    fin = two()._facts_of(AAPL)
    assert [p.value for p in history.periods(fin, "capital_spending", "year")] == found


def test_a_cash_yield_without_its_capital_spending_is_not_shown(two, database):
    run = database.conn.execute("SELECT run_id FROM metrics WHERE cik = ?", (AAPL,)).fetchone()[0]
    add_measure(database.conn, run, AAPL, "free_cash_flow_yield", 0.15)
    look = two()
    assert look._measures(["free_cash_flow_yield"], [AAPL])[AAPL]["free_cash_flow_yield"][0] == 0.15
    with database.conn as conn:
        conn.execute(
            "UPDATE metrics SET inputs_json = ? WHERE name = 'free_cash_flow_yield'",
            ('{"operating_cash_flow": 5.0, "capital_spending": null}',),
        )
    assert (
        two()._measures(["free_cash_flow_yield"], [AAPL])[AAPL]["free_cash_flow_yield"][0] is None
    )


# --- sales by part ------------------------------------------------------------------------------

PARTS = (
    "Net sales by category (in millions): 2026 Change 2025 Phones $ {phones} 25 % $ 24,000 Laptops"
    " 12,000 20 % 10,000 Services 8,000 33 % 6,000 Total net sales $ 50,000 25 % $ 40,000"
)


def sold(database, rawstore, phones):
    filed(rawstore, AAPL, Revenues=[(2025, 40e9), (2026, 50e9)])
    add_filing(database.conn, AAPL, YEARLY, "10-K", "2026-10-30", {
        "Item 7": [PARTS.format(phones=phones)],
    })  # fmt: skip


def test_sales_by_part_with_their_share(two, database, rawstore):
    sold(database, rawstore, "30,000")
    look = two()
    assert look.taken_apart(AAPL, "How much of Apple's sales comes from phones?")
    said = words(look)[0]
    assert "Phones made up 60.0%, or $30.0 billion" in said and "up 25.0%" in said
    bars = next(b for b in look.pack.blocks if b.kind == "bars").data["bars"]
    assert [b["label"] for b in bars] == ["Phones", "Laptops", "Services"]


def test_parts_that_do_not_add_up_are_not_shown(two, database, rawstore):
    sold(database, rawstore, "31,000")
    look = two()
    assert not look.taken_apart(AAPL, "How much of Apple's sales comes from phones?")
    assert not [b for b in look.pack.blocks if b.kind == "bars"]


# --- what a list has to meet --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("question", "tests"),
    [
        ("Which grew sales more than 10% and made a profit?",
         {("sales_growth", True, 0.1), ("net_income", True, 0.0)}),
        ("companies with a P/E under 20 that pay a dividend",
         {("pe", False, 20.0), ("dividend_yield", True, 0.0)}),
        ("stocks that fell more than 40% this year", {("year_change", False, -0.4)}),
        ("stocks that lost more than half their value", {("year_change", False, -0.5)}),
        ("which stocks have gross margins over 60%", {("gross_margin", True, 0.6)}),
        ("companies worth over $500 billion", {("market_value", True, 500e9)}),
    ],
)  # fmt: skip
def test_the_conditions_a_question_sets(names, question, tests):
    found = plan(question, names, scope="index", lookups=["rank"], measures=["momentum_12m"])
    assert found.lookups == ["filter"]
    assert {(t.name, t.over, t.line) for t in found.want.tests} == tests


def test_only_companies_that_meet_every_condition_are_listed(two, rawstore):
    filed(rawstore, AAPL, Revenues=[(2025, 40e9), (2026, 50e9)], NetIncomeLoss=[(2026, -1e9)])
    filed(rawstore, NVDA, Revenues=[(2025, 60e9), (2026, 90e9)], NetIncomeLoss=[(2026, 9e9)])
    look = two()
    want = plan("Which grew sales more than 10% and made a profit?", look.names, scope="index",
                lookups=["filter"]).want  # fmt: skip
    look.sifted([AAPL, NVDA], want, "the S&P 500")
    assert words(look)[0].startswith("**1 of the 2") and "Nvidia" in words(look)[0]
    assert [r[0] for r in table(look)] == ["Nvidia"]


def test_the_best_and_the_worst_of_a_list(two, names):
    found = plan("Which of my watchlist scores best and which worst?", names, scope="watchlist",
                 lookups=["rank"], measures=["score_percentile"])  # fmt: skip
    assert found.both
    look = two()
    look.rank("operating_margin", [AAPL, NVDA], highest=True, count=5, among="your watchlist",
              both=True)  # fmt: skip
    assert not words(look) or "highest" in words(look)[0]


# --- the causes of a change ---------------------------------------------------------------------


def test_a_profits_causes_are_the_sales_the_margin_and_the_tax(two, database, rawstore):
    filed(rawstore, AAPL, NetIncomeLoss=[(2025, 9e9), (2026, 5e9)])
    add_filing(database.conn, AAPL, YEARLY, "10-K", "2026-10-30", {"Item 7": [
        "European revenues decreased 30% due to fewer shops.",
        "Long-lived assets are reviewed for impairment because their value can fall.",
        "Total revenues decreased 10% to $36.4 billion, primarily due to lower demand.",
        "Gross margin decreased 190 basis points to 42.7%, primarily due to higher discounts.",
        "Our effective tax rate increased from 17.1% to 20.3%, primarily due to a one-time benefit.",
        "Other income decreased from $90 million to $70 million, primarily due to currency.",
    ]})  # fmt: skip
    look = two()
    look.filed_history(AAPL, ["net_income"], by="year")
    look.reasons(AAPL, ["net_income"], by="year")
    told = [i.text for i in look.pack.items if i.kind == "passage"]
    assert "lower demand" in told[0] and "higher discounts" in told[1] and "one-time" in told[2]
    assert not any("are reviewed for impairment" in t for t in told)


# --- what is asked ------------------------------------------------------------------------------


def test_a_few_years_and_a_full_year(names):
    draft = {"companies": ["AAPL"], "lookups": ["history"], "items": ["net_income"]}
    assert (
        plan("What happened to Apple's profit over the last few years?", names, **draft).last == 5
    )
    assert plan("Did Apple make a profit last year?", names, **draft).by == "year"
    assert plan("How was Apple's profit last quarter?", names, **draft).by == "quarter"


def test_more_than_the_one_before(names):
    draft = PlanDraft(companies=["NVDA"], lookups=["history"], items=["net_income"])
    found = resolve(draft, "is that more than nvidia?", names, in_play=[AAPL])
    assert found.ciks == [AAPL, NVDA]
    assert resolve(draft, "and what about nvidia?", names, in_play=[AAPL]).ciks == [NVDA]


def test_buying_back_shares_is_not_a_question_about_buying(names):
    question = "How much has Apple spent buying back its own shares?"
    found = plan(question, names, companies=["AAPL"], lookups=["metrics"])
    assert found.kind == "data" and "buybacks" in found.items and found.by == "year"
    assert asked_side(question) == ""


def test_how_ratings_are_made(two, names):
    found = plan("how do you decide if something is a buy? is it just AI guessing", names)
    assert found.kind == "data" and found.lookups == ["method"]
    look = two()
    look.method()
    assert words(look)[0].startswith("**Fixed rules in code decide every rating, not AI.**")
    shares = next(b for b in look.pack.blocks if b.kind == "bars").data["bars"]
    assert sum(b["value"] for b in shares) == pytest.approx(1.0)
