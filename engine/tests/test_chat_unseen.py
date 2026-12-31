"""Faults that questions nobody had tried before brought out: an everyday name that wasn't known,
half of "A or B" dropped without a word, "rated Buy" ignored when a list is made, a true "nothing
is rated Sell" held back, and a buying question about the dividend answered without it."""

# ruff: noqa: F811 (fixtures shared with the other Ask tests)
from __future__ import annotations

import pytest

from tearsheet import watchlist
from tearsheet.chat import house
from tearsheet.chat.ask import Question
from tearsheet.chat.names import Names
from tearsheet.chat.plan import PlanDraft, resolve
from tests.chat_data import AAPL, JPM, NOW, NVDA, add_company, fact, facts_doc, lookups, put_facts
from tests.test_chat_ask import lines, make, sync, two  # noqa: F401
from tests.test_chat_checks import checks  # noqa: F401
from tests.test_chat_checks import fact as line


def filed(rawstore, cik, **tags):
    """Yearly figures for one company: a tag, then (year, value) pairs for years to September."""
    doc = facts_doc("Test", [])
    gaap = doc["facts"]["us-gaap"]
    gaap.clear()
    for tag, rows in tags.items():
        unit = "USD/shares" if "PerShare" in tag else "USD"
        gaap[tag] = {
            "units": {
                unit: [
                    fact(
                        f"{y - 1}-10-01",
                        f"{y}-09-30",
                        v,
                        f"{y}-10-30",
                        f"0000000000-{y % 100}-000001",
                    )
                    for y, v in rows
                ]
            }
        }
    put_facts(rawstore, cik, doc)


def on_the_day(rows, accn="0000000000-26-000001"):
    return [
        {
            "end": d,
            "val": v,
            "accn": accn,
            "fy": 2026,
            "fp": "FY",
            "form": "10-K",
            "filed": "2026-10-30",
        }
        for d, v in rows
    ]


@pytest.fixture
def names(database):
    return Names(database.conn)


@pytest.mark.parametrize(
    ("said", "ticker"),
    [("Pepsi", "PEP"), ("pepsi", "PEP"), ("Raytheon", "RTX"), ("Conoco", "COP"), ("TJ Maxx", "TJX"),
     ("Heinz", "KHC"), ("Marlboro", "MO"), ("Philip Morris", "PM"), ("Taco Bell", "YUM"),
     ("General Electric", "GE"), ("Estee Lauder", "EL")],
)  # fmt: skip
def test_everyday_names_are_known(names, said, ticker):
    if ticker not in names._by_ticker:
        pytest.skip(f"{ticker} has left the index")
    assert [names.ticker(c) for c in names.mentioned(f"What is new at {said}?")] == [ticker]


@pytest.mark.parametrize(
    "question",
    ["Coke or Pepsi, which should I buy?", "coke or pepsi, which should i buy?", "Coke vs Pepsi?"],
)
def test_both_halves_of_one_or_the_other_are_looked_up(names, question):
    plan = resolve(PlanDraft(kind="advice"), question, names)
    assert [names.ticker(c) for c in plan.ciks] == ["KO", "PEP"] and not plan.unknown


def test_the_half_nobody_knows_is_said(names):
    plan = resolve(PlanDraft(kind="advice"), "Coke or Zorbax, which should I buy?", names)
    assert [names.ticker(c) for c in plan.ciks] == ["KO"] and plan.unknown == ["Zorbax"]


@pytest.mark.parametrize(
    ("question", "only", "scope", "parts"),
    [
        ("Which companies are rated Buy and have hardly any debt?", "Buy", "index", ["balance sheet"]),
        ("Show me Hold-rated companies with high margins", "Hold", "index", ["profitability"]),
        ("Is anything on my watchlist rated Sell, and why?", "Sell", "watchlist", []),
        ("Which of the stocks on my watchlist have a buy rating?", "Buy", "watchlist", []),
    ],
)  # fmt: skip
def test_a_rating_asked_for_is_a_filter(names, question, only, scope, parts):
    plan = resolve(PlanDraft(kind="data", scope="index"), question, names)
    assert (plan.kind, plan.only, plan.scope, plan.parts) == ("advice", only, scope, parts)


def test_a_rating_said_of_a_named_company_is_no_filter(names):
    plan = resolve(PlanDraft(companies=["AAPL"]), "Why is Apple rated Hold?", names)
    assert plan.only == "" and plan.ciks == [AAPL] and plan.kind == "data"


@sync
async def test_only_companies_with_that_rating_are_listed(make, database):
    add_company(database.conn, AAPL, "AAPL", rating="Buy", score=60)
    add_company(database.conn, NVDA, "NVDA", rating="Hold", score=90)
    add_company(database.conn, JPM, "JPM", rating="Buy", score=70)
    ask = make("Which companies are rated Buy and have hardly any debt?", [])
    ask.connector.default = lines()
    await ask.run()
    lead = next(x for x in ask.lines if x.style == "lead").text
    assert "Nvidia" not in lead and "none of these" not in lead
    assert "rate two a Buy" in lead


