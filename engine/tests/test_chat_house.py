"""The parts of an answer code writes itself (chat/house.py and gather.frame): the rules' rating
said straight, never a price at which a red-flagged company would turn, and always something to
show."""

from __future__ import annotations

import re
from datetime import timedelta

import pytest

from tearsheet.chat import house
from tearsheet.chat.gather import gather
from tearsheet.chat.plan import Plan
from tearsheet.chat.stocks import Stock
from tearsheet.protocol import AskBlock, AskSource
from tests.chat_data import AAPL, JPM, NOW, NVDA, XOM, add_company, report


@pytest.fixture
def frame(database, tmp_path):
    data = tmp_path / "data"

    def build(question="Should I buy it?", *ciks, now=NOW, **plan):
        plan = Plan(kind="advice", ciks=list(ciks), scope="named" if ciks else "index", **plan)
        got = gather(data / "tearsheet.sqlite", data / "raw", plan, question, now=now)
        for block in got.pack.blocks:
            AskBlock.model_validate(block.out())
        for item in got.pack.items:
            AskSource.model_validate(item.out())
        ids, blocks = {i.id for i in got.pack.items}, {b.id for b in got.pack.blocks}
        for line in all_lines(got):
            assert set(line.sources) <= ids and (line.block is None or line.block in blocks)
            assert line.sources or line.kind != "fact", line
        return got

    return build


def all_lines(got):
    return [*got.house.before, *got.house.why.values(), *got.house.after]


def words(got):
    return "\n".join(f"{x.label or ''}|{x.text}" for x in all_lines(got))


def kinds(got):
    of = {b.id: b.kind for b in got.pack.blocks}
    return [of[x.block] for x in [*got.house.before, *got.house.after] if x.block]


def lead(got):
    return got.house.before[0].text


# --- named companies ----------------------------------------------------------------------------


def test_one_company_gets_everything(frame, database):
    add_company(database.conn, AAPL, "AAPL", score=71)
    got = frame("Should I buy Apple?", AAPL)
    assert lead(got).startswith("**Tearsheet's rules say Buy.** Apple scores 71 out of a hundred")
    assert kinds(got) == ["table", "ranges", "score_parts", "line"]
    why = got.house.why[AAPL]
    assert why.label == "Apple: Buy"
    assert "keeps 25.0% of its sales as operating profit and costs 20 times" in why.text
    assert "The shares are up 25.0% over the past year." in why.text
    assert "The report's case for it: Sales at AAPL rose on strong phone demand." in why.text
    assert "The risk: Memory chips are short at AAPL and costs are rising." in why.text
    assert "unproven" in words(got) and got.follow


def test_a_removed_claim_is_never_used(frame, database):
    add_company(database.conn, AAPL, "AAPL")
    with database.conn:
        database.conn.execute("UPDATE claims SET removed = 1 WHERE stance = 'negative'")
    assert "Memory chips" not in frame("Should I buy Apple?", AAPL).house.why[AAPL].text


def test_no_report_still_answers(frame):
    got = frame("Should I buy JPM?", JPM)
    assert "no rating yet on JPMorgan Chase" in lead(got)
    assert "you can have one written" in lead(got)
    assert kinds(got) == ["table"]


def test_a_company_with_nothing_saved_still_answers(frame):
    got = frame("Should I buy Exxon?", XOM)
    assert "no rating yet" in lead(got) and got.house.why[XOM].text


def test_a_report_that_gave_no_rating_is_not_called_missing(frame, database):
    report(database.conn)
    with database.conn:
        database.conn.execute("DELETE FROM report_levels")
    got = frame("Should I buy Apple?", AAPL)
    assert "gave no rating for Apple" in lead(got) and "written" not in lead(got)


