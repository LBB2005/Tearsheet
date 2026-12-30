"""Financial statement normalization (design item 22)."""

from __future__ import annotations

from datetime import date

import pytest

from tearsheet.data.prices import split_factor_after
from tearsheet.normalize import Financials


def fact(start, end, val, filed, *, form="10-Q", fp="Q1", accn=None):
    row = {
        "end": end,
        "val": val,
        "filed": filed,
        "form": form,
        "fp": fp,
        "accn": accn or f"a-{filed}",
    }
    if start:
        row["start"] = start
    return row


def facts(us_gaap: dict, dei: dict | None = None) -> dict:
    def units(tag_rows):
        return {tag: {"units": {unit: rows}} for tag, (unit, rows) in tag_rows.items()}

    return {
        "cik": 1,
        "entityName": "Example Co",
        "facts": {"us-gaap": units(us_gaap), "dei": units(dei or {})},
    }


# A September fiscal year, like Apple's.
REVENUE = (
    "USD",
    [
        fact("2024-09-29", "2025-09-27", 400.0, "2025-10-31", form="10-K", fp="FY"),
        fact("2024-09-29", "2024-12-28", 120.0, "2025-01-31"),
        fact("2024-09-29", "2025-03-29", 220.0, "2025-05-02", fp="Q2"),
        fact("2024-09-29", "2025-06-28", 310.0, "2025-08-01", fp="Q3"),
        fact("2025-09-28", "2025-12-27", 140.0, "2026-01-30"),
        fact("2025-09-28", "2026-03-28", 250.0, "2026-05-01", fp="Q2"),
        fact("2025-12-28", "2026-03-28", 110.0, "2026-05-01", fp="Q2"),
    ],
)


def test_trailing_12_months_from_the_year_and_the_year_to_date():
    f = Financials(
        facts({"RevenueFromContractWithCustomerExcludingAssessedTax": REVENUE}),
        as_of=date(2026, 6, 1),
    )
    ttm = f.ttm("revenue")
    # 400 + 250 (this year to date) − 220 (last year to date).
    assert ttm.value == pytest.approx(430.0)
    assert ttm.end == date(2026, 3, 28)
    assert ttm.tag == "RevenueFromContractWithCustomerExcludingAssessedTax"


def test_trailing_12_months_at_a_year_end_is_the_year():
    f = Financials(facts({"Revenues": REVENUE}), as_of=date(2025, 11, 15))
    assert f.ttm("revenue").value == 400.0
    assert f.ttm("revenue").end == date(2025, 9, 27)


def test_a_value_filed_after_the_run_date_is_not_used():
    restated = (
        "USD",
        [
            *REVENUE[1],
            fact("2024-09-29", "2025-09-27", 390.0, "2026-06-15", form="10-K/A", fp="FY"),
        ],
    )
    before = Financials(facts({"Revenues": restated}), as_of=date(2026, 6, 1))
    after = Financials(facts({"Revenues": restated}), as_of=date(2026, 7, 1))
    assert before.ttm("revenue").value == pytest.approx(430.0)
    assert after.ttm("revenue").value == pytest.approx(420.0)  # the restatement is used once filed


def test_the_first_tag_with_current_values_is_used():
    stale = ("USD", [fact("2018-09-30", "2019-09-28", 260.0, "2019-11-01", form="10-K", fp="FY")])
    f = Financials(
        facts({"Revenues": stale, "RevenueFromContractWithCustomerExcludingAssessedTax": REVENUE}),
        as_of=date(2026, 6, 1),
    )
    assert f.ttm("revenue").tag == "RevenueFromContractWithCustomerExcludingAssessedTax"


def _scaled(series, k: float):
    unit, rows = series
    return unit, [{**r, "val": r["val"] * k} for r in rows]


def test_total_revenue_comes_before_revenue_from_contracts_with_customers():
    # Like Berkshire: contracts with customers are only part of the total (premiums, rent and
    # interest are the rest), and both are reported for the same periods.
    f = Financials(
        facts(
            {
                "RevenueFromContractWithCustomerExcludingAssessedTax": _scaled(REVENUE, 0.7),
                "Revenues": REVENUE,
            }
        ),
        as_of=date(2026, 6, 1),
    )
    assert f.ttm("revenue").tag == "Revenues"
    assert f.ttm("revenue").value == pytest.approx(430.0)


def test_a_banks_revenue_net_of_interest_expense_comes_first():
    f = Financials(
        facts({"Revenues": _scaled(REVENUE, 1.5), "RevenuesNetOfInterestExpense": REVENUE}),
        as_of=date(2026, 6, 1),
    )
    assert f.ttm("revenue").tag == "RevenuesNetOfInterestExpense"


def test_balance_items_now_and_a_year_earlier():
    assets = (
        "USD",
        [
            fact(None, "2025-03-29", 900.0, "2025-05-02"),
            fact(None, "2025-09-27", 950.0, "2025-10-31", form="10-K", fp="FY"),
            fact(None, "2026-03-28", 1000.0, "2026-05-01", fp="Q2"),
        ],
    )
    f = Financials(facts({"Assets": assets}), as_of=date(2026, 6, 1))
    assert f.latest("total_assets").value == 1000.0
    assert f.year_ago("total_assets").value == 900.0
    assert f.average("total_assets") == pytest.approx(950.0)


