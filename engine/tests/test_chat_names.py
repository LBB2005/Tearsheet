"""Which company a question means (chat/names.py)."""

from __future__ import annotations

import pytest

from tearsheet.chat.names import Names, simple
from tests.chat_data import AAPL, JPM, NVDA, OLD_XOM, XOM
from tests.test_companies import add_report


@pytest.fixture
def names(database) -> Names:
    return Names(database.conn)


@pytest.mark.parametrize(
    ("text", "ticker"),
    [
        ("Google", "GOOGL"),
        ("GOOG", "GOOGL"),
        ("eli lilly", "LLY"),
        ("J&J", "JNJ"),
        ("coca cola", "KO"),
        ("Exxon", "XOM"),
        ("brk-b", "BRK.B"),
        ("McDonald's", "MCD"),
        ("mcdonalds", "MCD"),
        ("$NVDA", "NVDA"),
        ("3M", "MMM"),
    ],
)
def test_a_name_finds_its_company(names, text, ticker):
    cik = names.find(text)
    assert cik is not None and cik == names.find(ticker)


@pytest.mark.parametrize("text", ["Tesco", "General", "", "the", "zzzz", "AB"])
def test_an_unknown_or_unclear_name_finds_none(names, text):
    assert names.find(text) is None


@pytest.mark.parametrize(
    ("question", "found"),
    [
        ("Should I buy NVDA or Apple?", ["NVDA", "AAPL"]),
        ("is it cheap", []),
        ("What did Target say about a price target", ["TGT"]),
        ("what is a price target", []),
        ("compare AT&T, Verizon and T-Mobile", ["T", "VZ", "TMUS"]),
        ("ALL IT costs ON a P/E OF 30", []),
        ("Exxon Mobil vs Chevron's margins", ["XOM", "CVX"]),
        ("How is McDonald's doing", ["MCD"]),
        ("What is Intel's EPS", ["INTC"]),
    ],
)
def test_the_companies_in_a_question(names, question, found):
    assert [names.ticker(c) for c in names.mentioned(question)] == found


def test_simple_drops_what_nobody_types():
    assert simple("The Coca-Cola Company") == "coca cola"
    assert simple("Alphabet Inc. (Class C)") == "alphabet"


def test_a_company_outside_the_index_is_known_once_it_has_a_report(database):
    assert Names(database.conn).find("WDGQ") is None
    with database.conn:
        database.conn.execute(
            "INSERT INTO companies (cik, name) VALUES (99, 'Widget Makers Incorporated')"
        )
        database.conn.execute(
            "INSERT INTO tickers (cik, ticker, date_from) VALUES (99, 'WDGQ', '2026-01-01')"
        )
    add_report(database.conn, "run-w", "rep-w", 99, "WDGQ", "2026-11-01T10:00:00+00:00")
    names = Names(database.conn)
    assert names.find("WDGQ") == 99 and names.find("widget makers") == 99


def test_old_sec_numbers_belong_to_the_company(names):
    assert names.with_old([XOM, AAPL]) == [XOM, OLD_XOM, AAPL]
    assert names.current(OLD_XOM) == XOM and names.current(JPM) == JPM
    assert names.sector(NVDA) == "Information Technology" and len(names.sectors()) == 11


@pytest.mark.parametrize(
    ("text", "tickers"),
    [
        ("Meta, Ford and Goldman grew.", ["META", "F", "GS"]),
        ("HP beat Dell, and Delta beat Citi.", ["HPQ", "DELL", "DAL", "C"]),
        ("nvidia and palantir", ["NVDA", "PLTR"]),
        ("P&G and PG&E", ["PG", "PCG"]),
        ("How is eBay doing?", ["EBAY"]),
        # Words, not companies.
        ("artificial intelligence, a slowdown globally, and it is advisable", []),
        ("a price target, a key point, and a block of shares", []),
        ("United in this, the general public and the first state bank", []),
    ],
)
def test_short_names_and_the_words_that_only_look_like_them(names, text, tickers):
    assert sorted(names.ticker(c) for c in names.mentioned(text)) == sorted(tickers)


def test_places_are_where_each_company_is_named(names):
    text = "Apple sells to Exxon Mobil, and Apple buys from Nvidia."
    assert names.places(text) == [
        (0, AAPL),
        (text.index("Exxon"), XOM),
        (text.rindex("Apple"), AAPL),
        (text.index("Nvidia"), NVDA),
    ]
