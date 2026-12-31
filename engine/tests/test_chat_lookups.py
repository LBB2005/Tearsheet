"""The fixed list of lookups (chat/lookups.py): each reads what is stored and no more."""

from __future__ import annotations

import re
from datetime import date, timedelta

import pytest

from tearsheet import watchlist
from tearsheet.chat import history
from tearsheet.chat.lookups import turns
from tearsheet.chat.pack import Figure, Pack, shorten
from tearsheet.protocol import AskBlock, AskSource
from tests.chat_data import (
    AAPL,
    JPM,
    NOW,
    NVDA,
    OLD_XOM,
    XOM,
    add_filing,
    add_measure,
    add_sections,
    fact,
    facts_doc,
    lookups,
    put_facts,
    sections_json,
    seed,
)

TAG = re.compile(r"\{\{(fig:S\d+\.\d+)\}\}")


@pytest.fixture
def look(database, tmp_path):
    seed(database.conn)
    made = lookups(database, tmp_path)
    yield made
    made.index.close()


def check(pack: Pack) -> None:
    """Every tag the AI is shown has a value, is the source's own, and follows it in the text."""
    for item in pack.items:
        assert TAG.sub("", item.shown) == item.text
        for key in TAG.findall(item.shown):
            assert key in pack.values and key.startswith(f"fig:{item.id}.")
    for item in pack.items:
        AskSource.model_validate(item.out())  # else the page would never get it
    for block in pack.blocks:
        AskBlock.model_validate(block.out())
    ids = {i.id for i in pack.items}
    for block in pack.blocks:
        assert block.source_ids and set(block.source_ids) <= ids


def shown(pack: Pack, n: int = 0) -> str:
    return pack.items[n].text


def test_reports(look):
    look.reports([AAPL, JPM])
    text = shown(look.pack)
    assert "Report of 4 Nov 2026, rated Hold: price then: $100.00" in text
    assert "Report of 2 Sep 2026, rated Buy: price then: $80.00" in text
    assert [r[1] for r in look.pack.blocks[0].data["rows"]] == ["Hold", "Buy"]
    assert look.pack.missing == ["There is no Tearsheet report on JPMorgan Chase (JPM) yet."]
    check(look.pack)


def test_a_hidden_report_is_not_used(look, database):
    with database.conn:
        database.conn.execute(
            "INSERT INTO hidden_reports (report_id, hidden_at) VALUES ('rep-old', 'x')"
        )
    look.reports([AAPL])
    assert "2 Sep 2026" not in shown(look.pack)


def test_one_section(look):
    look.report_section(AAPL, "risks")
    item = look.pack.items[0]
    assert item.text == "Supply of memory chips is short and costs are rising."
    assert item.report_id == "rep-a" and item.section == "risks" and item.links[0]["url"]
    look.report_section(AAPL, "trends")
    look.report_section(JPM, "risks")
    assert len(look.pack.items) == 1 and len(look.pack.missing) == 2
    check(look.pack)


def test_changes(look):
    look.changes(AAPL)
    text = shown(look.pack)
    assert "Rating: Buy before, Hold now." in text
    assert "Price: before: $80.00; now: $100.00; change: 25.0%" in text
    assert "Score (percentile): before: 70; now: 65; change in points: -5" in text
    assert "memory chips" in shown(look.pack, 1) and "tariffs" in shown(look.pack, 2)
    look.changes(NVDA)
    assert "only one report" in look.pack.missing[0]
    check(look.pack)


def test_measures_side_by_side(look):
    look.metrics([AAPL, NVDA], ["operating_margin", "since_report", "estimate_gap"])
    rows = look.pack.blocks[0].data["rows"]
    assert rows[0] == ["Operating margin", "33.0%", "66.0%"]
    assert rows[1][1:] == ["10.0%", "10.0%"]
    assert rows[2][1:] == ["9.1%", "45.5%"]  # 120 against 110, 80 against 55
    check(look.pack)


def test_rank_is_by_code(look, database):
    add_measure(database.conn, "run-a", XOM, "operating_margin", None)
    look.rank(
        "operating_margin", [AAPL, NVDA, JPM, XOM], highest=True, count=2, among="four companies"
    )
    block = look.pack.blocks[0]
    assert [b["label"] for b in block.data["bars"]] == ["NVDA", "JPM"]
    assert "3 of 4 have a saved value" in block.data["note"]
    look.rank("operating_margin", [AAPL, NVDA], highest=False, count=1, among="two")
    assert look.pack.blocks[1].data["bars"][0]["label"] == "AAPL"
    look.rank("asset_growth", [AAPL], highest=True, count=1, among="one")
    assert look.pack.missing == ["No saved values of asset growth for one."]
    check(look.pack)