@sync
async def test_nothing_with_that_rating_is_said_first(make, database):
    for cik, ticker in ((AAPL, "AAPL"), (NVDA, "NVDA")):
        add_company(database.conn, cik, ticker, rating="Buy", score=60)
    watchlist.add(database.conn, None, ["AAPL", "NVDA"], NOW)
    ask = make("Is anything on my watchlist rated Sell, and why?", [])
    ask.connector.default = lines()
    await ask.run()
    lead = next(x for x in ask.lines if x.style == "lead").text
    assert lead.startswith("**None, on Tearsheet's rules today.**") and "none is a Sell" in lead


def test_a_true_nothing_is_rated_sell_may_be_said(checks):
    listed = "Apple (AAPL), Buy, report of 3 Nov 2026\nNvidia (NVDA), Hold, report of 3 Nov 2026"
    checks.pack.add_text("figures", "Your watchlist", listed, ciks=[AAPL, NVDA])
    id_ = checks.pack.items[-1].id
    assert checks.check(line("Nothing on your watchlist is rated Sell.", id_)).line
    assert checks.check(line("Nothing on your watchlist is rated Hold.", id_)).line is None
    assert checks.check(line("Apple is rated Sell.", id_)).line is None
    # One company's page can't speak for a list.
    assert checks.check(line("Nothing on your watchlist is rated Sell.", "S1")).line is None


def pays(rawstore):
    # Two dollars a share on a $100 price is 2%, and fifty cents is 0.5%.
    for cik, paid, each in ((AAPL, 20e9, 2.0), (NVDA, 5e9, 0.5)):
        filed(
            rawstore,
            cik,
            NetIncomeLoss=[(2025, 40e9), (2026, 50e9)],
            EarningsPerShareDiluted=[(2025, 4.0), (2026, 5.0)],
            PaymentsOfDividends=[(2025, paid), (2026, paid)],
            CommonStockDividendsPerShareDeclared=[(2025, each), (2026, each)],
        )


@sync
async def test_a_question_about_the_dividend_gets_the_dividend(two, rawstore):
    pays(rawstore)
    ask = two(lines(), question=Question("Apple or Nvidia, which should I buy for the dividend?"))
    ask.connector.default = lines()
    await ask.run()
    out = ask.out()
    shown = next(b for b in out["blocks"] if b["title"] == "Dividends")
    rows = shown["rows"]
    assert rows[0] == ["Apple", "$2.00", "2.0%", "$20.0 billion", "40.0%"]
    assert rows[1] == ["Nvidia", "$0.50", "0.5%", "$5.0 billion", "10.0%"]
    first = " ".join(x["text"] for x in out["lines"][:2])
    assert (
        "Apple pays the bigger dividend for its price: 2.0% a year, against 0.5% at Nvidia" in first
    )


@sync
async def test_a_per_share_dividend_that_does_not_fit_the_total_is_left_out(two, rawstore):
    pays(rawstore)
    filed(rawstore, NVDA, NetIncomeLoss=[(2026, 50e9)], EarningsPerShareDiluted=[(2026, 5.0)],
          PaymentsOfDividends=[(2026, 5e9)], CommonStockDividendsPerShareDeclared=[(2026, 0.12)])  # fmt: skip
    ask = two(lines(), question=Question("Apple or Nvidia, which should I buy for the dividend?"))
    ask.connector.default = lines()
    await ask.run()
    rows = next(b for b in ask.out()["blocks"] if b["title"] == "Dividends")["rows"]
    assert rows[1] == ["Nvidia", "not available", "not available", "$5.0 billion", "10.0%"]
    assert "bigger dividend" not in " ".join(x["text"] for x in ask.out()["lines"])


@sync
async def test_a_dividend_nobody_asked_about_is_not_shown(two, rawstore):
    pays(rawstore)
    ask = two(lines(), question=Question("Should I buy Apple or Nvidia?"))
    ask.connector.default = lines()
    await ask.run()
    assert not any(b["title"] == "Dividends" for b in ask.out()["blocks"])


# --- what is saved but was said to be missing ---------------------------------------------------


@pytest.fixture
def look(database, tmp_path):
    add_company(database.conn, AAPL, "AAPL")
    return lookups(database, tmp_path)


def test_the_tax_behind_a_profit_comes_with_it(look, rawstore):
    filed(rawstore, AAPL, NetIncomeLoss=[(2025, 83e9), (2026, 80e9)],
          IncomeTaxExpenseBenefit=[(2025, 17e9), (2026, 20e9)],
          IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest=[
              (2025, 100e9), (2026, 100e9)])  # fmt: skip
    look.filed_history(AAPL, ["net_income"], by="year")
    rows = [x for x in look.pack.items[0].text.splitlines() if x.startswith("Year ended")]
    assert "17.0%" in rows[0] and "20.0%" in rows[1] and "profit before tax" in rows[1]