def test_total_debt_adds_the_parts_and_leaves_out_operating_leases():
    instant = lambda v: ("USD", [fact(None, "2026-03-28", v, "2026-05-01", fp="Q2")])  # noqa: E731
    f = Financials(
        facts(
            {
                "LongTermDebtNoncurrent": instant(80.0),
                "LongTermDebtCurrent": instant(10.0),
                "CommercialPaper": instant(5.0),
                "OperatingLeaseLiabilityNoncurrent": instant(7.0),
                "OperatingLeaseLiabilityCurrent": instant(1.0),
            }
        ),
        as_of=date(2026, 6, 1),
    )
    assert f.latest("total_debt").value == 95.0
    assert f.latest("lease_liabilities").value == 8.0


def debt(now: dict, before: dict | None = None):
    """Total debt from made-up tags dated at the newest balance sheet (28 Mar 2026), and from
    others last filed in the September 2025 10-K."""
    rows: dict = {"Assets": [fact(None, "2026-03-28", 1000.0, "2026-05-01", fp="Q2")]}
    for tag, v in now.items():
        rows.setdefault(tag, []).append(fact(None, "2026-03-28", v, "2026-05-01", fp="Q2"))
    for tag, v in (before or {}).items():
        rows.setdefault(tag, []).append(fact(None, "2025-09-27", v, "2025-10-31", form="10-K"))
    for r in rows.values():
        r.sort(key=lambda x: x["end"])
    f = Financials(facts({t: ("USD", r) for t, r in rows.items()}), as_of=date(2026, 6, 1))
    value = f.latest("total_debt")
    return value and value.value


@pytest.mark.parametrize(
    ("tags", "total"),
    [
        # The current part filed together with finance leases.
        (
            {
                "LongTermDebtAndCapitalLeaseObligations": 80.0,
                "LongTermDebtAndCapitalLeaseObligationsCurrent": 20.0,
            },
            100.0,
        ),
        # Notes under their own names.
        ({"LongTermNotesAndLoans": 80.0, "NotesPayableCurrent": 9.0}, 89.0),
        ({"ConvertibleLongTermNotesPayable": 60.0, "ConvertibleNotesPayableCurrent": 10.0}, 70.0),
        ({"SeniorLongTermNotes": 18.0}, 18.0),
        ({"LongTermNotesPayable": 17.0, "NotesPayableCurrent": 0.0}, 17.0),
        ({"UnsecuredLongTermDebt": 34.0, "ShortTermBorrowings": 0.0}, 34.0),
        # Only a loan and a convertible, both long-term.
        ({"LongTermLineOfCredit": 6.0, "ConvertibleLongTermNotesPayable": 30.0}, 36.0),
        # One whole figure, or a long-term total that already holds its current part.
        ({"DebtAndCapitalLeaseObligations": 50.0, "SeniorNotes": 40.0}, 50.0),
        (
            {
                "LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities": 177.0,
                "LongTermDebtAndCapitalLeaseObligationsCurrent": 9.0,
                "ShortTermBorrowings": 1.0,
            },
            178.0,
        ),
        # A real estate company's notes, loans and credit line, each on its own line.
        (
            {"SeniorNotes": 160.0, "UnsecuredDebt": 4.0, "SecuredDebt": 8.0, "LineOfCredit": 7.0},
            179.0,
        ),
        # The senior notes are inside the notes payable; so are unsecured and secured notes.
        ({"NotesPayable": 60.0, "SeniorNotes": 58.0}, 60.0),
        ({"NotesPayable": 57.0, "UnsecuredDebt": 53.0, "SecuredDebt": 4.0}, 57.0),
        # "Long-term debt" as the balance sheet's long-term line, with a current line beside it.
        ({"LongTermDebt": 48.0, "DebtCurrent": 16.0}, 64.0),
        # The same senior notes, tagged as long-term debt and by name.
        ({"LongTermDebt": 101.0, "SeniorLongTermNotes": 90.0, "SeniorNotesCurrent": 10.0}, 101.0),
        # A convertible and the total of the other loans.
        (
            {
                "ConvertibleLongTermNotesPayable": 47.0,
                "DebtLongtermAndShorttermCombinedAmount": 40.0,
            },
            87.0,
        ),
    ],
)
def test_total_debt_from_the_names_companies_file_it_under(tags, total):
    assert debt(tags) == pytest.approx(total)


@pytest.mark.parametrize(
    ("tags", "total"),
    [
        # Commercial paper is part of short-term borrowings.
        ({"CommercialPaper": 43.0, "ShortTermBorrowings": 46.0}, 246.0),
        # The current part of long-term debt filed again as short-term borrowings.
        ({"LongTermDebtCurrent": 30.0, "ShortTermBorrowings": 30.0}, 230.0),
        # Short-term borrowings that hold both the current part and the commercial paper.
        (
            {"LongTermDebtCurrent": 13.0, "CommercialPaper": 3.0, "ShortTermBorrowings": 16.0},
            216.0,
        ),
        # A "current debt" figure smaller than the current part of long-term debt.
        ({"DebtCurrent": 19.0, "LongTermDebtAndCapitalLeaseObligationsCurrent": 47.0}, 247.0),
        # Two separate lines are both counted.
        ({"LongTermDebtCurrent": 13.0, "ShortTermBorrowings": 5.0}, 218.0),
    ],
)
def test_no_part_of_the_debt_is_counted_twice(tags, total):
    assert debt({"LongTermDebtNoncurrent": 200.0, **tags}) == pytest.approx(total)