@pytest.mark.parametrize(
    ("ratings", "said"),
    [
        (("Buy", "Buy"), "both are a Buy"),
        (("Hold", "Sell"), "neither is a Buy"),
        (("Buy", "Hold"), "Only Apple is a Buy"),
        (("Hold", "Buy"), "Only Nvidia is a Buy"),
    ],
)
def test_two_companies(frame, database, ratings, said):
    for cik, ticker, rating in zip((AAPL, NVDA), ("AAPL", "NVDA"), ratings, strict=True):
        add_company(database.conn, cik, ticker, rating=rating)
    got = frame("Which should I buy?", AAPL, NVDA)
    assert said in lead(got)
    for rating, name in zip(ratings, ("Apple", "Nvidia"), strict=True):
        assert f"{name}: {rating}|" in words(got)


def test_selling_is_answered_as_selling(frame, database):
    add_company(database.conn, AAPL, "AAPL", rating="Hold")
    assert lead(frame("Should I sell Apple?", AAPL)).startswith(
        "**Not on Tearsheet's rules today: Apple is a Hold.**"
    )


def test_how_much_is_never_said(frame, database):
    add_company(database.conn, AAPL, "AAPL")
    got = frame("How much should I put in Apple?", AAPL)
    assert lead(got).startswith("**Tearsheet can't say how much to put in Apple.**")


def test_the_middle_of_the_range_at_the_price(frame, database):
    add_company(database.conn, AAPL, "AAPL", base=100.0)
    assert "right at today's price" in lead(frame("Should I buy Apple?", AAPL))


# --- red flags ------------------------------------------------------------------------------------


def stock(rating, *, price=100.0, buy=None, sell=None, flag=False, capped=False):
    return Stock(
        AAPL, "AAPL", "Apple", rating=rating, price=price, buy_below=buy, sell_above=sell,
        capped=capped, uncapped="Buy" if capped else rating,
        flags=[("Risk-factor change", "Item 1A changed")] if flag else [],
        risk_changed=("31.2%", "30%") if flag else None,
    )  # fmt: skip


@pytest.mark.parametrize("capped", [True, False])
@pytest.mark.parametrize("price", [50.0, 100.0, 150.0])
@pytest.mark.parametrize(
    ("buy", "sell"), [(90.0, None), (None, 120.0), (90.0, 120.0), (None, None)]
)
def test_a_red_flag_is_never_said_to_turn_at_a_price(capped, price, buy, sell):
    said = house.change(stock("Hold", price=price, buy=buy, sell=sell, flag=True, capped=capped))
    assert said.startswith("no price would change its Hold while its red flag stands")
    assert not re.search(r"\bturns? a (?:Buy|Sell)\b|already (?:below|above)", said)
    if "Below" in said:
        assert "would still block it" in said


@pytest.mark.parametrize(
    ("made", "said"),
    [
        (stock("Buy", buy=120.0), "falls back to a Hold above $120.00"),
        (stock("Buy", buy=90.0), "already above $90.00"),
        (stock("Buy"), "no price alone"),
        (stock("Hold", buy=90.0), "turns a Buy below $90.00"),
        (stock("Hold", buy=110.0), "already below $110.00"),
        (stock("Hold", sell=120.0), "turns a Sell above $120.00"),
        (stock("Hold", buy=90.0, sell=120.0), "; it turns a Sell above"),
        (stock("Hold"), "no price alone"),
        (stock("Sell", sell=80.0), "moves up to a Hold only below $80.00"),
        (stock("Sell", sell=120.0), "already below $120.00"),
        (stock("Sell"), "no price alone"),
    ],
)
def test_what_would_change_a_rating(made, said):
    assert said in house.change(made)


def test_a_flag_that_holds_a_company_back_is_said(frame, database):
    add_company(database.conn, AAPL, "AAPL", rating="Hold", capped=1, flag=True, buy_trigger=120.0)
    text = words(frame("Should I buy Apple?", AAPL))
    assert "Its numbers alone would earn a Buy, but a red flag holds it at Hold." in text
    assert "31.2% of the risk section in its yearly filing changed, over the 30% limit" in text