def test_a_profit_before_tax_that_does_not_fit_is_left_out(look, rawstore):
    """Only the profit made at home is on this line: 20% tax would read as half of it."""
    filed(rawstore, AAPL, NetIncomeLoss=[(2026, 80e9)], IncomeTaxExpenseBenefit=[(2026, 20e9)],
          IncomeLossFromContinuingOperationsBeforeIncomeTaxesDomestic=[(2026, 40e9)])  # fmt: skip
    look.filed_history(AAPL, ["net_income"], by="year")
    assert "tax" not in look.pack.items[0].text


def test_a_margin_over_the_whole_of_sales_is_left_out(look, rawstore):
    filed(rawstore, AAPL, Revenues=[(2026, 17e9)], NetIncomeLoss=[(2026, 30e9)])
    look.filed_history(AAPL, ["net_income"], by="year")
    look.metrics([AAPL], ["operating_margin"], inputs=True)
    assert not any("et margin" in i.text for i in look.pack.items)


def test_total_debt_says_how_much_is_borrowed_and_how_much_leased(look, rawstore):
    filed(rawstore, AAPL, Revenues=[(2025, 300e9), (2026, 330e9)])
    from tearsheet.chat import history

    doc = history._stored(look.conn, look.raw_dir, AAPL)
    days = ["2025-09-30", "2026-09-30"]
    for tag, values in (
        ("LongTermDebtNoncurrent", (45e9, 40e9)),
        ("FinanceLeaseLiability", (40e9, 60e9)),
    ):
        doc["facts"]["us-gaap"][tag] = {
            "units": {"USD": on_the_day(zip(days, values, strict=True))}
        }
    put_facts(rawstore, AAPL, doc)
    look.filed_history(AAPL, ["total_debt"], by="year")
    row = next(x for x in look.pack.items[0].text.splitlines() if x.startswith("At 30 Sep 2026"))
    assert "$100.0 billion" in row and "borrowings" in row and "$40.0 billion" in row
    assert "finance leases" in row and "$60.0 billion" in row


def test_what_is_kept_of_sales_is_given_after_tax_too(look, rawstore):
    filed(rawstore, AAPL, Revenues=[(2026, 200e9)], NetIncomeLoss=[(2026, 50e9)])
    look.metrics([AAPL], ["operating_margin"], inputs=True)
    assert "Net margin" in look.pack.items[0].text and "25.0%" in look.pack.items[0].text
    assert ["Net margin", "25.0%"] in look.pack.blocks[0].data["rows"]


# --- a side of a company given twice ------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "U.S. oil output beat the company's guidance. The other side is reliance on oil prices.",
        "Output exceeded guidance. A risk is volatile prices.",
        "Margins widened. A risk is weak demand.",
    ],
)
def test_beating_guidance_is_a_side_for_a_company(text):
    assert house.gives("positive", text)


@sync
async def test_the_count_of_a_rating_is_all_that_have_it(make, database):
    """Not only those with the score part the list is put in order by."""
    parts = {"profitability": 60, "momentum": 40}
    add_company(database.conn, AAPL, "AAPL", rating="Buy", score=60)
    add_company(database.conn, NVDA, "NVDA", rating="Buy", score=90, parts=parts)
    ask = make("Which companies are rated Buy and have hardly any debt?", [])
    ask.connector.default = lines()
    await ask.run()
    lead = next(x for x in ask.lines if x.style == "lead").text
    assert "rate two a Buy" in lead and "of the one of those with a score for it" in lead
    table = next(b for b in ask.out()["blocks"] if b["kind"] == "table")
    assert table["columns"][-1] == "Net debt to EBITDA" and "doesn't mean no debt" in table["note"]


def test_the_debt_beside_a_low_debt_score_has_its_source(look, database):
    from tearsheet.chat import compare

    stock = look.stock(AAPL)
    item = compare.source(look, stock)
    with database.conn as conn:
        conn.execute(
            "INSERT INTO metrics (run_id, cik, name, value, inputs_json) VALUES (?, ?, ?, ?, ?)",
            ("run-AAPL", AAPL, "net_debt_to_ebitda", 1.24, "{}"),
        )
    block = compare.table(look, [stock], [item], ["rating"], parts=["balance sheet"])
    source = look.pack.item(block.source_ids[-1])
    assert block.data["rows"][0][-1] == "1.2×" and "1.2×" in source.text


def test_a_name_of_several_companies_is_asked_about(names):
    assert len(names.could_be("United")) > 1 and names.could_be("Apple") == []