def test_debt_repaid_since_an_older_filing_is_not_added():
    now = {"LongTermDebtNoncurrent": 400.0}
    assert debt(now, {"LongTermDebtCurrent": 7.0, "CommercialPaper": 8.0}) == 400.0


def test_older_long_term_debt_is_used_when_the_newest_filing_gives_none():
    before = {"LongTermDebtNoncurrent": 80.0, "ShortTermBorrowings": 5.0}
    assert debt({}, before) == 85.0
    # The whole older reading, not the older long-term debt plus today's short-term debt: what
    # has come due since would be in both.
    assert debt({"ShortTermBorrowings": 9.0}, before) == 85.0
    # No long-term debt then either: today's current part is all there is.
    assert debt({"LongTermDebtCurrent": 7.0}, {"LongTermDebtNoncurrent": 0.0}) == 7.0
    # All of it repaid.
    assert debt({"ConvertibleDebtCurrent": 0.0}, {"ConvertibleDebtNoncurrent": 35.0}) == 0.0
    # An older reading smaller than today's current part says nothing about today.
    assert debt({"ShortTermBorrowings": 70.0}, {"LongTermDebtNoncurrent": 6.0}) == 70.0


def test_no_debt_tag_at_all_is_not_known_rather_than_zero():
    assert debt({}) is None


def test_debt_a_year_ago_is_read_from_that_dates_own_tags():
    rows = {
        "Assets": [("2025-03-29", 900.0), ("2025-09-27", 950.0), ("2026-03-28", 1000.0)],
        "LongTermDebtNoncurrent": [
            ("2025-03-29", 70.0),
            ("2025-09-27", 75.0),
            ("2026-03-28", 80.0),
        ],
        "LongTermDebtCurrent": [("2025-09-27", 5.0), ("2026-03-28", 10.0)],
        "CommercialPaper": [("2025-03-29", 4.0)],
    }
    f = Financials(
        facts(
            {
                t: ("USD", [fact(None, end, v, "2026-05-01") for end, v in r])
                for t, r in rows.items()
            }
        ),
        as_of=date(2026, 6, 1),
    )
    now, before = f.latest("total_debt"), f.year_ago("total_debt")
    assert (now.value, now.end) == (90.0, date(2026, 3, 28))
    assert (before.value, before.end) == (74.0, date(2025, 3, 29))


def test_debt_current_is_used_whole_when_reported():
    instant = lambda v: ("USD", [fact(None, "2026-03-28", v, "2026-05-01", fp="Q2")])  # noqa: E731
    f = Financials(
        facts(
            {
                "LongTermDebtNoncurrent": instant(80.0),
                "DebtCurrent": instant(12.0),
                "LongTermDebtCurrent": instant(10.0),
            }
        ),
        as_of=date(2026, 6, 1),
    )
    assert f.latest("total_debt").value == 92.0


def test_gross_profit_falls_back_to_revenue_less_cost():
    cost = ("USD", [(dict(r, val=r["val"] / 2)) for r in REVENUE[1]])
    f = Financials(facts({"Revenues": REVENUE, "CostOfRevenue": cost}), as_of=date(2026, 6, 1))
    assert f.ttm("gross_profit").value == pytest.approx(215.0)


def test_diluted_shares_are_the_latest_quarter_and_split_adjusted():
    shares = (
        "shares",
        [
            fact("2024-12-29", "2025-03-29", 100.0, "2025-05-02", fp="Q2"),
            fact("2025-12-28", "2026-03-28", 98.0, "2026-05-01", fp="Q2"),
        ],
    )

    def split_factor(after: date, up_to: date) -> float:
        return 4.0 if after < date(2026, 5, 20) <= up_to else 1.0

    f = Financials(
        facts({"WeightedAverageNumberOfDilutedSharesOutstanding": shares}),
        as_of=date(2026, 6, 1),
        split_factor=split_factor,
    )
    now = f.shares("diluted_shares", price_date=date(2026, 6, 1))
    assert now.value == 392.0  # filed before the split, so adjusted
    assert now.end == date(2026, 3, 28)
    earlier = f.shares("diluted_shares", price_date=date(2026, 6, 1), year_ago=True)
    assert earlier.value == 400.0


def test_annual_values_for_growth():
    years = (
        "USD",
        [
            fact(
                f"{y - 1}-09-29",
                f"{y}-09-27",
                100.0 * (1.1 ** (y - 2022)),
                f"{y}-10-31",
                form="10-K",
                fp="FY",
            )
            for y in range(2022, 2026)
        ],
    )
    f = Financials(facts({"Revenues": years}), as_of=date(2026, 1, 15))
    annual = f.annual("revenue")
    assert [v.end.year for v in annual] == [2022, 2023, 2024, 2025]
    assert f.growth("revenue", years=3) == pytest.approx(0.1)


