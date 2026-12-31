"""What a full pass of graded answers showed: a question about a company's goodwill answered as if
it asked how much to buy, a list without half of its condition, a loss "taken away" twice over, and
things said twice. Every company figure here is made up."""

# ruff: noqa: F811 (fixtures shared with the other Ask tests)
from __future__ import annotations

from dataclasses import replace
from datetime import date

import pytest

from tearsheet.chat import gather, history, house, lookups, notes, parts, sift
from tearsheet.chat.advice import asks_for_advice
from tearsheet.chat.checks import Told, _signs
from tearsheet.chat.figures import tag
from tearsheet.chat.gather import House
from tearsheet.chat.lookups import _opens
from tearsheet.chat.pack import Line
from tearsheet.chat.stocks import Stock
from tests.chat_data import AAPL, add_filing, put_facts
from tests.test_chat_notes import balance, noted  # noqa: F401
from tests.test_chat_practice import YEARLY, names, plan, two, words  # noqa: F401
from tests.test_chat_unseen import filed, on_the_day


def lead(question, *stocks):
    return house.opened(Line("fact", "**It is a Hold.**", ["S1"], style="lead"), question, stocks)


# --- what a question is about -------------------------------------------------------------------


@pytest.mark.parametrize(
    "asked",
    [
        "What is goodwill, and should I be worried about how much of it Apple has?",
        "Should I be worried about Apple's inventory?",
        "should i be concerned about the debt at Apple",
    ],
)
def test_a_worry_about_one_thing_is_a_question_about_that_thing(names, asked):
    assert not asks_for_advice(asked)
    found = plan(asked, names, kind="advice", companies=["Apple"])
    assert found.kind == "data" and found.ciks == [AAPL]
    assert "how much to put" not in lead(asked).text


@pytest.mark.parametrize(
    "asked", ["Should I be worried about Apple?", "How much should I put in Apple?"]
)
def test_a_worry_about_a_stock_is_still_about_the_stock(names, asked):
    assert plan(asked, names, companies=["Apple"]).kind == "advice"


@pytest.mark.parametrize(
    ("asked", "item"), [("how much goodwill does Apple have", "goodwill"),
                        ("Is Apple's inventory piling up?", "inventory")],
)  # fmt: skip
def test_what_a_company_holds_is_looked_up_when_it_is_named(names, asked, item):
    found = plan(asked, names, companies=["Apple"], lookups=["search_filings"])
    assert "history" in found.lookups and found.items[0] == item


def test_goodwill_is_read_from_the_balance_sheet(two, rawstore):
    look = two()
    balance(look, rawstore, Goodwill=(8e9, 9e9), InventoryNet=(3e9, 4e9), Assets=(80e9, 90e9))
    fin = look._facts_of(AAPL)
    for item, value in (("goodwill", 9e9), ("inventory", 4e9), ("total_assets", 90e9)):
        assert history.periods(fin, item, "year")[-1].value == value
    look.filed_history(AAPL, ["goodwill"], by="year")
    assert "goodwill was $9.0 billion" in words(look)[0]


@pytest.mark.parametrize(
    "said",
    ["lost money last year even though their sales went up", "made a loss despite higher sales",
     "were unprofitable while revenue has risen", "lost money although sales are up"],
)  # fmt: skip
def test_both_halves_of_a_condition_are_read(said):
    tests = {(t.name, t.over, t.line) for t in sift.read(f"Which companies {said}?").tests}
    assert tests == {("net_income", False, 0.0), ("sales_growth", True, 0.0)}


def test_sales_that_did_not_go_up_are_not_sales_that_did():
    assert not sift.read("Which companies made a profit when sales have not grown?").tests[1:]


@pytest.mark.parametrize(
    "asked",
    ["What does Apple actually do?", "what kind of company is Apple", "what does apple sell"],
)
def test_what_a_company_does_comes_with_where_its_sales_are_from(names, asked):
    assert "segments" in plan(asked, names, companies=["Apple"], lookups=["overview"]).lookups


def test_losing_money_on_something_is_about_a_part_of_the_business(names):
    asked = "do Apple lose money on every watch they sell?"
    assert plan(asked, names, companies=["Apple"], lookups=["overview"]).lookups[0] == "segments"


def test_a_year_and_what_came_since_is_a_span_of_years(names):
    asked = "Apple made a fortune in 2022 and a lot less since. What happened?"
    assert plan(asked, names, companies=["Apple"], lookups=["history"]).start == 2022


# --- the straight answer ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "asked",
    [
        "I'm down about 30% on Apple. Do I cut my losses or buy more to bring my average down?",
        "should I average down on Apple",
        "I'm up a lot on Apple, should I sell my shares?",
    ],
)
def test_what_to_do_with_shares_someone_holds_is_theirs_to_decide(asked):
    said = lead(asked, Stock(AAPL, "AAPL", "Apple", rating="Hold")).text
    assert said.startswith("**Tearsheet can't say what to do with the Apple shares you hold.**")
    assert "It is a Hold." in said


