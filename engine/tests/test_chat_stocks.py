"""One company's saved numbers (chat/stocks.py) and what is drawn from them (chat/compare.py).
Every expected figure is worked out here by hand, from the invented prices and reports."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from tearsheet.chat import compare
from tearsheet.chat.names import Names
from tearsheet.chat.pack import Pack
from tearsheet.chat.stocks import PARTS, past_year, plain, short, signed, trading_days
from tests.chat_data import AAPL, JPM, NVDA, XOM, add_company, lookups, report
from tests.test_companies import add_close


@pytest.fixture
def make(database, tmp_path):
    opened = []

    def build():
        look = lookups(database, tmp_path)
        opened.append(look)
        return look

    yield build
    for look in opened:
        look.index.close()


def cells(block, ticker):
    """One company's row of a table, by column heading."""
    row = block.data["rows"][block.data["tickers"].index(ticker)]
    return dict(zip(block.data["columns"], row, strict=True))


def test_every_figure_comes_from_what_is_saved(make, database):
    add_company(database.conn, AAPL, "AAPL", price=120.0, year_ago=80.0, before=125.0, eps=6.0,
                margin=0.334, bear=60.0, base=150.0, bull=240.0, score=71)  # fmt: skip
    look = make()
    s = look.stock(AAPL)
    assert (s.price, s.price_day) == (120.0, date(2026, 11, 9))
    assert s.day_change == pytest.approx(120 / 125 - 1)
    assert s.year_change == pytest.approx(0.5)
    assert (s.margin, s.eps, s.pe) == (0.334, 6.0, 20.0)
    assert s.to_middle == pytest.approx(0.25)
    row = cells(compare.table(look, [s], [compare.source(look, s)], list(compare.COLUMNS)), "AAPL")
    assert row == {
        "Stock": "Apple",
        "Rating": "Buy",
        "Score": "71",
        "Price": "$120.00",
        "Past year": "+50.0%",
        "Profit margin": "33.4%",
        "P/E": "20×",
        "Middle of range vs price": "+25.0%",
    }


def test_the_chart_ends_at_the_tables_figure(make, database):
    add_company(database.conn, AAPL, "AAPL", price=120.0, year_ago=80.0)
    look = make()
    s = look.stock(AAPL)
    [line] = compare.year_chart(look, [s], [compare.source(look, s)]).data["series"]
    assert line["points"][0] == ["2025-11-07", 0.0]
    assert line["points"][-1] == ["2026-11-09", 0.5]


def test_a_split_never_looks_like_a_fall(make, database):
    """Four for one after the report: the older closes, and the profit per share, are quartered."""
    add_company(database.conn, NVDA, "NVDA", price=50.0, year_ago=160.0, before=48.0, eps=8.0)
    with database.conn:
        database.conn.execute(
            "INSERT INTO corporate_actions VALUES (?, '', '2026-11-06', 'split', 4.0, 't')", (NVDA,)
        )
    s = make().stock(NVDA)
    assert s.year_change == pytest.approx(50 / 40 - 1)
    assert s.eps == 2.0 and s.pe == 25.0


def test_a_loss_has_no_pe(make, database):
    add_company(database.conn, AAPL, "AAPL", eps=-1.5)
    look = make()
    s = look.stock(AAPL)
    item = compare.source(look, s)
    assert s.pe is None and s.loss and "made a loss" in item.text
    assert cells(compare.table(look, [s], [item], ["pe"]), "AAPL")["P/E"] == "made a loss"


def test_what_is_missing_is_said_and_never_a_zero(make, database):
    add_company(database.conn, AAPL, "AAPL", score=None, year_ago=None, margin=None, eps=None)
    look = make()
    s = look.stock(AAPL)
    assert (s.score, s.year_change, s.margin, s.pe) == (None, None, None, None)
    row = cells(compare.table(look, [s], [compare.source(look, s)], list(compare.COLUMNS)), "AAPL")
    for column in ("Score", "Past year", "Profit margin", "P/E"):
        assert row[column] == "not available", column
    empty = look.stock(JPM)  # nothing saved at all
    row = cells(compare.table(look, [empty], [compare.source(look, empty)], ["price"]), "JPM")
    assert row["Price"] == "not available"


def test_a_change_over_the_day_is_one_days(make, database):
    """The close before is Tuesday's, so the change isn't Monday's."""
    add_company(database.conn, AAPL, "AAPL")
    with database.conn:
        database.conn.execute("DELETE FROM prices_daily WHERE date = '2026-11-06'")
        add_close(database.conn, AAPL, "2026-11-03", 90.0)
    assert make().stock(AAPL).day_change is None


def test_prices_that_belong_to_another_company_are_dropped():
    old = [(date(2025, 6, 2) + timedelta(days=n), 10.0) for n in range(5)]
    own = [(date(2026, 3, 2) + timedelta(days=n), 90.0) for n in range(5)]
    assert trading_days(old + own) == own
    weekend = [(date(2026, 3, 6), 1.0), (date(2026, 3, 7), 5.0), (date(2026, 3, 9), 2.0)]
    assert [c for _, c in trading_days(weekend)] == [1.0, 2.0]


def test_a_year_needs_a_close_from_a_year_ago():
    end = date(2026, 11, 9)
    short_run = [(end - timedelta(days=7 * n), 1.0) for n in range(40)][::-1]
    assert past_year(short_run) == []
    assert past_year([]) == []
    full = [(end - timedelta(days=7 * n), 1.0) for n in range(60)][::-1]
    assert past_year(full)[0][0] == end - timedelta(days=371)