def test_missing_items_are_none():
    f = Financials(facts({}), as_of=date(2026, 6, 1))
    assert f.ttm("revenue") is None
    assert f.latest("total_assets") is None
    assert f.growth("revenue", years=3) is None


def test_a_tag_the_company_stopped_using_is_stale():
    old_interest = (
        "USD",
        [fact("2022-09-25", "2023-09-30", 3.9, "2023-11-03", form="10-K", fp="FY")],
    )
    f = Financials(
        facts({"InterestExpense": old_interest, "Revenues": REVENUE}), as_of=date(2026, 6, 1)
    )
    assert f.ttm("interest_expense") is None


def test_earnings_per_share_is_trailing_12_months():
    eps = (
        "USD/shares",
        [
            fact("2024-09-29", "2025-09-27", 4.0, "2025-10-31", form="10-K", fp="FY"),
            fact("2024-09-29", "2025-03-29", 2.2, "2025-05-02", fp="Q2"),
            fact("2025-09-28", "2026-03-28", 2.5, "2026-05-01", fp="Q2"),
            fact("2025-12-28", "2026-03-28", 1.1, "2026-05-01", fp="Q2"),
        ],
    )
    f = Financials(facts({"EarningsPerShareDiluted": eps}), as_of=date(2026, 6, 1))
    assert f.ttm("diluted_eps").value == pytest.approx(4.3)
    assert f.per_share_ttm("diluted_eps", price_date=date(2026, 6, 1)).value == pytest.approx(4.3)


# Last-12-month earnings per share around a split: each filing reports in the share units of its
# own day, so each piece of the sum is scaled by the splits after its own filing date.
PRICE_DAY = date(2026, 6, 1)


def trailing_eps(rows: list[dict], splits: dict[date, float]) -> float:
    f = Financials(
        facts({"EarningsPerShareDiluted": ("USD/shares", rows)}),
        as_of=PRICE_DAY,
        split_factor=lambda after, up_to: split_factor_after(splits, after, up_to=up_to),
    )
    return f.per_share_ttm("diluted_eps", price_date=PRICE_DAY).value


def test_eps_with_a_split_between_the_annual_filing_and_a_later_quarter():
    rows = [
        fact("2024-09-29", "2025-09-27", 4.0, "2025-10-31", form="10-K", fp="FY"),
        # Last year's first half as filed at the time: old share units, like the year.
        fact("2024-09-29", "2025-03-29", 2.2, "2025-05-02", fp="Q2"),
        # Filed after the split: new share units.
        fact("2025-09-28", "2026-03-28", 1.25, "2026-05-01", fp="Q2"),
    ]
    split = {date(2026, 2, 10): 2.0}
    # 4.00 ÷ 2 + 1.25 − 2.20 ÷ 2.
    assert trailing_eps(rows, split) == pytest.approx(2.15)
    # The new quarterly filing restates last year's first half in new units: that piece's own
    # filing date is after the split, so it is not scaled again.
    restated = [*rows, fact("2024-09-29", "2025-03-29", 1.1, "2026-05-01", fp="Q2")]
    assert trailing_eps(restated, split) == pytest.approx(2.15)


# Four quarters in a row, each from its own filing, and no annual figure.
def four_quarters(values: tuple[float, float, float, float]) -> list[dict]:
    periods = (
        ("2025-03-30", "2025-06-28", "2025-08-01"),
        ("2025-06-29", "2025-09-27", "2025-10-31"),
        ("2025-09-28", "2025-12-27", "2026-01-30"),
        ("2025-12-28", "2026-03-28", "2026-05-01"),
    )
    return [fact(a, b, v, filed) for (a, b, filed), v in zip(periods, values, strict=True)]


def test_eps_with_a_split_between_two_quarters():
    # 4-for-1 in December: the two older quarters are in old units.
    rows = four_quarters((4.0, 4.4, 1.2, 1.3))
    assert trailing_eps(rows, {date(2025, 12, 1): 4.0}) == pytest.approx(1.0 + 1.1 + 1.2 + 1.3)


def test_eps_with_two_splits():
    # 2-for-1 in September, 3-for-1 in March: the oldest quarter crossed both, the next two one.
    rows = four_quarters((6.0, 3.3, 3.6, 1.3))
    splits = {date(2025, 9, 10): 2.0, date(2026, 3, 2): 3.0}
    assert trailing_eps(rows, splits) == pytest.approx(1.0 + 1.1 + 1.2 + 1.3)


def test_eps_with_a_reverse_split():
    # 1-for-10 in December: old figures are multiplied by ten.
    rows = four_quarters((0.10, 0.11, 1.2, 1.3))
    assert trailing_eps(rows, {date(2025, 12, 1): 0.1}) == pytest.approx(1.0 + 1.1 + 1.2 + 1.3)


def test_ebit_falls_back_to_pretax_income_plus_interest():
    scale = lambda k: ("USD", [dict(r, val=r["val"] * k) for r in REVENUE[1]])  # noqa: E731
    f = Financials(
        facts(
            {
                "Revenues": REVENUE,
                "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest": scale(
                    0.2
                ),
                "InterestExpense": scale(0.01),
            }
        ),
        as_of=date(2026, 6, 1),
    )
    ebit = f.ttm("operating_income")
    assert ebit.value == pytest.approx(430 * 0.21)
    assert "+" in ebit.tag