def quarters(year: int, values, accn="a") -> list[dict]:
    ends = ("03-31", "06-30", "09-30")
    starts = ("01-01", "04-01", "07-01")
    return [
        fact(f"{year}-{s}", f"{year}-{e}", v, f"{year}-{e}", accn)
        for s, e, v in zip(starts, ends, values, strict=False)
    ]


def test_history_works_out_the_fourth_quarter_and_says_so(look, rawstore):
    rows = [
        *quarters(2025, (10e9, 11e9, 12e9)),
        fact("2025-01-01", "2025-09-30", 33e9, "2025-10-30", "a"),
        fact("2025-01-01", "2025-12-31", 46e9, "2026-02-01", "a"),
        *quarters(2026, (12e9, 13e9)),
    ]
    put_facts(rawstore, AAPL, facts_doc("Apple Inc.", rows))
    look.filed_history(AAPL, ["revenue"])
    text = shown(look.pack)
    assert "Quarter ended 31 Dec 2025 (worked out: the year less its first nine months)" in text
    assert "Revenue: $13.0 billion" in text
    assert "Quarter ended 31 Mar 2026: Revenue: $12.0 billion; against a year before: 20.0%" in text
    look.filed_history(AAPL, ["net_income"])
    look.filed_history(JPM, ["revenue"])
    assert len(look.pack.missing) == 2
    check(look.pack)


def test_rolling_twelve_months_are_not_fiscal_years(look, rawstore):
    """Amazon files the twelve months up to every quarter; only its own years are years."""
    ends = [("2025-01-01", "2025-12-31", 40e9), ("2025-04-01", "2026-03-31", 43e9),
            ("2025-07-01", "2026-06-30", 46e9), ("2025-10-01", "2026-09-30", 49e9),
            ("2024-01-01", "2024-12-31", 30e9), ("2024-10-01", "2025-09-30", 37e9),
            ("2023-01-02", "2023-12-31", 20e9)]  # fmt: skip
    rows = [fact(start, end, value, "2026-10-30", "a") for start, end, value in ends]
    nine = fact("2026-01-01", "2026-09-30", 36e9, "2026-10-30", "a")
    put_facts(rawstore, AAPL, facts_doc("Apple Inc.", [*rows, nine]))
    look.filed_history(AAPL, ["revenue"], by="year")
    bars = look.pack.blocks[0].data["bars"]
    assert [b["value"] for b in bars] == [20e9, 30e9, 40e9]
    assert "$40.0 billion in the newest year filed**, which ended 31 Dec 2025, up 33.3%" in (
        look.pack.blocks[0].words
    )
    # Without a nine-month figure to tell them apart, still never two that overlap.
    put_facts(rawstore, NVDA, facts_doc("Nvidia", rows))
    look.filed_history(NVDA, ["revenue"], by="year")
    assert [b["value"] for b in look.pack.blocks[1].data["bars"]] == [37e9, 49e9]


def test_history_reads_the_older_sec_number_too(look, rawstore):
    put_facts(rawstore, OLD_XOM, facts_doc("Old", quarters(2026, (80e9, 85e9), "old")))
    put_facts(
        rawstore,
        XOM,
        facts_doc("New", [fact("2026-07-01", "2026-09-30", 90e9, "2026-10-30", "new")]),
    )
    fin = history.facts_of(
        look.conn, look.raw_dir, XOM, today=NOW.date(), older=look.names.predecessors[XOM]
    )
    assert [p.value for p in history.quarters(fin, "revenue")] == [80e9, 85e9, 90e9]


def test_prices(look):
    look.prices([AAPL])
    text = shown(look.pack)
    assert "Last close, 9 Nov 2026: price: $110.00" in text
    line = look.pack.blocks[0]
    assert line.data["series"][0]["points"][-1] == ["2026-11-09", 110.0]
    assert [m["label"] for m in line.data["marks"]] == ["AAPL report: Hold", "AAPL report: Buy"]
    look.prices([AAPL, NVDA])
    both = look.pack.blocks[1]
    assert both.data["unit"] == "percent"  # each from nothing, on the same first day
    assert [s["points"][0] for s in both.data["series"]] == [["2026-09-01", 0.0]] * 2
    assert both.data["series"][0]["points"][-1] == ["2026-11-09", 0.375]  # 80 to 110
    look.prices([JPM])
    assert "No prices are stored" in look.pack.missing[0]
    check(look.pack)


