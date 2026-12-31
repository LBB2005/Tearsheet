"""Three things the saved filings hold that Ask said were missing or got wrong: a yearly profit per
share that is only in the filing's own words, the size of new notes, and a list of companies with
"hardly any debt" that had one with plenty."""

# ruff: noqa: F811 (fixtures shared with the other Ask tests)
from __future__ import annotations

import pytest

from tearsheet.chat import compare
from tearsheet.chat.names import Names
from tearsheet.chat.plan import PlanDraft, resolve
from tests.chat_data import (
    AAPL,
    JPM,
    NVDA,
    add_company,
    add_filing,
    add_measure,
    fact,
    facts_doc,
    lookups,
    put_facts,
)
from tests.test_chat_ask import lines, make, sync  # noqa: F401
from tests.test_chat_unseen import filed, on_the_day

YEARLY = "0000320193-26-000101"
TOLD = (
    "For the Years Ended September 30, 2026 2025 (in millions, except per share data) Net income"
    " $50,000 $40,000 25% Diluted earnings per share $12.50 $9.90 26%"
)


@pytest.fixture
def look(database, tmp_path):
    add_company(database.conn, AAPL, "AAPL", eps=None, price=250.0)
    return lambda: lookups(database, tmp_path)


def key_figures(look):
    stock = look.stock(AAPL)
    item = compare.source(look, stock)
    return stock, item, compare.table(look, [stock], [item], ["pe"])


# --- profit per share, from the yearly filing's own words ---------------------------------------


def test_the_yearly_filings_profit_per_share_gives_the_pe(look, database, rawstore):
    filed(rawstore, AAPL, NetIncomeLoss=[(2025, 40e9), (2026, 50e9)])
    add_filing(database.conn, AAPL, YEARLY, "10-K", "2026-10-30", {"Item 7": [TOLD]})
    stock, item, table = key_figures(look())
    assert stock.pe == pytest.approx(20.0)
    assert table.data["rows"][0][-1] == "20×"
    assert "(P/E): 20 times" in item.text and "$12.50" in item.text
    assert "30 Sep 2026" in item.text and "30 Oct 2026" in item.text
    assert "last full year" in table.data["note"]


@pytest.mark.parametrize(
    "text",
    [
        "Non-GAAP diluted earnings per share $12.50 $9.90",
        "Adjusted diluted earnings per share $12.50 $9.90",
        # A quarter's: it doesn't fit the year's profit and the number of shares before it.
        "Diluted earnings per share $3.10 $9.90",
        "Diluted shares outstanding 4,000 4,040",
    ],
)
def test_a_profit_per_share_that_does_not_fit_is_left_out(look, database, rawstore, text):
    filed(rawstore, AAPL, NetIncomeLoss=[(2025, 40e9), (2026, 50e9)])
    add_filing(database.conn, AAPL, YEARLY, "10-K", "2026-10-30", {"Item 7": [text]})
    stock, item, table = key_figures(look())
    assert stock.pe is None and table.data["rows"][0][-1] == "not available"


def test_a_year_long_gone_is_no_pe(look, database, rawstore):
    filed(rawstore, AAPL, NetIncomeLoss=[(2023, 40e9), (2024, 50e9)])
    add_filing(database.conn, AAPL, YEARLY, "10-K", "2024-10-30", {"Item 7": [TOLD]})
    assert key_figures(look())[0].pe is None


def test_a_split_since_the_filing_is_allowed_for(look, database, rawstore):
    filed(rawstore, AAPL, NetIncomeLoss=[(2025, 40e9), (2026, 50e9)])
    add_filing(database.conn, AAPL, YEARLY, "10-K", "2026-10-30", {"Item 7": [TOLD]})
    with database.conn as conn:
        conn.execute(
            "INSERT INTO corporate_actions VALUES (?, '', '2026-11-05', 'split', 2.0, 't')", (AAPL,)
        )
    assert key_figures(look())[0].eps == pytest.approx(6.25)