def _mcd_like(shares: float, *, eps: float | None = 3.14):
    q = ("2026-04-01", "2026-06-30")
    tags = {
        "WeightedAverageNumberOfDilutedSharesOutstanding": (
            "shares",
            [fact(*q, shares, "2026-08-07", fp="Q2")],
        ),
        "NetIncomeLoss": ("USD", [fact(*q, 2_250_000_000.0, "2026-08-07", fp="Q2")]),
    }
    if eps is not None:
        tags["EarningsPerShareDiluted"] = ("USD/shares", [fact(*q, eps, "2026-08-07", fp="Q2")])
    return Financials(facts(tags), as_of=date(2026, 11, 5))


def test_a_share_count_filed_in_millions_is_put_right():
    # McDonald's files 711.1 for 711.1 million diluted shares.
    f = _mcd_like(711.1)
    shares = f.shares("diluted_shares", price_date=date(2026, 11, 5))
    assert shares.value == pytest.approx(711_100_000.0)
    assert len(f.corrections) == 1 and "in millions" in f.corrections[0]
    f.shares("diluted_shares", price_date=date(2026, 11, 5))
    assert len(f.corrections) == 1  # noted once


def test_a_share_count_filed_in_thousands_is_put_right():
    f = _mcd_like(716_600.0)
    assert f.latest("diluted_shares").value == pytest.approx(716_600_000.0)
    assert "in thousands" in f.corrections[0]


def test_a_right_share_count_or_one_with_nothing_to_check_against_is_kept():
    assert _mcd_like(716_600_000.0).latest("diluted_shares").value == 716_600_000.0
    unchecked = _mcd_like(711.1, eps=None)
    assert unchecked.latest("diluted_shares").value == 711.1 and not unchecked.corrections
    # A count no scale explains (a hundred times off) is left as filed.
    assert _mcd_like(7_166_000.0).latest("diluted_shares").value == 7_166_000.0


def _exxon_like(*, basic_eps: float | None = 1.88, diluted_eps: float | None = 1.88, **extra):
    # Exxon files only its basic average count: nothing it has would add shares.
    q, q_ago = ("2026-07-01", "2026-09-30"), ("2025-07-01", "2025-09-30")
    tags = {
        "WeightedAverageNumberOfSharesOutstandingBasic": (
            "shares",
            [
                fact(*q_ago, 4_310_000_000.0, "2025-11-03", fp="Q3"),
                fact(*q, 4_200_000_000.0, "2026-11-03", fp="Q3"),
            ],
        ),
        "NetIncomeLoss": ("USD", [fact(*q, 7_896_000_000.0, "2026-11-03", fp="Q3")]),
        **extra,
    }
    for tag, eps in (
        ("EarningsPerShareBasic", basic_eps),
        ("EarningsPerShareDiluted", diluted_eps),
    ):
        if eps is not None:
            tags[tag] = (
                "USD/shares",
                [fact(*q_ago, 1.76, "2025-11-03", fp="Q3"), fact(*q, eps, "2026-11-03", fp="Q3")],
            )
    return Financials(facts(tags), as_of=date(2026, 11, 5))


def test_the_basic_count_is_used_when_basic_and_diluted_earnings_per_share_match():
    f = _exxon_like()
    now = f.latest("diluted_shares")
    assert (
        now.value == 4_200_000_000.0 and now.tag == "WeightedAverageNumberOfSharesOutstandingBasic"
    )
    assert f.year_ago("diluted_shares").value == 4_310_000_000.0
    assert len(f.corrections) == 1 and "basic average share count" in f.corrections[0]


def test_the_basic_count_is_not_used_when_earnings_per_share_differ_or_are_missing():
    assert _exxon_like(diluted_eps=1.85).latest("diluted_shares") is None
    assert _exxon_like(diluted_eps=None).latest("diluted_shares") is None
    assert _exxon_like(basic_eps=None).latest("diluted_shares") is None


def test_a_filed_diluted_count_comes_before_the_basic_count():
    q = ("2026-07-01", "2026-09-30")
    combined = (
        "shares",
        [fact(*q, 4_250_000_000.0, "2026-11-03", fp="Q3")],
    )
    f = _exxon_like(WeightedAverageNumberOfShareOutstandingBasicAndDiluted=combined)
    assert f.latest("diluted_shares").value == 4_250_000_000.0 and not f.corrections


def test_the_newest_period_counts_only_facts_filed_by_the_run_date():
    from tearsheet.normalize import newest_period

    data = facts({"Revenues": REVENUE})
    assert newest_period(data, as_of=date(2026, 6, 1)) == date(2026, 3, 28)
    assert newest_period(data, as_of=date(2026, 2, 1)) == date(2025, 12, 27)
    assert newest_period(facts({}), as_of=date(2026, 6, 1)) is None