def test_averaging_down_is_explained_when_it_is_asked_about():
    assert "average" in house.averaging("do I buy more to bring my average down?")[0].text
    assert house.averaging("Should I buy Apple?") == []


def test_one_companys_answer_has_its_newest_sales_and_profit(two, rawstore):
    look = two()
    balance(look, rawstore)
    said = [x.text for x in gather.newest_results(look, AAPL)]
    assert any("revenue" in x for x in said)


# --- saying it right, and once ------------------------------------------------------------------


@pytest.mark.parametrize(
    "text", ["Other items together took away -$12.8 billion.", "The charge wiped out -$2 billion."]
)
def test_what_was_taken_away_has_no_minus(text):
    assert "-" not in _signs(text)


def test_a_day_with_no_year_is_not_a_figure():
    text = "Income for the nine months ended September 30 was $2.9 billion."
    said, values = tag(text, "S1")
    assert [v.value for v in values] == ["$2.9 billion"] and "September 30 was" in said


def test_a_tables_heading_row_is_not_the_table():
    top = (
        "Our management uses the ratio as a measure of how the business is doing, and it is worked"
        " out as set out in the paragraphs above for each of the periods that are shown below, for"
        " every one of our lines of business and for the whole company as well.\n"
        "Three Months Ended September 30, Nine Months Ended September 30, 2026 2025 2026 2025"
        " Margin Ratio Margin Ratio"
    )
    assert _opens(top)
    assert not _opens(top + " Personal lines 12.5 % 87.5 11.4 % 88.6")


def test_a_line_that_opens_as_another_did_repeats_it():
    told = Told("What are the risks?")
    told.add(Line("fact", "**Apple says its future depends on self-driving technology and vans.**"))
    again = Line("fact", "Apple says its future depends on cars people needn't steer.")
    assert told.again(again) and not told.again(again, last=True)


def test_the_other_side_is_not_what_the_reason_already_said():
    other = Line("fact", "The medical care ratio improved from the year before.", ["S2"])
    frame = House(sides={AAPL: {"positive": other}})
    assert frame.other_side(AAPL, "Costs hold it back, and its medical care ratio fell.") is None
    assert frame.other_side(AAPL, "Costs hold it back.") is other


def test_goods_filed_only_as_finished_are_the_inventory(two, rawstore):
    look = two()
    balance(look, rawstore, InventoryFinishedGoodsNetOfReserves=(3e9, 4e9))
    assert history.periods(look._facts_of(AAPL), "inventory", "year")[-1].value == 4e9


def test_finished_goods_beside_other_goods_are_only_a_part(two, rawstore):
    look = two()
    balance(look, rawstore, InventoryFinishedGoodsNetOfReserves=(3e9, 4e9),
            InventoryRawMaterialsNetOfReserves=(1e9, 1e9))  # fmt: skip
    assert history.periods(look._facts_of(AAPL), "inventory", "year") == []


def by_part(**made):
    whole = sum(made.values())
    return parts.Split(
        of="operating_income", by="year", start=date(2025, 10, 1), end=date(2026, 9, 30), total=whole,
        parts=tuple(parts.Part(k, v, v / whole if v > 0 else None, None) for k, v in made.items()),
        url=None, form="10-K", accession="a",
        filed="2026-10-30",
    )  # fmt: skip


@pytest.mark.parametrize(
    ("asked", "said"),
    [
        ("Does Apple lose money on Orchards?", "**Orchards lost $2.0 billion in the year"),
        ("Which parts of Apple make money?", "**Phones made the most of Apple's operating profit"),
    ],
)
def test_a_part_that_lost_money_is_said_to_have(two, asked, said):
    look = two()
    look._show_parts(AAPL, by_part(Phones=9e9, Orchards=-2e9), asked)
    told = words(look)[0]
    assert told.startswith(said) and "-$" not in told
    assert "Orchards lost $2.0 billion" in told


def test_profit_by_part_comes_before_sales_by_part(two, rawstore, monkeypatch):
    look = two()
    balance(look, rawstore)
    sales = replace(by_part(Phones=300e9, Orchards=30e9), of="revenue")
    found = {"revenue": [sales], "operating_income": [by_part(Phones=9e9, Orchards=-2e9)]}
    monkeypatch.setattr(parts, "splits", lambda *a, item, **k: found[item])
    look.taken_apart(AAPL, "Does Apple lose money on Orchards?", profit=True)
    assert "lost" in words(look)[0]