def test_the_last_twelve_months_are_used_when_saved(database, tmp_path, rawstore):
    add_company(database.conn, AAPL, "AAPL", eps=10.0, price=250.0)
    filed(rawstore, AAPL, NetIncomeLoss=[(2025, 40e9), (2026, 50e9)])
    add_filing(database.conn, AAPL, YEARLY, "10-K", "2026-10-30", {"Item 7": [TOLD]})
    stock, item, table = key_figures(lookups(database, tmp_path))
    assert stock.pe == pytest.approx(25.0) and "last full year" not in table.data["note"]


def test_a_question_about_it_gets_it_too(look, database, rawstore):
    filed(rawstore, AAPL, NetIncomeLoss=[(2025, 40e9), (2026, 50e9)])
    add_filing(database.conn, AAPL, YEARLY, "10-K", "2026-10-30", {"Item 7": [TOLD]})
    at = look()
    at.filed_history(AAPL, ["diluted_eps"], by="year")
    assert any("$12.50" in i.text for i in at.pack.items) and not at.pack.missing


# --- new notes, from an 8-K ---------------------------------------------------------------------

SOLD = (
    "On October 29, 2026, the Company entered into an Underwriting Agreement for the issuance and"
    " sale by the Company of $1,000,000,000 aggregate principal amount of the Company’s Floating Rate"
    " Notes due 2028 (the “2028 Floating Rate Notes”), $3,250,000,000 aggregate principal amount of"
    " the Company’s 5.000% Notes due 2029 (the “2029 Notes”) and $750 million aggregate principal"
    " amount of its 5.200% Senior Notes due 2031."
)


def owes(rawstore):
    doc = facts_doc("Test", [])
    doc["facts"]["us-gaap"] = {
        "NetIncomeLoss": {
            "units": {
                "USD": [
                    fact("2025-10-01", "2026-09-30", 50e9, "2026-10-30", "0-26-1"),
                    fact("2026-07-01", "2026-09-30", 12e9, "2026-10-30", "0-26-1"),
                ]
            }
        },
        "LongTermDebt": {"units": {"USD": on_the_day([("2026-09-30", 45e9)])}},
    }
    put_facts(rawstore, AAPL, doc)


def notes_in(look):
    return next((i for i in look.pack.items if "new notes" in i.title), None)


@pytest.mark.parametrize("by", ["year", "quarter"])
def test_new_notes_come_with_their_amounts(look, database, rawstore, by):
    owes(rawstore)
    add_filing(database.conn, AAPL, "0000320193-26-000102", "8-K", "2026-11-04",
               {"Item 8.01": [SOLD]})  # fmt: skip
    at = look()
    at.filed_history(AAPL, ["total_debt"], by=by)
    item = notes_in(at)
    assert "4 Nov 2026" in item.title
    for amount in ("$1 billion", "$3.25 billion", "$750 million", "$5 billion"):
        assert amount in item.text
    rows = next(b for b in at.pack.blocks if "new notes" in b.title.lower()).data["rows"]
    assert rows[1] == ["5.000% Notes due 2029", "$3.25 billion"] and rows[-1] == [
        "In all",
        "$5 billion",
    ]


def test_the_same_notes_in_two_filings_count_once(look, database, rawstore):
    owes(rawstore)
    for n, day in ((102, "2026-10-31"), (103, "2026-11-04")):
        add_filing(database.conn, AAPL, f"0000320193-26-000{n}", "8-K", day, {"Item 8.01": [SOLD]})
    at = look()
    at.filed_history(AAPL, ["total_debt"], by="year")
    assert len([i for i in at.pack.items if "new notes" in i.title]) == 1