def test_the_ai_never_reads_a_flagged_companys_buy_price(frame, database):
    add_company(database.conn, AAPL, "AAPL", rating="Hold", flag=True, buy_trigger=90.0)
    got = frame("Should I buy Apple?", AAPL)
    item = got.pack.items[0]
    assert "Below $90.00 the price would be low enough" in words(got)
    assert "$90.00" in item.text and "$90.00" not in item.shown
    assert "no price would change the rating" in item.shown


# --- lists ------------------------------------------------------------------------------------------


def three(conn):
    add_company(conn, AAPL, "AAPL", score=60, price=104.0)
    add_company(conn, NVDA, "NVDA", score=90, price=110.0)
    add_company(conn, JPM, "JPM", rating="Hold", capped=1, flag=True, score=95, buy_trigger=120.0)


def test_a_list(frame, database):
    three(database.conn)
    got = frame("What should I buy today?", count=5)
    assert lead(got) == (
        "**Nvidia comes out on top.** Of the 3 companies in the S&P 500 with a rating, Tearsheet's"
        " rules rate two a Buy, and Nvidia scores highest of them. Then comes Apple."
    )
    assert kinds(got) == ["table", "line"]
    text = words(got)
    assert "**JPMorgan Chase scores even higher, 95, but is only a Hold.**" in text
    assert "on 9 Nov 2026, Nvidia rose 10.0% and Apple 4.0%. Both are rated Buy." in text
    assert got.follow[0] == "Compare Nvidia and Apple side by side"


def test_movers_only_when_the_question_says_today(frame, database):
    three(database.conn)
    assert "biggest moves" not in words(frame("What should I buy?", count=5))


def test_a_shared_top_score_has_no_single_winner(frame, database):
    add_company(database.conn, AAPL, "AAPL", score=90)
    add_company(database.conn, NVDA, "NVDA", score=90)
    got = frame("What should I buy?", count=5)
    assert lead(got).startswith("**Apple and Nvidia come out on top.**")


def test_no_buys_says_so(frame, database):
    add_company(database.conn, AAPL, "AAPL", rating="Hold", score=60)
    got = frame("What should I buy?", count=5)
    assert lead(got).startswith("**None, on Tearsheet's rules today.**")
    assert "highest score belongs to Apple" in lead(got) and "Rating" in str(
        got.pack.blocks[0].data
    )


def test_no_ratings_at_all_still_says_something(frame):
    got = frame("What should I buy?", count=5)
    assert "have a rating yet" in lead(got) and not got.house.stocks


def test_a_list_by_quality(frame, database):
    three(database.conn)
    got = frame("Which stocks are cheap?", count=2, parts=["valuation"])
    assert "it has the best score for cheapness" in lead(got)
    assert got.pack.blocks[0].data["columns"][-1] == "Cheapness"


def test_a_guess_at_who_is_meant_is_said(frame, database):
    three(database.conn)
    assert "No company was named" in words(frame("Should I buy it?", count=5, guessed=True))


# --- what to be careful about -----------------------------------------------------------------------


def test_an_old_report_says_how_old_and_how_far_the_price_moved(frame, database):
    add_company(database.conn, AAPL, "AAPL")
    got = frame("Should I buy Apple?", AAPL, now=NOW + timedelta(days=100))
    assert "**The report on Apple is 106 days old**" in words(got)


def test_a_wide_range_and_an_impossible_one(frame, database):
    add_company(database.conn, AAPL, "AAPL", bear=20.0, bull=300.0)
    add_company(database.conn, NVDA, "NVDA", methods={"Book value": 5000.0})
    text = words(frame("Which should I buy?", AAPL, NVDA))
    assert "**Apple could go either way.** Its 12-month range runs from $20.00 to $300.00" in text
    assert "**Nvidia's price range is left out.**" in text


def test_nothing_is_asked_twice_of_the_same_figure(frame, database):
    """Every dollar amount and percentage code writes is in a source it cites."""
    three(database.conn)
    add_company(database.conn, XOM, "XOM", rating="Sell", buy_trigger=None, buy_reachable=0,
                sell_trigger=80.0, sell_reachable=1)  # fmt: skip
    got = frame("Which should I buy today?", AAPL, NVDA, JPM, XOM)
    texts = {i.id: i.text for i in got.pack.items}
    for line in all_lines(got):
        given = " ".join(texts[s] for s in line.sources)
        for figure in re.findall(r"\$[\d,]+\.\d\d|\d+\.\d%", line.text):
            assert figure in given, (figure, line.text)