def test_a_question_about_profit_is_not_answered_with_sales_by_country(two, rawstore, monkeypatch):
    look = two()
    balance(look, rawstore)
    away = replace(by_part(China=30e9, Japan=300e9), of="revenue")
    monkeypatch.setattr(parts, "splits", lambda *a, item, **k: [away] if item == "revenue" else [])
    look.taken_apart(AAPL, "Does Apple lose money on Orchards?", profit=True)
    assert not words(look)
    assert any("profit" in m for m in look.pack.missing)


def test_shares_someone_holds_are_not_told_not():
    line = Line(
        "fact", "**Not on Tearsheet's rules today: Apple is a Hold.** It scores 26.", ["S1"]
    )
    held = Stock(AAPL, "AAPL", "Apple", rating="Hold")
    said = house.opened(line, "I'm down 30% on Apple, do I buy more?", [held]).text
    assert "On Tearsheet's rules today, Apple is a Hold." in said and "Not on" not in said


def test_head_office_costs_are_a_cost_and_not_what_was_asked_about(two):
    look = two()
    made = {"Phones": 9e9, "Orchards": -2e9, "Apple-level activities": -5e9}
    look._show_parts(AAPL, by_part(**made), "Does Apple lose money on phones that fold?")
    told = words(look)[0]
    assert told.startswith("**Phones made $9.0 billion")
    assert "Apple-level activities cost $5.0 billion" in told


def test_a_balance_the_company_stopped_filing_is_not_its_newest(two, rawstore):
    look = two()
    balance(look, rawstore, Goodwill=(9e9, None))
    assert history.periods(look._facts_of(AAPL), "goodwill", "year")[-1].value == 9e9
    filed(rawstore, AAPL, Revenues=[(2024, 290e9), (2025, 300e9), (2026, 330e9)])
    doc = history._stored(look.conn, look.raw_dir, AAPL)
    doc["facts"]["us-gaap"]["Goodwill"] = {"units": {"USD": on_the_day([("2024-09-30", 9e9)])}}
    put_facts(rawstore, AAPL, doc)
    fresh = two()
    assert history.periods(fresh._facts_of(AAPL), "goodwill", "year") == []
    fresh.filed_history(AAPL, ["goodwill"], by="year")
    assert any("one figure for goodwill that Tearsheet can read" in m for m in fresh.pack.missing)


def test_what_stands_under_a_heading_is_about_it(noted):
    look = noted(
        "Matters concerning Pippin",
        "Growers have asked for their money back since the storm of 2024, in several courts.",
        "Under the terms agreed in July, 95% of the growers have to take part before anyone is paid.",
        "Matters concerning Russet",
        "Nobody has asked for anything about this one, and nothing has been put aside for it yet.",
    )
    look.search_filings(["Pippin"], ciks=[AAPL], limit=12)
    told = " ".join(i.text for i in look.pack.items if i.kind == "passage")
    assert "95% of the growers" in told and "Nobody has asked" not in told


def test_an_auditors_words_come_after_the_companys(two, database):
    dull = (
        "Addressing the matter involved performing procedures on orchards, orchards and orchards."
    )
    add_filing(database.conn, AAPL, YEARLY, "10-K", "2026-10-30",
               {"auditor's report": [dull], "Item 7": ["Our orchards did well in a dry year, and we picked more apples than in any year before it."]})  # fmt: skip
    look = two()
    look.search_filings(["orchards"], ciks=[AAPL], limit=1)
    told = [i.text for i in look.pack.items if i.kind == "passage"]
    assert "did well" in told[0] and len(told) == 1


@pytest.mark.parametrize(
    ("names", "business"),
    [
        (("Net income", "Provision for income taxes", "Other expense (income), net"), False),
        (
            ("Property operating income", "General and administrative expense", "Gain on sale"),
            False,
        ),
        (("Phones", "Orchards", "Amortization of intangibles", "Corporate"), True),
        (("Phones", "Orchards"), True),
        (("Phones", "Orchards", "Net income"), False),
        (
            ("Gross profit", "Research and development", "Selling, general and administrative"),
            False,
        ),
        (("Income from operations", "Interest income", "Other income (expense), net"), False),
        (("Segment operating income", "Corporate", "Transaction, legal and other costs"), False),
        (("Operating IncomeOperating Margin Americas", "EMEA", "Asia Pacific"), False),
        (("Aeronautics", "Space", "Unallocated items FAS/CAS operating adjustment"), True),
    ],
)
def test_lines_of_the_accounts_are_not_businesses(names, business):
    assert parts.makes_profit(names) is business


# --- the same kinds of mistake, asked another way --------------------------------------------------


def test_a_worry_said_the_other_way_round_is_about_the_thing_too(names):
    asked = "Apple has a lot tied up in inventory. What does that mean and should that worry me?"
    found = plan(asked, names, kind="advice", companies=["Apple"])
    assert found.kind == "data" and "inventory" in found.items


