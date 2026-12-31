"""What a second round of practice questions showed: answers that said "the filings don't say" when
the notes to the accounts did, lists with a rating left out, and short names beside others of the
same trade. Every company figure here is made up."""

# ruff: noqa: F811 (fixtures shared with the other Ask tests)
from __future__ import annotations

from datetime import date

import pytest

from tearsheet.chat import history, parts, sift
from tearsheet.chat.checks import _signs
from tearsheet.chat.names import Names
from tearsheet.chat.plan import PlanDraft, resolve
from tests.chat_data import AAPL, NVDA, add_company, add_filing, put_facts
from tests.test_chat_practice import YEARLY, names, plan, table, two, words  # noqa: F401
from tests.test_chat_unseen import filed, on_the_day

DELTA, UNITED, SOUTHWEST = 27904, 100517, 92380
URL = "https://www.sec.gov/Archives/edgar/data/320193/000000000026000001/test-20260930.htm"
BRANDS = (
    "We recognized impairment losses of $700 million on two brands in 2026: $500 million on Pippin"
    " and $200 million on Russet, because shoppers moved to cheaper apples."
)
COUNTRIES = (
    "Revenues by country were as follows (in millions, except percentages): 2026 2025"
    " China (including Hong Kong) $ 20,000 40 % $ 25,000 63 % United States (1) 18,000 36 10,000 25"
    " Other countries 12,000 24 5,000 12 $ 50,000 100 % $ 40,000 100 %"
)


@pytest.fixture
def noted(two, database, rawstore):
    """Apple's yearly report, whose saved parts say little and whose notes say the rest."""

    def build(*notes, saved="We make apples and sell them."):
        filed(rawstore, AAPL, Revenues=[(2025, 40e9), (2026, 50e9)])
        add_filing(database.conn, AAPL, YEARLY, "10-K", "2026-10-30", {"Item 7": [saved]})
        filler = "".join(
            f"<p>Paragraph {n} of the report tells of orchards, weather and pickers.</p>"
            for n in range(40)
        )
        html = (
            f"<html><body>{filler}<p>NOTES TO CONSOLIDATED FINANCIAL STATEMENTS</p>"
            f"<p>(In millions)</p>{''.join(f'<p>{t}</p>' for t in notes)}</body></html>"
        )
        rawstore.put(html.encode(), URL, "sec", "text/html", "run-n")
        return two()

    return build


# --- the notes to the accounts ------------------------------------------------------------------


def test_what_only_the_notes_say_is_found(noted):
    look = noted("Note 1. We make apples in several orchards and sell them to shops.", BRANDS)
    look.search_filings(["brand impairment losses"], ciks=[AAPL])
    told = [i for i in look.pack.items if i.kind == "passage"]
    assert any("$500 million on Pippin" in i.text for i in told)
    assert any("notes to the accounts" in i.title for i in told)


def test_sales_by_country_are_read_from_the_notes(noted):
    look = noted(COUNTRIES)
    assert look.taken_apart(AAPL, "How much of Apple's sales come from China?")
    said = words(look)[0]
    assert "China (including Hong Kong) made up 40.0%, or $20.0 billion" in said
    assert "down 20.0% on a year before" in said


def test_sales_outside_the_home_country_are_added_up(noted):
    look = noted(COUNTRIES)
    assert look.taken_apart(AAPL, "What share of Apple's sales is outside the US?")
    assert "**64.0% of Apple's sales came from outside the United States" in words(look)[0]
    assert "$32.0 billion" in words(look)[0]


def test_a_split_by_product_does_not_answer_a_question_about_a_country(noted):
    look = noted("Note 1. Nothing here.", saved=(
        "Net sales by category (in millions): 2026 Change 2025 Phones $ 30,000 25 % $ 24,000"
        " Laptops 12,000 20 % 10,000 Services 8,000 33 % 6,000 Total net sales $ 50,000 25 %"
        " $ 40,000"
    ))  # fmt: skip
    assert not look.taken_apart(AAPL, "How much of Apple's sales come from China?")


