from datetime import date

from tearsheet import move_note
from tearsheet.data.prices import SPY_CIK
from tearsheet.move_note import Spy, path, sentence

D = date.fromisoformat


def test_the_move_with_its_days_the_index_and_the_call():
    # Days count from the report's own date, not from the close it was priced at (a Saturday
    # report is priced at Friday's close).
    assert sentence(
        0.2313,
        end=D("2026-11-11"),
        report_date="2026-11-07T02:00:00Z",
        spy=0.0331,
        rating="Buy",
    ) == (
        "Up 23.1% in the 4 days since the 7 Nov 2026 report, 19.8 points ahead of the S&P 500."
        " The move is in line with its Buy rating."
    )
    assert sentence(
        -0.08, end=D("2026-11-07"), report_date="2026-11-06", this=True, spy=0.01, rating="Buy"
    ) == (
        "Down 8.0% in the day since this report, 9.0 points behind the S&P 500."
        " The move goes against its Buy rating."
    )
    assert sentence(
        -0.08, end=D("2026-11-20"), report_date="2026-11-06", what="prediction", rating="Sell"
    ) == (
        "Down 8.0% in the 14 days since the 6 Nov 2026 prediction."
        " The move is in line with its Sell rating."
    )
    assert sentence(0.05, end=D("2026-11-09"), report_date="2026-11-06", rating="Sell").endswith(
        "The move goes against its Sell rating."
    )


def test_no_move_no_days_level_with_the_index_and_a_hold():
    # A report made the day of the last close (priced at the close before) gives no days.
    assert (
        sentence(0.0002, end=D("2026-11-06"), report_date="2026-11-06", spy=0.0, rating="Buy")
        == "Unchanged since the 6 Nov 2026 report, level with the S&P 500. It's rated Buy."
    )
    assert (
        sentence(
            0.03,
            end=D("2026-11-09"),
            report_date="2026-11-06",
            this=True,
            spy=0.0302,
            rating="Hold",
        )
        == "Up 3.0% in the 3 days since this report, level with the S&P 500. It's rated Hold."
    )
    assert sentence(0.03, end=D("2026-11-09"), report_date="2026-11-06", this=True) == (
        "Up 3.0% in the 3 days since this report."
    )


def test_the_index_move_between_two_closes(database):
    conn = database.conn
    for day, close in {"2026-11-04": 500.0, "2026-11-05": 505.0, "2026-11-09": 520.0}.items():
        conn.execute(
            "INSERT INTO prices_daily VALUES (?, '', ?, ?, 1000, 'massive', 'h')",
            (SPY_CIK, day, close),
        )
    conn.commit()
    spy = Spy(conn)
    assert spy.move(D("2026-11-04"), D("2026-11-09")) == 0.04
    # A weekend start takes the close before it; an end after the last close takes the last.
    assert spy.move(D("2026-11-08"), D("2026-11-30")) == round(520 / 505 - 1, 4)
    assert spy.move(D("2026-11-01"), D("2026-11-09")) is None
    assert spy.move(D("2026-11-09"), D("2026-11-09")) is None
    conn.execute(
        "INSERT INTO corporate_actions VALUES (?, '', '2026-11-06', 'split', 2.0, 'massive')",
        (SPY_CIK,),
    )
    conn.execute("UPDATE prices_daily SET close_unadjusted = 260 WHERE date = '2026-11-09'")
    assert Spy(conn).move(D("2026-11-04"), D("2026-11-09")) == 0.04


def test_the_sparkline_path_starts_at_zero_and_is_thinned():
    then = (D("2026-01-02"), 100.0)
    closes = [(D("2026-01-02"), 100.0), (D("2026-01-05"), 110.0), (D("2026-01-06"), 55.0)]
    # A 2-for-1 split on Jan 6 halves the close but not the move.
    assert path(then, closes, {D("2026-01-06"): 2.0}) == [0.0, 0.1, 0.1]
    long = [(date.fromordinal(then[0].toordinal() + k), 100.0 + k) for k in range(1, 200)]
    out = path(then, long, {})
    assert len(out) == move_note.PATH_POINTS
    assert out[0] == 0.0 and out[-1] == round(299 / 100 - 1, 4)