def test_a_proxy_statements_rounded_figure_does_not_replace_the_10k():
    # JPMorgan's 2025 proxy tags net income as $57,000 million, filed after the 10-K's $57,048.
    year = ("2025-01-01", "2025-12-31")
    rows = [
        fact(*year, 57_048.0, "2026-02-13", form="10-K", fp="FY"),
        fact(*year, 57_000.0, "2026-04-07", form="DEF 14A", fp="FY"),
        fact(*year, 56_900.0, "2026-04-20", form="PRE 14C", fp="FY"),
    ]
    f = Financials(facts({"NetIncomeLoss": ("USD", rows)}), as_of=date(2026, 11, 5))
    assert f.ttm("net_income").value == 57_048.0


def test_the_newest_period_leaves_out_proxy_statements():
    from tearsheet.normalize import newest_period

    rows = [*REVENUE[1], fact("2025-12-28", "2026-06-27", 90.0, "2026-07-01", form="DEF 14A")]
    assert newest_period(facts({"Revenues": ("USD", rows)}), as_of=date(2026, 8, 1)) == date(
        2026, 3, 28
    )


# --- a REIT's revenue: lease income -------------------------------------------------------
# Camden (CPT, 2026): its "Property revenues" are tagged only OperatingLeaseLeaseIncome, and
# its small fee income as revenue from contracts with customers, so contract revenue alone read
# $14.9M for $1.55B and its operating margin 8627.9%.
CAMDEN_LIKE = {
    "OperatingLeaseLeaseIncome": REVENUE,
    "RevenueFromContractWithCustomerExcludingAssessedTax": _scaled(REVENUE, 0.01),
}


def test_a_reits_rent_is_its_revenue_when_it_tags_no_total():
    f = Financials(facts(CAMDEN_LIKE), as_of=date(2026, 6, 1), reit=True)
    assert f.ttm("revenue").tag == "OperatingLeaseLeaseIncome"
    assert f.ttm("revenue").value == pytest.approx(430.0)
    assert [v.tag for v in f.annual("revenue")] == ["OperatingLeaseLeaseIncome"]
    assert f.annual("revenue")[-1].value == 400.0


def test_a_reit_with_only_lease_income_has_revenue():
    # Equity Residential (now Vivmark) tags its rent only as lease income: no revenue at all
    # before.
    f = Financials(facts({"OperatingLeaseLeaseIncome": REVENUE}), as_of=date(2026, 6, 1), reit=True)
    assert f.ttm("revenue").value == pytest.approx(430.0)


def test_a_reits_contract_revenue_is_kept_when_it_is_the_larger():
    # Alexandria tags its whole revenue, rent included, as contract revenue: the larger, not
    # the sum, so the rent isn't counted twice.
    f = Financials(
        facts(
            {
                "RevenueFromContractWithCustomerIncludingAssessedTax": REVENUE,
                "LeaseIncome": _scaled(REVENUE, 0.95),
                "OperatingLeaseLeaseIncome": _scaled(REVENUE, 0.94),
            }
        ),
        as_of=date(2026, 6, 1),
        reit=True,
    )
    assert f.ttm("revenue").tag == "RevenueFromContractWithCustomerIncludingAssessedTax"
    assert f.ttm("revenue").value == pytest.approx(430.0)
    assert f.annual("revenue")[-1].tag == "RevenueFromContractWithCustomerIncludingAssessedTax"


def test_a_reits_total_revenue_still_comes_first():
    f = Financials(
        facts({"Revenues": REVENUE, "OperatingLeaseLeaseIncome": _scaled(REVENUE, 0.97)}),
        as_of=date(2026, 6, 1),
        reit=True,
    )
    assert f.ttm("revenue").tag == "Revenues"
    assert f.annual("revenue")[-1].tag == "Revenues"


def test_a_reits_lease_income_for_an_older_period_does_not_win():
    old = ("USD", [fact("2024-09-29", "2025-09-27", 900.0, "2025-10-31", form="10-K", fp="FY")])
    f = Financials(
        facts(
            {
                "OperatingLeaseLeaseIncome": old,
                "RevenueFromContractWithCustomerExcludingAssessedTax": REVENUE,
            }
        ),
        as_of=date(2026, 6, 1),
        reit=True,
    )
    assert f.ttm("revenue").tag == "RevenueFromContractWithCustomerExcludingAssessedTax"
    assert f.ttm("revenue").end == date(2026, 3, 28)


def test_lease_income_is_not_revenue_for_other_companies():
    # A bank or a utility (Fifth Third, DTE) with no revenue tag but a small lease income, and a
    # company whose contract revenue already includes its rent (Intuitive Surgical).
    bank = Financials(
        facts({"OperatingLeaseLeaseIncome": _scaled(REVENUE, 0.02)}), as_of=date(2026, 6, 1)
    )
    assert bank.ttm("revenue") is None
    assert bank.annual("revenue") == []
    camden_not_reit = Financials(facts(CAMDEN_LIKE), as_of=date(2026, 6, 1))
    assert camden_not_reit.ttm("revenue").tag == (
        "RevenueFromContractWithCustomerExcludingAssessedTax"
    )


def interest(**tags):
    """Trailing interest from made-up full-year figures."""
    rows = {
        t: ("USD", [fact("2025-01-01", "2025-12-31", v, "2026-02-10", form="10-K", fp="FY")])
        for t, v in tags.items()
    }
    f = Financials(facts(rows), as_of=date(2026, 3, 1))
    v = f.ttm("interest_expense")
    return (v and v.value), f.corrections