def test_prices_are_in_todays_shares(look, database):
    from tearsheet.data.prices import PriceStore

    before = [c for _, c in PriceStore(database.conn).closes(NVDA)]
    with database.conn:
        database.conn.execute(
            "INSERT INTO corporate_actions VALUES (?, '', '2026-11-09', 'split', 2.0, 't')",
            (NVDA,),
        )
    look.prices([NVDA])
    first = look.pack.blocks[0].data["series"][0]["points"][0][1]
    assert first == before[0] / 2


def test_rating_rules(look):
    look.rating_rules(AAPL)
    text = shown(look.pack)
    assert "Rated Hold by Tearsheet's rules in the report of 4 Nov 2026" in text
    assert "12-month range: low: $80.00; middle: $110.00; high: $140.00" in text
    assert (
        "Buy trigger, the price below which the rating would turn Buy, everything else as it is:"
        " price: $90.00"
    ) in text
    assert "Sell trigger" not in text  # no price alone reaches it
    assert look.rating_rules(JPM) is None
    check(look.pack)


def test_the_watchlist(look, database):
    look.watchlist()
    assert look.pack.missing == ["The watchlist is empty."]
    watchlist.add(database.conn, None, ["AAPL", "JPM"], NOW)
    look.watchlist()
    rows = look.pack.blocks[0].data["rows"]
    assert {r[0]: r[1] for r in rows} == {"Apple": "Hold", "JPMorgan Chase": "no report"}
    assert look.pack.blocks[0].data["columns"][3] == "Past week"
    check(look.pack)


def test_the_track_record_says_when_there_is_none(look):
    item = look.track_record([AAPL])
    assert "Too early to tell" in item.text and "no rating has been logged" in item.text
    check(look.pack)


def test_filing_passages(look):
    hits = look.search_filings(["memory chip"])
    assert {h.cik for h in hits} == {AAPL, NVDA}
    assert look.pack.searched == ["Searched 2 filings from 2 companies."]
    block = look.pack.blocks[0]
    assert block.kind == "passage" and "Memory chip" in block.data["text"]
    look.search_filings(["zebra stripes"], ciks=[AAPL])
    assert "Nothing about “zebra stripes” was found for Apple Inc. (AAPL)" in look.pack.missing[0]
    check(look.pack)


def test_a_filings_table_is_read_with_the_unit_before_it(look):
    look.search_filings(["iPhone"], ciks=[AAPL])
    written = [v.value for v in look.pack.values.values()]
    assert "$254,098 million" in written
    assert look.pack.blocks[0].data["note"].endswith("(dollars in millions):")


def test_a_long_passage_is_cut_at_a_sentence():
    text = "One sentence here. " * 200
    assert len(shorten(text)) <= 1800 and shorten(text).endswith(".")


def test_nothing_changed_is_not_minus_zero():
    assert Figure("x", "percent", -0.0001).written() == "0.0%"
    assert Figure("x", "percent", -0.01).written() == "-1.0%"


def test_this_year_starts_at_last_years_close(look, database):
    from tests.test_companies import add_close

    day = date(2025, 12, 31)
    while day < date(2026, 9, 1):
        add_close(database.conn, AAPL, day.isoformat(), 88.0)
        day += timedelta(days=7)
    look.prices([AAPL])
    assert "This year so far, from the last close of 2025: change: 25.0%" in shown(look.pack)


@pytest.mark.parametrize(
    ("rating", "capped", "side", "close", "found"),
    [
        ("Hold", 0, "buy", 100.0, [("Buy", "below", "turn Buy", 90.0, False)]),
        ("Hold", 0, "buy", 85.0, [("Buy", "below", "turn Buy", 90.0, True)]),
        ("Hold", 0, "sell", 85.0, [("Sell", "above", "turn Sell", 90.0, False)]),
        ("Hold", 0, "sell", 95.0, [("Sell", "above", "turn Sell", 90.0, True)]),
        ("Buy", 0, "buy", 85.0, [("Buy", "above", "fall back to Hold", 90.0, False)]),
        ("Buy", 0, "buy", 95.0, [("Buy", "above", "fall back to Hold", 90.0, True)]),
        ("Sell", 0, "sell", 95.0, [("Sell", "below", "fall back to Hold", 90.0, False)]),
        ("Hold", 0, "buy", None, [("Buy", "below", "turn Buy", 90.0, False)]),
        ("Hold", 1, "buy", 85.0, []),
        ("Hold", 1, "sell", 95.0, []),
        (None, 0, "buy", 85.0, []),
        ("Hold", 0, None, 85.0, []),
    ],
)
def test_the_prices_that_would_change_a_rating(rating, capped, side, close, found):
    from dataclasses import astuple

    at = {"rating": rating, "capped": capped}
    for s in ("buy", "sell"):
        at |= {f"{s}_trigger": 90.0 if s == side else None, f"{s}_reachable": s == side}
    assert [astuple(t) for t in turns(at, close)] == found