@pytest.mark.parametrize(
    ("text", "found"),
    [
        # A footnote's mark is not a figure, and a number can run on from its label.
        ("Fruit (2) 300 200 Veg100 50 Nuts1,000 900 Total 1,400 1,150",
         [("Fruit", [300, 200]), ("Veg100", [50]), ("Nuts", [1000, 900]), ("Total", [1400, 1150])]),
        # A total with no name, and a line after it.
        ("Fruit 300 200 Veg 100 50 Nuts 50 40 450 290 Note 9",
         [("Fruit", [300, 200]), ("Veg", [100, 50]), ("Nuts", [50, 40]), ("Total", [450, 290]),
          ("Note", [9])]),
    ],
)  # fmt: skip
def test_a_tables_rows(text, found):
    assert parts.rows(text) == found


# --- lists --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "said", ["aren't rated Sell", "are not rated Sell", "without a Sell rating"]
)
def test_a_rating_left_out_of_a_list(two, database, rawstore, said):
    add_company(database.conn, DELTA, "DAL", rating="Sell", score=10)
    for cik in (AAPL, NVDA, DELTA):
        filed(rawstore, cik, Revenues=[(2023, 30e9), (2024, 20e9), (2025, 40e9), (2026, 50e9)])
    look = two()
    question = f"Which companies have raised sales over the last three years and {said}?"
    found = plan(question, look.names, kind="advice", scope="index", lookups=["screen"])
    assert found.kind == "data" and found.lookups == ["filter"]
    look.sifted([AAPL, NVDA, DELTA], found.want, "the S&P 500")
    assert {r[0] for r in table(look)} == {"Apple", "Nvidia"}
    assert "grew their sales over the last three years and are not rated Sell" in words(look)[0]


def test_growth_over_three_years_is_from_the_year_three_before(two, rawstore):
    filed(rawstore, AAPL, Revenues=[(2023, 30e9), (2024, 20e9), (2025, 40e9), (2026, 45e9)])
    filed(rawstore, NVDA, Revenues=[(2023, 60e9), (2024, 20e9), (2025, 40e9), (2026, 50e9)])
    look = two()
    want = plan("Which companies grew sales over the past 3 years?", look.names, scope="index",
                lookups=["rank"]).want  # fmt: skip
    look.sifted([AAPL, NVDA], want, "the S&P 500")
    assert [r[:2] for r in table(look)] == [["Apple", "50.0%"]]


# --- short names --------------------------------------------------------------------------------


def test_a_short_name_is_the_one_in_the_same_trade(database, two):
    with database.conn as conn:
        conn.executemany(
            "INSERT INTO companies (cik, name, sic) VALUES (?, ?, ?)",
            [(DELTA, "Delta", 4512), (UNITED, "United Airlines", 4512),
             (SOUTHWEST, "Southwest", 4512), (1067701, "United Rentals", 7359)],
        )  # fmt: skip
    names = Names(database.conn)
    draft = PlanDraft(companies=["Delta", "United", "Southwest"], lookups=["metrics"])
    found = resolve(draft, "Delta, United and Southwest: which is in the best shape?", names)
    assert set(found.ciks) == {DELTA, UNITED, SOUTHWEST} and not found.unknown
    alone = resolve(PlanDraft(companies=["United"], lookups=["metrics"]), "How is United?", names)
    assert alone.unknown == ["United"]


def test_a_shortfall_has_no_minus():
    assert (
        _signs("It had a shortfall of -$831.0 million.") == "It had a shortfall of $831.0 million."
    )
    assert _signs("Free cash flow was -$831.0 million.") == "Free cash flow was -$831.0 million."


@pytest.mark.parametrize("said", ["under 20 times earnings", "for less than 20x their earnings"])
def test_a_price_said_as_times_earnings_is_a_test_of_the_list(said):
    tests = sift.read(f"Which industrials trade {said} and grew profit?").tests
    assert ("pe", False, 20.0) in [(t.name, t.over, t.line) for t in tests]
    assert "profit_growth" in [t.name for t in tests]


# --- sales taken apart: what a wide look over many companies' tables showed ----------------------

THIS, LAST = (date(2025, 10, 1), date(2026, 9, 30)), (date(2024, 10, 1), date(2025, 9, 30))
WHOLES = [(*THIS, 50e9, "year"), (*LAST, 40e9, "year")]


