"""What a second round of practice questions showed: answers that said "the filings don't say" when
the notes to the accounts did, lists with a rating left out, and short names beside others of the
same trade. Every company figure here is made up."""

# ruff: noqa: F811 (fixtures shared with the other Ask tests)
from __future__ import annotations

import pytest

from tearsheet.chat import parts
from tearsheet.chat.checks import _signs
from tearsheet.chat.names import Names
from tearsheet.chat.plan import PlanDraft, resolve
from tests.chat_data import AAPL, NVDA, add_company, add_filing
from tests.test_chat_practice import YEARLY, names, plan, table, two, words  # noqa: F401
from tests.test_chat_unseen import filed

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