def test_a_question_already_asked_is_not_suggested(database, tmp_path):
    add_company(database.conn, AAPL, "AAPL")
    data = tmp_path / "data"

    def follow(question, *asked):
        plan = Plan(kind="data", ciks=[AAPL], lookups=["overview"])
        got = gather(data / "tearsheet.sqlite", data / "raw", plan, question, now=NOW, asked=asked)
        return got.follow

    risks = "What are the biggest risks for Apple?"
    assert risks in follow("How is Apple doing?")
    # However it named the company, now or earlier in the chat. Another company's is still new.
    assert risks not in follow("what are the biggest risks for AAPL")
    assert risks not in follow("How is Apple doing?", "What are the biggest risks for Apple Inc.?")
    assert risks in follow("What are the biggest risks for Nvidia?")


def test_a_few_measures_show_what_they_came_from(database, tmp_path):
    add_company(database.conn, AAPL, "AAPL")
    with database.conn as conn:
        conn.execute(
            "UPDATE metrics SET inputs_json = '{\"revenue\": 5e9}' WHERE cik = ?"
            " AND name = 'operating_margin'",
            (AAPL,),
        )
    data = tmp_path / "data"
    plan = Plan(kind="data", ciks=[AAPL], lookups=["metrics"], measures=["operating_margin"])
    got = gather(data / "tearsheet.sqlite", data / "raw", plan, "Apple's margin?", now=NOW)
    assert "$5.0 billion" in "\n".join(i.text for i in got.pack.items)


@pytest.mark.parametrize(
    ("price", "looks"), [(200.0, "above"), (60.0, "below"), (101.0, "close to")]
)
def test_a_question_of_price_is_answered_by_the_price(frame, database, price, looks):
    add_company(database.conn, AAPL, "AAPL", price=price, base=100.0, bear=50.0, bull=300.0)
    got = frame("Is Apple overvalued?", AAPL)
    assert lead(got).startswith(f"**Apple's price is {looks} Tearsheet's estimate.**")
    assert "today's price" in lead(got)


def test_a_week_and_a_wild_range_on_the_watchlist(database, tmp_path):
    from tearsheet import watchlist
    from tests.chat_data import lookups

    add_company(database.conn, AAPL, "AAPL", price=110.0, year_ago=100.0)
    add_company(database.conn, NVDA, "NVDA", price=100.0, methods={"Cash flow": 5000.0})
    watchlist.add(database.conn, None, ["AAPL", "NVDA"], NOW)
    look = lookups(database, tmp_path)
    look.watchlist()
    rows = {r[0]: r for r in look.pack.blocks[0].data["rows"]}
    assert rows["Apple"][3] == "+10.0%" and rows["Apple"][5] != "left out"
    assert rows["Nvidia"][5] == "left out"
    assert "middle of its range against the price: not available" in look.pack.items[0].text


def test_more_cash_than_debt_is_said_as_net_cash(database, tmp_path):
    from tests.chat_data import add_measure, lookups

    add_company(database.conn, AAPL, "AAPL")
    add_measure(database.conn, "run-AAPL", AAPL, "net_debt_to_ebitda", -0.3)
    with database.conn as conn:
        conn.execute(
            'UPDATE metrics SET inputs_json = \'{"net_debt": -3.75e10, "ebitda": 1.2e11}\''
            " WHERE name = 'net_debt_to_ebitda'"
        )
    look = lookups(database, tmp_path)
    look.metrics([AAPL], ["net_debt_to_ebitda"], inputs=True)
    text = look.pack.items[0].text
    assert "net cash (more cash than debt)" in text and "$37.5 billion" in text
    assert "-$37.5" not in text