def split_of(text, prose=""):
    found = parts.read(text, WHOLES, prose=prose)
    return {p.name: round(p.value / 1e9, 1) for p in found[0][1]} if found else {}


def test_sides_of_a_business_one_under_the_other_leave_out_their_costs():
    text = (
        "(In millions, except percentages) 2026 2025 Percentage Change Orchards Revenue $ 30,000"
        " $ 25,000 20% Cost of revenue 9,000 8,000 13% Operating income $ 9,000 $ 8,000 13%"
        " Cider Works Revenue $ 20,000 $ 15,000 33% Cost of revenue 5,000 4,000 25%"
        " Operating income $ 6,000 $ 5,000 20% Total Revenue $ 50,000 $ 40,000 25%"
    )
    assert split_of(text) == {"Orchards": 30.0, "Cider Works": 20.0}


def test_costs_are_not_sales_by_part():
    text = (
        "2026 2025 Total revenue 90,000 80,000 Cost of products 30,000 25,000 Cost of services"
        " 20,000 15,000 Total costs 50,000 40,000"
    )
    assert split_of(text) == {}


def test_a_filing_has_no_parts_of_a_quarter_after_it(two, database, rawstore):
    filed(rawstore, AAPL, Revenues=[(2025, 40e9), (2026, 50e9)])
    text = (
        "Net sales by category for our shops at home and abroad, in the order we report them to our"
        " board (in millions): 2026 2025 Phones $ 30,000 $ 24,000 Laptops 20,000 16,000 Total net"
        " sales $ 50,000 $ 40,000"
    )
    add_filing(database.conn, AAPL, YEARLY, "10-K", "2026-01-30", {"Item 7": [text]})
    look = two()
    ways = parts.splits(look.conn, [AAPL], look._facts_of(AAPL))
    assert not ways  # the total is that year's by chance: the report came out before it ended


def test_a_name_on_two_lines_is_not_given_to_two_parts():
    text = (
        "2026 2025 Orchard $30,000 $25,000 Fruit Platforms Cider 12,000 9,000 Technology Market"
        " 8,000 6,000 Total revenues $50,000 $40,000"
    )
    prose = parts._bare("Our Orchard Fruit Platforms grew. Orchard Fruit Platforms sell apples.")
    assert split_of(text, prose) == {}


def test_a_subtotal_is_counted_by_its_rows():
    text = (
        "2026 2025 Apples 20,000 16,000 Pears 10,000 8,000 Subtotal 30,000 24,000 Cider 20,000"
        " 16,000 Total revenue 50,000 40,000"
    )
    assert split_of(text) == {"Apples": 20.0, "Pears": 10.0, "Cider": 20.0}


@pytest.mark.parametrize(
    ("first", "name"),
    [
        ("Change $ % / bps Domestic sales", "Domestic"),
        ("Segment revenues Management fees", "Management fees"),
        ("Net Sales NA", "NA"),
    ],
)
def test_a_heading_is_not_part_of_the_first_name(first, name):
    text = f"2026 2025 {first} 30,000 24,000 Cider 20,000 16,000 Net sales 50,000 40,000"
    assert split_of(text) == {name: 30.0, "Cider": 20.0}


def test_a_line_with_nothing_on_it_is_left_out_and_corporate_can_be_a_business():
    text = (
        "2026 2025 Corporate 30,000 24,000 Schools 20,000 16,000 Clubs — — Total net sales"
        " 50,000 40,000"
    )
    found = parts.read(text, WHOLES)[0][1]
    assert [(p.name, p.share) for p in found] == [("Corporate", 0.6), ("Schools", 0.4)]


@pytest.mark.parametrize("name", ["Reported", "Segments", "Transferred over time", "First Quarter"])
def test_how_the_figures_are_put_together_is_not_a_business(name):
    text = f"2026 2025 {name} 30,000 24,000 Cider 20,000 16,000 Net sales 50,000 40,000"
    assert split_of(text) == {}