def test_a_newer_press_release_is_named_beside_filed_figures(look, database, rawstore):
    put_facts(rawstore, AAPL, facts_doc("Apple", [
        fact("2026-04-01", "2026-06-30", 90e9, "2026-07-30", "0000320193-26-000009"),
    ]))  # fmt: skip
    look.filed_history(AAPL, ["revenue"])
    assert "press release" not in shown(look.pack)
    add_filing(
        database.conn, AAPL, "0000320193-26-000010", "8-K", "2026-11-02",
        {"Exhibit 99.1": ["Apple today announced results for its fourth quarter."]},
    )  # fmt: skip
    look.pack = Pack()
    look.filed_history(AAPL, ["revenue"])
    assert "These stop at the quarter ended 30 Jun 2026. A press release filed 2 Nov 2026" in (
        shown(look.pack)
    )


def test_a_page_number_is_not_what_leads_into_a_passage():
    from tearsheet.chat.lookups import _leads_in

    assert _leads_in(["23"]) is None and _leads_in(["(408) 555-0100"]) is None
    assert _leads_in([]) is None
    assert _leads_in(["Net sales by category were as follows:"]).startswith("Net sales")


def test_a_report_sentence_goes_when_its_figure_has_moved(look, database):
    """An update carries a section's old words, so a figure in them can be a quarter old while
    the tables show today's. A figure code filled in always has a decimal."""
    margin = "It keeps {} of sales on trailing revenue of $10.0 billion."
    moved, still = margin.format("65.2%"), margin.format("25.0%")
    typed = "Sales rose 21% and Axon 2.0 is on sale."
    rate = "The 10-year yield is {}."
    data = sections_json(
        {"business": [moved, still, typed], "trends": [rate.format("4.8%"), rate.format("4.9%")]}
    )
    data["sections"][-1]["paragraphs"] = ["Economic series (FRED): DGS10 4.9% (11 Dec 2026)."]
    report_id = look.standing(AAPL).report_id
    with database.conn as conn:
        conn.execute("DELETE FROM sections WHERE report_id = ?", (report_id,))
    add_sections(database.conn, report_id, data)
    with database.conn as conn:
        conn.execute(
            "UPDATE metrics SET value = 0.25, inputs_json = '{\"revenue\": 1e10}'"
            " WHERE cik = ? AND name = 'operating_margin'",
            (AAPL,),
        )
    look.report_section(AAPL, "business")
    look.report_section(AAPL, "trends")
    business, trends = (i.text for i in look.pack.items)
    assert moved not in business and still in business and typed in business
    assert rate.format("4.8%") not in trends and rate.format("4.9%") in trends
    assert [s for s in look.pack.searched if "figures have changed since" in s]
    check(look.pack)


# --- what a company owes and holds, period by period ------------------------------------------


def held(end: str, val: float, filed: str = "2026-10-30") -> dict:
    """A balance sheet figure: it has a day, not a period."""
    return {"end": end, "val": val, "accn": "a", "fy": int(end[:4]), "fp": "FY", "form": "10-K",
            "filed": filed}  # fmt: skip


def balance_doc() -> dict:
    """Three fiscal years: revenue, borrowings, a finance lease, cash and short-term investments."""
    years = ("2024-09-30", "2025-09-30", "2026-09-30")
    rows = [
        fact(f"{int(e[:4]) - 1}-10-01", e, v, "2026-10-30", "a")
        for e, v in zip(years, (80e9, 90e9, 100e9), strict=True)
    ]
    doc = facts_doc("Apple Inc.", rows)
    for tag, values in {
        "LongTermDebtNoncurrent": (40e9, 35e9, 30e9),
        "LongTermDebtCurrent": (5e9, 5e9, 4e9),
        "CashAndCashEquivalentsAtCarryingValue": (10e9, 12e9, 15e9),
        "ShortTermInvestments": (20e9, 20e9, 21e9),
    }.items():
        doc["facts"]["us-gaap"][tag] = {
            "units": {"USD": [held(e, v) for e, v in zip(years, values, strict=True)]}
        }
    return doc