def test_a_worry_beside_a_question_of_buying_is_advice(names):
    asked = "Apple's inventory worries me, should I sell my shares?"
    assert plan(asked, names, kind="advice", companies=["Apple"]).kind == "advice"


@pytest.mark.parametrize(
    ("said", "over"),
    [("even though the share price has dropped over the past year", False),
     ("but whose shares are down", False), ("and the stock price went up", True)],
)  # fmt: skip
def test_a_price_that_moved_is_a_condition(said, over):
    tests = {(t.name, t.over, t.line) for t in sift.read(f"Which are rated Buy {said}?").tests}
    assert tests == {("year_change", over, 0.0)}


def test_losing_cash_is_not_how_much_cash_there_is(names):
    asked = "Does Apple make any money on watches, or is that losing cash too?"
    found = plan(asked, names, companies=["Apple"], lookups=["segments"])
    assert found.lookups == ["segments"]
    assert gather.about_profit(asked)


def test_a_heading_that_shares_one_word_of_a_phrase_is_about_something_else():
    said = "These are the words that stand under it, and there are enough of them to be kept here. "
    texts = ["Supplier finance programs", said * 2, "Water supplier settlement", said * 3]
    assert notes._under(texts, ["water supplier settlement"]) == [3]
    assert notes._under(texts, ["finance programs"]) == [1]


def test_a_rating_today_beside_a_price_over_the_past_year_is_kept(two, monkeypatch, names):
    asked = "which stocks are rated Buy even though the share price has dropped over the past year?"
    want = plan(asked, names, scope="index", lookups=["filter"]).want
    assert want.rating == "Buy" and [t.name for t in want.tests] == ["year_change"]
    assert lookups._condition(want.tests[0]) == "are down over the past year"


def test_a_rating_in_the_past_is_still_not_todays(names):
    asked = "which stocks were rated Buy last year and have dropped since?"
    assert not plan(asked, names, scope="index", lookups=["filter"]).want.rating


@pytest.mark.parametrize(
    "subtotal",
    ["Segment operating earnings/(loss)", "Segment Operating Income", "Total segment profit"],
)
def test_a_subtotal_of_the_businesses_is_taken_apart_too(subtotal):
    """Made up. The subtotal and the head office's lines add up to the whole by themselves."""
    table = (
        "(Dollars in millions) Years ended December 31, 2025 2024 "
        "Planes ($700) ($900) Rockets 490 (200) Repairs 1,010 950 "
        f"{subtotal} 800 (150) Unallocated items, eliminations and other (600) 300 "
        "Pension service cost adjustment 150 100 Earnings from operations $350 $250"
    )
    wholes = [
        (date(2024, 1, 1), date(2024, 12, 31), 250e6, "year"),
        (date(2025, 1, 1), date(2025, 12, 31), 350e6, "year"),
    ]
    found = {whole[1].year: made for whole, made, _ in parts.read(table, wholes)}
    assert {p.name: p.value for p in found[2025]} == {
        "Planes": -700e6,
        "Rockets": 490e6,
        "Repairs": 1010e6,
        "Unallocated items, eliminations and other": -600e6,
        "Pension service cost adjustment": 150e6,
    }
    assert parts.makes_profit([p.name for p in found[2025]])


def test_a_profit_that_follows_a_loss_is_still_taken_apart():
    """Made up. Only this year's figure is a profit SEC's figures can be matched to."""
    table = (
        "(Dollars in millions) Years ended December 31, 2025 2024 "
        "Planes ($700) ($1,900) Rockets 490 (200) Repairs 1,010 950 "
        "Unallocated items, eliminations and other (450) 300 "
        "Earnings/(loss) from operations (GAAP) $350 ($850)"
    )
    wholes = [(date(2025, 1, 1), date(2025, 12, 31), 350e6, "year")]
    [(whole, made, _)] = parts.read(table, wholes)
    assert whole == wholes[0] and [p.name for p in made][:3] == ["Planes", "Rockets", "Repairs"]


def test_a_line_of_the_accounts_costs_and_does_not_lose_money():
    def part(name, value):
        return parts.Part(name, value, None, None)

    made = (
        part("Rockets", 490e6), part("Planes", -700e6),
        part("Pension service cost adjustment", 900e6),
        part("Intangible asset amortization expense", -254e6), part("Repairs", 100e6),
    )  # fmt: skip
    split = parts.Split(
        "operating_income", "year", date(2025, 1, 1), date(2025, 12, 31), 536e6, made,
        "10-K", "2026-01-30", "a", "u", False,
    )  # fmt: skip
    said = lookups._made_and_lost(split, [], "Apple", "operating profit", "2025")
    assert said.startswith("**Rockets made the most of Apple's operating profit in 2025")
    assert "Planes lost $700.0 million" in said
    assert "Intangible asset amortization expense cost $254.0 million" in said