def test_interest_expense_as_filed_comes_first():
    assert interest(InterestExpense=50.0, InterestPaidNet=60.0) == (50.0, [])


def test_interest_filed_only_as_paid_or_net_is_still_interest():
    # Interest expense is at least what is left after interest income, so the larger is nearer.
    assert interest(InterestPaidNet=60.0, InterestIncomeExpenseNet=-55.0)[0] == 60.0
    assert interest(InterestPaidNet=60.0, InterestIncomeExpenseNet=-90.0)[0] == 90.0
    value, notes = interest(InterestIncomeExpenseNonoperatingNet=-40.0)
    assert value == 40.0
    assert len(notes) == 1 and "no interest expense" in notes[0]
    # An expense of zero beside interest paid is not the whole of it.
    assert interest(InterestExpense=0.0, InterestPaidNet=60.0)[0] == 60.0


def test_net_interest_income_is_not_an_expense():
    assert interest(InterestIncomeExpenseNet=30.0)[0] is None
    assert interest()[0] is None


def test_interest_expense_filed_as_a_negative_number_is_read_as_a_cost():
    assert interest(InterestExpense=-70.0)[0] == 70.0


# A split the price data missed, or a spin-off it recorded as one: each filing restates last year's
# share count, and that says which share units it is in.
def restated(b_shares: float, b_eps: float) -> dict:
    """A year in old shares, then nine months whose filing restates the nine months before."""
    a, b, y = date(2025, 10, 23), date(2026, 10, 22), date(2026, 2, 17)
    last_year = ("2024-01-01", "2024-12-31")
    year, nine, before = (
        ("2025-01-01", "2025-12-31"),
        ("2026-01-01", "2026-09-30"),
        ("2025-01-01", "2025-09-30"),
    )
    return {
        "WeightedAverageNumberOfDilutedSharesOutstanding": (
            "shares",
            [
                fact(*last_year, 600.0, "2025-02-14", form="10-K", fp="FY"),
                fact(*last_year, 600.0, str(y), form="10-K", fp="FY"),
                fact(*before, 600.0, str(a)),
                fact(*year, 600.0, str(y), form="10-K", fp="FY"),
                fact(*before, b_shares, str(b)),
                fact(*nine, b_shares, str(b)),
            ],
        ),
        "EarningsPerShareDiluted": (
            "USD/shares",
            [
                fact(*before, 3.0, str(a)),
                fact(*year, 4.0, str(y), form="10-K", fp="FY"),
                fact(*before, b_eps, str(b)),
                fact(*nine, b_eps + 1.0, str(b)),
            ],
        ),
    }


def eps_after(rows: dict, splits: dict[date, float]) -> float:
    f = Financials(
        facts(rows),
        as_of=date(2026, 12, 1),
        split_factor=lambda after, up_to: split_factor_after(splits, after, up_to=up_to),
    )
    v = f.per_share_ttm("diluted_eps", price_date=date(2026, 12, 1))
    assert v is not None
    return v.value


def test_a_reverse_split_missing_from_the_price_data_is_read_from_the_filings():
    # 4.0 a share became 8.0: 8 + 7 - 6, not 4 + 7 - 6.
    assert eps_after(restated(300.0, 6.0), {}) == pytest.approx(9.0)
    # Recorded, it is not counted twice.
    assert eps_after(restated(300.0, 6.0), {date(2026, 6, 30): 0.5}) == pytest.approx(9.0)


def test_a_spin_off_recorded_as_a_split_does_not_change_the_shares():
    assert eps_after(restated(600.0, 3.0), {date(2026, 6, 30): 2.39}) == pytest.approx(5.0)


def test_a_missed_split_beside_a_recorded_spin_off():
    splits = {date(2025, 10, 30): 1.061}
    assert eps_after(restated(300.0, 6.0), splits) == pytest.approx(9.0)


def test_a_share_count_restated_for_another_reason_is_not_a_split():
    for shares in (606.0, 540.0, 800.0, 600_000.0):
        assert eps_after(restated(shares, 3.0), {}) == pytest.approx(5.0)


def test_a_split_is_dated_by_every_filing_not_the_first_to_restate():
    # A 2-for-1 split in December 2024. The next report gives no comparison, so the first count
    # filed again comes a report later; the counts that didn't change show it was before that.
    tag = "WeightedAverageNumberOfDilutedSharesOutstanding"
    counts = [
        fact("2023-01-01", "2023-12-31", 100.0, "2024-02-15", form="10-K", fp="FY"),
        fact("2024-07-01", "2024-09-30", 100.0, "2024-10-25"),
        fact("2024-10-01", "2024-12-31", 200.0, "2025-02-14"),
        fact("2023-01-01", "2023-12-31", 200.0, "2025-04-25", form="10-K", fp="FY"),
        fact("2025-01-01", "2025-03-31", 200.0, "2025-04-26"),
        fact("2024-10-01", "2024-12-31", 200.0, "2026-02-13"),
        fact("2025-01-01", "2025-03-31", 200.0, "2026-04-24"),
    ]
    f = Financials(facts({tag: ("shares", counts)}), as_of=date(2026, 5, 1))
    assert f._split_factor(date(2024, 10, 25), date(2026, 5, 1)) == pytest.approx(2.0)
    for filed in (date(2025, 2, 14), date(2025, 4, 25), date(2026, 2, 13)):
        assert f._split_factor(filed, date(2026, 5, 1)) == 1.0