def test_debt_and_cash_by_year(look, rawstore):
    put_facts(rawstore, AAPL, balance_doc())
    look.filed_history(AAPL, ["total_debt", "cash", "cash_only"], by="year")
    debt, cash, alone = look.pack.blocks
    assert [b["value"] for b in debt.data["bars"]] == [45e9, 40e9, 34e9]
    assert [b["label"] for b in debt.data["bars"]] == ["30 Sep 2024", "30 Sep 2025", "30 Sep 2026"]
    assert [b["value"] for b in cash.data["bars"]] == [30e9, 32e9, 36e9]
    assert [b["value"] for b in alone.data["bars"]] == [10e9, 12e9, 15e9]
    text = shown(look.pack)
    assert "At 30 Sep 2026: Total debt: $34.0 billion; against a year before: -15.0%" in text
    assert "Year ended" not in text  # a balance is held on a day
    assert (
        "total debt was $34.0 billion** on 30 Sep 2026, down 15.0% on a year before" in debt.words
    )
    assert not look.pack.missing
    check(look.pack)


def test_debt_by_quarter_and_a_company_that_files_none(look, rawstore):
    doc = facts_doc("Apple Inc.", quarters(2026, (10e9, 11e9, 12e9)))
    doc["facts"]["us-gaap"]["LongTermDebtNoncurrent"] = {
        "units": {"USD": [held("2026-06-30", 7e9), held("2026-09-30", 6e9)]}
    }
    put_facts(rawstore, AAPL, doc)
    look.filed_history(AAPL, ["total_debt", "cash"])
    assert [b["value"] for b in look.pack.blocks[0].data["bars"]] == [7e9, 6e9]
    assert len(look.pack.blocks) == 1
    assert "no filed figure for cash" in look.pack.missing[0]


# --- no empty quotes --------------------------------------------------------------------------


def quotes(look) -> list[str]:
    return [b.data["text"] for b in look.pack.blocks if b.kind == "passage"]


def test_a_line_that_only_opens_a_table_comes_with_the_table(look):
    look.search_filings(["net sales by category"], ciks=[AAPL])
    assert len(quotes(look)) == 1
    assert quotes(look)[0].startswith("The following table shows net sales by category")
    assert "iPhone $ 254,098" in quotes(look)[0]
    assert "$254,098 million" in [v.value for v in look.pack.values.values()]
    check(look.pack)


def test_a_heading_comes_with_what_is_under_it_and_a_pointer_is_no_quote(look, database):
    add_filing(database.conn, AAPL, "0000320193-26-000009", "10-Q", "2026-08-01", {
        "Part I Item 2": [
            "Helium Supply Contracts and Purchase Commitments",
            "The company signed two contracts that run until 2031.",
            "Refer to Note 9, Helium Contracts, for more information on our helium contracts.",
        ],
        "Part I Item 3": ["Exposure to Helium Prices"],
    })  # fmt: skip
    look.index.fill()
    look.search_filings(["helium"], ciks=[AAPL])
    assert quotes(look) == [
        "Helium Supply Contracts and Purchase Commitments\nThe company signed two contracts that run until 2031."
    ]
    check(look.pack)


def test_a_list_comes_with_its_points(look, database):
    add_filing(database.conn, AAPL, "0000320193-26-000009", "10-Q", "2026-08-01", {
        "Part I Item 2": [
            "Helium costs may rise for several reasons, including:",
            "• mines closing earlier than planned;",
            "• export limits.",
            "Our offices are leased.",
        ],
    })  # fmt: skip
    look.index.fill()
    look.search_filings(["helium"], ciks=[AAPL])
    assert quotes(look)[0].endswith("export limits.")


def test_a_run_of_table_cells_is_not_what_leads_into_a_passage():
    from tearsheet.chat.lookups import _leads_in

    cells = (
        "Income Before Tax Segment Sales 2026 2025 Innovative Medicine 5,123 4,870 38.1 % 36.2 %"
    )
    assert _leads_in([cells]) is None
    assert _leads_in(["Customer growth is driven by population growth in the Carolinas."]) is None
    assert _leads_in(["Liquidity and Capital Resources"]) == "Liquidity and Capital Resources"