def test_a_banks_fees_are_not_all_its_sales(two, database, rawstore):
    filed(rawstore, AAPL, Revenues=[(2025, 40e9), (2026, 50e9)],
          NetIncomeLoss=[(2025, 60e9), (2026, 70e9)])  # fmt: skip
    text = (
        "Noninterest income by kind, which is what our revenue line in the figures we file holds and"
        " leaves out interest (in millions): 2026 2025 Cards 30,000 24,000 Trusts 20,000 16,000"
        " Total revenue 50,000 40,000"
    )
    add_filing(database.conn, AAPL, YEARLY, "10-K", "2026-10-30", {"Item 7": [text]})
    assert not two().taken_apart(AAPL, "Where does Apple make its money?")


def test_the_notes_are_read_when_the_report_only_splits_by_place(noted):
    look = noted(
        "Sales by business (in millions): 2026 2025 Phones $ 30,000 $ 24,000 Laptops 20,000"
        " 16,000 Total net sales $ 50,000 $ 40,000",
        saved="Sales by region (in millions): 2026 2025 Americas $ 30,000 $ 24,000 Europe 20,000"
        " 16,000 Total net sales $ 50,000 $ 40,000",
    )
    assert look.taken_apart(AAPL, "Where does Apple make its money?")
    assert "Phones" in look.pack.items[0].text


# --- what is owed and held -----------------------------------------------------------------------


def balance(look, rawstore, **tags):
    """Two years of sales with these lines on their balance sheets, None for a day left out."""
    filed(rawstore, AAPL, Revenues=[(2025, 300e9), (2026, 330e9)])
    doc = history._stored(look.conn, look.raw_dir, AAPL)
    for tag, values in tags.items():
        rows = [(d, v) for d, v in zip(["2025-09-30", "2026-09-30"], values, strict=True) if v]
        doc["facts"]["us-gaap"][tag] = {"units": {"USD": on_the_day(rows)}}
    put_facts(rawstore, AAPL, doc)


def test_the_leases_due_within_a_year_are_leases_too(two, rawstore):
    # $4bn of the leases is due within a year and sits inside the debt due then.
    look = two()
    balance(look, rawstore, LongTermDebtAndCapitalLeaseObligationsCurrent=(10e9, 12e9), LongTermDebtNoncurrent=(45e9, 40e9),
            FinanceLeaseLiabilityCurrent=(3e9, 4e9), FinanceLeaseLiabilityNoncurrent=(5e9, 6e9))  # fmt: skip
    fin = look._facts_of(AAPL)
    held = history.periods(fin, "total_debt", "year")
    borrowed, leased = history.owed(fin, held)[held[-1].end]
    assert leased == 10e9 and borrowed + leased == held[-1].value


def test_cash_is_counted_one_way_on_every_date(two, rawstore):
    # The newest balance sheet is filed only with restricted cash in the figure.
    look = two()
    balance(look, rawstore, CashAndCashEquivalentsAtCarryingValue=(20e9, None),
            CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents=(25e9, 30e9))  # fmt: skip
    found = history.periods(look._facts_of(AAPL), "cash_only", "year")
    assert [p.value for p in found] == [25e9, 30e9]
    look.filed_history(AAPL, ["cash_only"], by="year")
    text = look.pack.items[0].text
    assert "20.0%" in text and "together with restricted cash" in text


def test_a_list_gives_a_price_and_a_year_their_own_dates(two, rawstore, monkeypatch):
    filed(rawstore, AAPL, Revenues=[(2025, 40e9), (2026, 50e9)])
    monkeypatch.setattr(sift.Readings, "_pe", lambda *_: sift.Reading(12.0, "2026-12-01"))
    look = two()
    look.sifted([AAPL], sift.read("trading under 20 times earnings that grew their sales"), "ones")
    text = look.pack.items[0].text
    assert "priced on 1 Dec 2026, other figures to 30 Sep 2026: P/E: 12" in text


@pytest.mark.parametrize(("own_sum", "said"), [(20e9, 20e9), (28e9, 28e9)])
def test_investments_inside_the_cash_line_are_not_added_again(two, rawstore, own_sum, said):
    look = two()
    balance(look, rawstore, CashAndCashEquivalentsAtCarryingValue=(15e9, 20e9),
            ShortTermInvestments=(6e9, 8e9),
            CashCashEquivalentsAndShortTermInvestments=(None, own_sum))  # fmt: skip
    found = history.periods(look._facts_of(AAPL), "cash", "year")
    assert found[-1].value == said
