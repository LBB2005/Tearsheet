"""Tags on a filing's figures (chat/figures.py)."""

from __future__ import annotations

import pytest

from tearsheet.chat.figures import scale_of, table_like, tag


def values(text, before=(), **more):
    return [v.value for v in tag(text, "S1", before=before, **more)[1]]


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("Revenues were $112.7 billion, up 21%.", ["$112.7 billion", "21%"]),
        ("Margin fell (4)% to $(1.2) billion.", ["-4%", "-$1.2 billion"]),
        ("On January 25, 2026 it paid 30 cents.", ["January 25, 2026", "30 cents"]),
        ("The report of 14 Dec 2026, priced then.", ["14 Dec 2026"]),
        ("Sales in 2026 rose 3 percentage points.", ["3 percentage points"]),
        ("Item 1A lists a 10-K and a 12-month range.", []),
        ("The S&P 500 rose 12 percent.", ["12 percent"]),
        ("Net debt was 1.5 times earnings.", ["1.5 times"]),
        ("We have 164,000 employees.", ["164,000"]),
    ],
)
def test_prose(text, found):
    assert values(text, prose=True) == found


def test_a_tag_follows_its_figure():
    text, found = tag("Sales rose 21% to $5 million.", "S3", prose=True)
    assert text == "Sales rose 21%{{fig:S3.1}} to $5 million{{fig:S3.2}}."
    assert [v.key for v in found] == ["fig:S3.1", "fig:S3.2"]


CELLS = "2026 Change 2025 Change 2024 iPhone $ 254,098 21 % $ 209,586 4 % $ 201,183"


def test_a_tables_numbers_need_their_unit():
    assert table_like(CELLS)
    assert values(CELLS) == ["21%", "4%"]
    lead = ["Net sales by category (dollars in millions):"]
    assert values(CELLS, lead)[:3] == ["$254,098 million", "21%", "$209,586 million"]


def test_two_units_are_no_unit():
    assert scale_of("in millions, except shares in thousands") == (None, False)
    assert scale_of("cells", ["(in thousands)"]) == ("thousand", False)
    assert scale_of("cells", ["(dollars in millions)", "(in thousands)"]) == ("million", True)


def test_a_small_table_number_is_never_scaled():
    cells = "Earnings per share $ 2.84 $ 2.40 Net income $ 42,097 $ 36,330 Shares 14,748 15,150"
    found = values(cells, ["(in millions, except per share amounts)"])
    assert "$2.84 million" not in found and "$42,097 million" in found


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("We paid $3.2B and then $7.5M.", ["$3.2 billion", "$7.5 million"]),
        ("We paid $3.2 bn.", ["$3.2 billion"]),
        ("We expect between $1.2 and $1.5 billion.", ["$1.5 billion"]),
        ("Costs of $4 to $5 million.", ["$5 million"]),
        ("Margins of 4% to 5%.", ["4%", "5%"]),
        # Prose beside a table: nobody can tell which of its numbers "in millions" covers.
        ("(In millions) We have 164,000 employees and sales of $41,000.", []),
    ],
)
def test_a_unit_is_never_lost_or_guessed(text, found):
    got = values(text, prose=True)
    assert [v for v in got if v not in ("164,000", "$41,000")] == found
    assert not any("164,000 million" in v for v in got)


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("We repaid €650 million of notes.", ["€650 million"]),
        ("It cost US$5 billion and C$2 billion.", ["$5 billion", "C$2 billion"]),
        ("It cost 650 million euros.", []),
        ("Our 11 3/4% notes, a 25 cents dividend and 150 bps.", ["25 cents", "150 bps"]),
        ("On 9/30/2026 we closed.", []),
        ("Yield 3.19 %3.17%3.00%2 bps", []),
    ],
)
def test_the_money_and_the_small_units_are_kept(text, found):
    assert values(text, prose=True) == found


def test_a_row_of_counts_is_never_money_however_long_it_is():
    cells = (
        "Assets $ 90,000 Deposits 27,581 21,826 14,203 Employees 49,610 47,530 44,196 Treasury stock 27,604,513"
        " shares 13,922,820 shares Total 29,177 29,027"
    )
    found = values(cells, ["(dollars in millions)"])
    assert found == [
        "$90,000 million",
        "$27,581 million",
        "$21,826 million",
        "$14,203 million",
        "$29,177 million",
        "$29,027 million",
    ]


@pytest.mark.parametrize(
    "cells",
    [
        "2026 2025 Heavy-duty 63,700 65,100 Medium-duty 100,000 98,300 Total 163,700 163,400",
        "2026 2025 Revenue $ 9,100 $ 8,800 Lots owned 62,200 60,100 Total tractors 2,003 1,998",
        "2026 2025 Net sales $ 9,100 $ 8,800 Weighted average: Basic 14,948 Diluted 15,005 14,990",
    ],
)
def test_things_that_are_counted_are_never_in_millions(cells):
    counts = [v for v in values(cells, ["(in millions)"]) if not v.startswith("$")]
    assert counts == []


def test_a_figure_in_thousands_in_a_sentence_of_cells_is_not_used_bare():
    assert values("Passengers (thousands) 181,053 were carried by us in the year.") == []


def test_a_date_in_brackets_is_a_date():
    assert values("the newer report (14 Dec 2026)", prose=True) == ["14 Dec 2026"]


def test_a_dollar_amount_whose_unit_may_be_said_elsewhere_is_not_used():
    """ "Membership fees were $5,907" in a filing that says "in millions" pages earlier."""
    assert values("Membership fees were $5,907, up from $5,323 the year before.") == []
    assert values("We paid $0.53 a share, and $1,500 per home.") == ["$0.53", "$1,500"]
    assert values("The report put it at $1,272 then.", prose=True) == ["$1,272"]