@pytest.mark.parametrize(
    ("day", "text"),
    [
        ("2026-11-04", SOLD.replace("issuance and sale", "redemption")),
        ("2026-08-04", SOLD),  # already in the newest balance sheet
        ("2026-11-04", "The Company may issue notes from time to time."),
        (
            "2026-11-04",
            "The offering is expected to close on Friday. The Company will use the proceeds to repay"
            " the outstanding $650 million in aggregate principal amount of its 1.500% Notes due 2026.",
        ),
        (
            "2026-11-04",
            "The Company completed its offers to exchange any 4.375% Senior Notes due 2029 for up to"
            " $850,000,000 aggregate principal amount of new 4.375% Senior Notes due 2029.",
        ),
    ],
)
def test_other_notes_are_not_new_debt(look, database, rawstore, day, text):
    owes(rawstore)
    add_filing(database.conn, AAPL, "0000320193-26-000102", "8-K", day, {"Item 8.01": [text]})
    at = look()
    at.filed_history(AAPL, ["total_debt"], by="year")
    assert notes_in(at) is None


def test_a_filings_own_slip_in_the_amount_is_read_as_meant(look, database, rawstore):
    owes(rawstore)
    slip = (
        "The Company completed the sale of $850,000,000 million aggregate principal amount of its"
    )
    add_filing(database.conn, AAPL, "0000320193-26-000102", "8-K", "2026-11-04",
               {"Item 8.01": [f"{slip} 4.950% Senior Notes due 2031."]})  # fmt: skip
    at = look()
    at.filed_history(AAPL, ["total_debt"], by="year")
    assert "$850 million" in notes_in(at).text


# --- hardly any debt ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("question", "strict"),
    [
        ("Which companies are rated Buy and have hardly any debt?", True),
        ("Best stocks with no debt", True),
        ("What are the best debt-free companies to buy?", True),
        ("Which stocks to buy with very little debt?", True),
        ("Which companies in the S&P 500 are cheap and have low debt?", False),
        ("What are the safest stocks to buy?", False),
    ],
)
def test_hardly_any_debt_is_told_from_low_debt(database, question, strict):
    plan = resolve(PlanDraft(kind="advice", scope="index"), question, Names(database.conn))
    assert plan.parts and plan.hardly_any_debt is strict


@sync
@pytest.mark.parametrize("question", ["Which companies are rated Buy and have hardly any debt?",
                                      "Which stocks should I buy with hardly any debt?"])  # fmt: skip
async def test_a_company_with_real_debt_is_left_out(make, database, question):
    for cik, ticker, owed, score in (
        (AAPL, "AAPL", 2.5, 95),
        (NVDA, "NVDA", 0.8, 60),
        (JPM, "JPM", None, 90),
    ):
        parts = {"profitability": 60, "balance sheet": score}
        add_company(database.conn, cik, ticker, rating="Buy", score=70, parts=parts)
        if owed is not None:
            add_measure(database.conn, f"run-{ticker}", cik, "net_debt_to_ebitda", owed)
    ask = make(question, [])
    ask.connector.default = lines()
    await ask.run()
    out = ask.out()
    table = next(b for b in out["blocks"] if b["kind"] == "table")
    assert [r[0] for r in table["rows"]] == ["Nvidia"] and table["rows"][0][-1] == "0.8×"
    lead = next(x for x in out["lines"] if x["style"] == "lead")["text"]
    assert "one has net debt of no more than 1 times" in lead and "no such figure" in lead


@sync
async def test_nobody_with_hardly_any_debt_is_said(make, database):
    add_company(database.conn, AAPL, "AAPL", rating="Buy", score=70)
    add_measure(database.conn, "run-AAPL", AAPL, "net_debt_to_ebitda", 2.5)
    ask = make("Which companies are rated Buy and have hardly any debt?", [])
    ask.connector.default = lines()
    await ask.run()
    lead = next(x for x in ask.out()["lines"] if x["style"] == "lead")["text"]
    assert lead.startswith("**None") and "Apple" not in lead