# Finance leases are debt, counted once: many companies keep them inside a debt line already.
LEASES = {
    "FinanceLeaseLiability": 10.0,
    "FinanceLeaseLiabilityNoncurrent": 7.0,
    "FinanceLeaseLiabilityCurrent": 3.0,
}


@pytest.mark.parametrize(
    ("tags", "total"),
    [
        # Beside the debt lines.
        ({"LongTermDebtNoncurrent": 80.0, "LongTermDebtCurrent": 5.0}, 95.0),
        ({"SeniorNotes": 60.0, "SecuredDebt": 20.0}, 90.0),
        # Inside a line named for them.
        ({"LongTermDebtAndCapitalLeaseObligations": 80.0, "DebtCurrent": 5.0}, 85.0),
        ({"DebtAndCapitalLeaseObligations": 80.0}, 80.0),
        # Only the part due within a year is inside.
        (
            {
                "LongTermDebtNoncurrent": 80.0,
                "LongTermDebtAndCapitalLeaseObligationsCurrent": 5.0,
            },
            92.0,
        ),
        # The long-term line is filed under both names with one value, so they are inside it...
        (
            {
                "LongTermDebtNoncurrent": 80.0,
                "LongTermDebtAndCapitalLeaseObligations": 80.0,
                "LongTermDebtCurrent": 5.0,
            },
            85.0,
        ),
        # ...and with two values, the smaller is without them.
        (
            {
                "LongTermDebtNoncurrent": 80.0,
                "LongTermDebtAndCapitalLeaseObligations": 87.0,
                "LongTermDebtCurrent": 5.0,
            },
            95.0,
        ),
        # Nothing owed but the leases.
        ({}, 10.0),
        ({"LongTermDebtNoncurrent": 0.0}, 10.0),
    ],
)
def test_finance_leases_are_debt_counted_once(tags, total):
    assert debt(tags | LEASES) == total


def test_finance_leases_filed_only_once_a_year():
    now = {"LongTermDebtNoncurrent": 80.0}
    assert debt(now, LEASES) == 90.0
    # The two parts, where no total is filed.
    parts = {k: v for k, v in LEASES.items() if k != "FinanceLeaseLiability"}
    assert debt(now, parts) == 90.0
    # The last report that filed the long-term line under both names shows they are inside it.
    both = {"LongTermDebtNoncurrent": 70.0, "LongTermDebtAndCapitalLeaseObligations": 70.0}
    assert debt(now, both | LEASES) == 80.0


def test_finance_leases_long_out_of_date_are_left_out():
    rows = {
        "Assets": [fact(None, "2026-03-28", 1000.0, "2026-05-01")],
        "LongTermDebtNoncurrent": [fact(None, "2026-03-28", 80.0, "2026-05-01")],
        "FinanceLeaseLiability": [fact(None, "2023-12-31", 10.0, "2024-02-10", form="10-K")],
    }
    f = Financials(facts({t: ("USD", r) for t, r in rows.items()}), as_of=date(2026, 6, 1))
    assert f.latest("total_debt").value == 80.0


def test_last_years_debt_has_last_years_finance_leases():
    def at(day: str, filed: str, debt: float, lease: float | None) -> list:
        rows = [("Assets", 1000.0), ("LongTermDebtNoncurrent", debt)]
        rows += [("FinanceLeaseLiability", lease)] if lease else []
        return [(t, fact(None, day, v, filed)) for t, v in rows]

    rows: dict = {}
    for t, f in (
        *at("2024-12-31", "2025-02-10", 50.0, 4.0),
        *at("2025-09-30", "2025-10-25", 60.0, None),
        *at("2025-12-31", "2026-02-10", 70.0, 10.0),
        *at("2026-09-30", "2026-10-25", 80.0, None),
    ):
        rows.setdefault(t, []).append(f)
    f = Financials(facts({t: ("USD", r) for t, r in rows.items()}), as_of=date(2026, 11, 1))
    assert f.latest("total_debt").value == 90.0
    assert f.year_ago("total_debt").value == 64.0


def test_leases_alone_do_not_stand_in_for_last_years_debt():
    rows = {
        "Assets": [
            fact(None, "2025-03-29", 900.0, "2025-05-01"),
            fact(None, "2026-03-28", 1000.0, "2026-05-01"),
        ],
        "LongTermDebtNoncurrent": [fact(None, "2026-03-28", 80.0, "2026-05-01")],
        "FinanceLeaseLiability": [
            fact(None, "2025-03-29", 9.0, "2025-05-01"),
            fact(None, "2026-03-28", 10.0, "2026-05-01"),
        ],
    }
    f = Financials(facts({t: ("USD", r) for t, r in rows.items()}), as_of=date(2026, 6, 1))
    assert f.latest("total_debt").value == 90.0
    assert f.year_ago("total_debt") is None