def test_a_range_built_on_an_impossible_value_is_left_out(make, database):
    add_company(database.conn, AAPL, "AAPL", methods={"Cash flow": 110.0, "Book value": 1100.0})
    look = make()
    s = look.stock(AAPL)
    item = compare.source(look, s)
    assert s.range_fault and not s.has_range and s.to_middle is None
    assert compare.ranges(look, [s], [item]) is None
    assert "left out" in item.text and "$110.00" not in item.text
    assert cells(compare.table(look, [s], [item], ["middle"]), "AAPL")[
        "Middle of range vs price"
    ] == "left out"  # fmt: skip


def test_a_red_flag_and_what_the_numbers_gave(make, database):
    add_company(database.conn, AAPL, "AAPL", rating="Hold", capped=1, flag=True, buy_trigger=105.0)
    s = make().stock(AAPL)
    assert (s.rating, s.capped, s.uncapped) == ("Hold", True, "Buy")
    assert s.flags[0][0] == "Risk-factor change" and s.risk_changed == ("31.2%", "30%")


def test_the_score_parts(make, database):
    add_company(database.conn, AAPL, "AAPL")
    look = make()
    s = look.stock(AAPL)
    block = compare.score_parts(look, [s], [compare.source(look, s)])
    assert block.data["columns"][1:] == list(PARTS.values())
    assert block.data["rows"] == [["Apple", "80", "40", "70", "55", "30", "60"]]


@pytest.mark.parametrize(
    ("value", "text"),
    [
        (0.041, "+4.1%"),
        (-0.041, "−4.1%"),
        (-0.0004, "0.0%"),
        (0.0, "0.0%"),
        (None, "not available"),
    ],
)
def test_a_change_with_its_sign(value, text):
    assert signed(value) == text


def test_the_size_of_a_change():
    assert plain(-0.25) == "25.0%"


@pytest.mark.parametrize(
    ("name", "said"),
    [("Apple Inc.", "Apple"), ("JPMorgan Chase & Co.", "JPMorgan Chase"), ("Aon plc", "Aon"),
     ("Coca-Cola Company", "Coca-Cola"), ("Alphabet Inc.", "Alphabet"), ("HP Inc.", "HP")],
)  # fmt: skip
def test_names_as_people_say_them(name, said):
    assert short(name) == said


# --- lists --------------------------------------------------------------------------------------


def four(conn):
    add_company(conn, AAPL, "AAPL", score=60, price=100.0, before=100.0)
    add_company(conn, NVDA, "NVDA", score=90, price=110.0, before=100.0,
                parts={**{k: 50 for k in PARTS}, "valuation": 95})  # fmt: skip
    add_company(conn, JPM, "JPM", rating="Hold", capped=1, flag=True, score=95, buy_trigger=120.0,
                price=90.0, before=100.0)  # fmt: skip
    add_company(conn, XOM, "XOM", rating="Sell", score=10, buy_trigger=None, buy_reachable=0,
                sell_trigger=80.0, sell_reachable=1, price=100.0, before=99.0)  # fmt: skip


def names(stocks):
    return [s.ticker for s in stocks]


def test_a_list_of_buys_is_by_score_and_names_what_a_flag_holds_back(make, database):
    four(database.conn)
    out = compare.screen(make(), [AAPL, NVDA, JPM, XOM], "companies", side="Buy", parts=[], count=5)
    assert (names(out.picks), names(out.held)) == (["NVDA", "AAPL"], ["JPM"])
    assert (out.covered, out.rated, out.chosen) == (4, 4, 2)
    assert (names(out.up), names(out.down)) == (["NVDA", "XOM"], ["JPM"])
    assert out.picks[0].margin == 0.25  # the picks are read whole


def test_a_list_to_sell_starts_at_the_lowest_score(make, database):
    four(database.conn)
    out = compare.screen(make(), [AAPL, NVDA, XOM], "companies", side="Sell", parts=[], count=5)
    assert (names(out.picks), names(out.held), out.chosen) == (["XOM"], [], 1)


def test_a_list_by_quality_is_by_its_score_part(make, database):
    four(database.conn)
    out = compare.screen(make(), [AAPL, NVDA, JPM], "x", side="", parts=["valuation"], count=2)
    assert names(out.picks) == ["NVDA", "JPM"]  # 95, then 70 and 70 with the higher score


def test_no_buys_gives_the_highest_scores_and_says_none_was_chosen(make, database):
    four(database.conn)
    out = compare.screen(make(), [JPM, XOM], "companies", side="Buy", parts=[], count=5)
    assert (out.chosen, names(out.picks)) == (0, ["JPM", "XOM"])


def test_a_mover_with_an_older_price_is_not_todays(make, database):
    four(database.conn)
    with database.conn:
        database.conn.execute(
            "DELETE FROM prices_daily WHERE cik = ? AND date = '2026-11-09'", (JPM,)
        )
    out = compare.screen(make(), [AAPL, NVDA, JPM], "x", side="Buy", parts=[], count=5)
    assert "JPM" not in names(out.up + out.down)


def test_a_report_with_no_score_is_not_ranked(make, database):
    report(database.conn, score_percentile=None)
    out = compare.screen(make(), [AAPL], "x", side="Buy", parts=[], count=5)
    assert (out.rated, out.picks) == (0, [])


def test_the_fixture_names(database):
    assert Names(database.conn).ticker(XOM) == "XOM" and Pack().items == []
