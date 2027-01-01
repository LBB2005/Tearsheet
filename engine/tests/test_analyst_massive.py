"""Massive's analyst add-on as a source of analyst ratings (data/analyst_massive.py): two requests
as of the report's day, made only when the side view is opened, and nothing kept on disk. The
answers in fixtures/massive_analysts are made up in the shape Massive documents: no real answer
that holds figures has been seen, only the refusal."""

from __future__ import annotations

import asyncio
import base64
import copy
import gzip
import io
import json
import re
import zipfile
from contextlib import asynccontextmanager
from datetime import date, timedelta
from pathlib import Path

import httpx
import pytest

from tearsheet import cli, config
from tearsheet.config import Settings
from tearsheet.data.analyst_massive import MassiveAnalysts
from tearsheet.data.analyst_sources import chosen
from tearsheet.data.prices import PriceStore
from tearsheet.db import open_database
from tearsheet.http import HttpClient, RateLimiter
from tearsheet.protocol import AnalystsView
from tearsheet.wording import ANALYSTS_UNTESTED
from tests.test_docs_links import ROOT, section
from tests.test_protocol import Harness, run
from tests.test_server_dig import T0, with_fake_sources
from tests.test_server_lookups import _one_report

FIXTURES = Path(__file__).parent / "fixtures" / "massive_analysts"
DAY = date(2026, 12, 18)
TODAY = date(2026, 12, 23)
COUNTS = "/benzinga/v1/consensus-ratings/ZZZT"
CHANGES = "/benzinga/v1/ratings"
KEY = "made-up-key"
NO_KEY = "Add your Massive key in Settings to see analyst ratings."
OFF_PLAN = "Your Massive plan doesn’t include analyst ratings. Tearsheet checks again on {day}."
KEY_REFUSED = "Massive turned down your key. Check it in Settings, then try again."
NONE = "Massive has no analyst ratings for this company."
DOWN = "Massive didn’t answer."
CHANGES_DOWN = "Massive didn’t answer for the recent changes."
NO_FIGURE = "Massive gave no figure for this."
REASONS = [
    "Massive gives no median target.",
    "Massive gives no list of firms, and Tearsheet does not sort firms’ rating words into Buy, "
    "Hold and Sell itself.",
    "There is no trust check for Massive’s figures.",
]


def saved(name: str) -> dict:
    return json.loads((FIXTURES / f"{name}.json").read_text())


class Massive:
    """Stands in for api.massive.com. An answer is a body, a (status, body) pair, or "never" for
    one that doesn't come. Every request is kept."""

    def __init__(self, counts=None, changes=None):
        self.counts = saved("counts_ok") if counts is None else counts
        self.changes = saved("changes_ok") if changes is None else changes
        self.requests: list[httpx.Request] = []

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        answer = self.changes if request.url.path == CHANGES else self.counts
        if answer == "never":
            await asyncio.sleep(60)
        status, body = answer if isinstance(answer, tuple) else (200, answer)
        return httpx.Response(status, json=body)

    def paths(self) -> list[str]:
        return [r.url.path for r in self.requests]


async def no_wait(seconds: float) -> None:
    return None


def client(conn, rawstore, massive: Massive):
    """The engine's own kind of request client (server._live_http), answered by `massive`."""

    @asynccontextmanager
    async def http():
        settings = Settings(conn)
        async with HttpClient(
            rawstore,
            "analysts-1",
            settings=settings,
            massive_key=KEY,
            massive_limiter=RateLimiter.per_second(1_000_000),
            transport=httpx.MockTransport(massive),
            sleep=no_wait,
        ) as made:
            try:
                yield made
            finally:
                config.note_key_answers(
                    settings, refused=made.keys_refused, worked=made.keys_worked
                )

    return http


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def source(database, rawstore):
    """Builds a source on the test's database: source(massive, has_key=…, today=…, …)."""

    def make(massive: Massive, *, has_key: bool = True, today: date = TODAY, **more):
        return MassiveAnalysts(
            client(database.conn, rawstore, massive),
            Settings(database.conn),
            lambda: has_key,
            today=lambda: today,
            **more,
        )

    return make


def ask(made: MassiveAnalysts, ticker: str = "ZZZT", day: date = DAY, splits=None) -> dict:
    return asyncio.run(made.view(ticker, day, splits or {}))


def rows(view: dict) -> dict[str, tuple[str, str]]:
    return {r["label"]: (r["text"], r["readout"]) for r in view["summary"]}


def one_change(**fields) -> dict:
    """The changes answer holding one item, with a few fields changed."""
    answer = saved("changes_ok")
    item = {**answer["results"][3], **fields}
    return {**answer, "results": [item]}


# --- the requests ---------------------------------------------------------------------------------


def test_the_two_requests_ask_as_of_the_reports_day(source):
    massive = Massive()
    ask(source(massive))
    counts, changes = massive.requests
    assert counts.url.path == COUNTS and changes.url.path == CHANGES
    assert dict(counts.url.params) == {"date.gte": "2025-12-18", "date.lte": "2026-12-18"}
    assert dict(changes.url.params) == {
        "ticker": "ZZZT",
        "date.lte": "2026-12-18",
        "limit": "20",
        "sort": "date.desc",
    }


def test_no_second_page_is_followed_and_the_key_goes_only_to_massive(source):
    massive = Massive()
    assert "next_url" in massive.counts and "next_url" in massive.changes
    ask(source(massive))
    assert len(massive.requests) == 2
    for request in massive.requests:
        assert request.url.host == "api.massive.com" and request.method == "GET"
        assert request.headers["authorization"] == f"Bearer {KEY}"
        assert KEY not in str(request.url)


def test_a_share_class_is_asked_for_with_a_dot_and_anything_else_not_at_all(source):
    massive = Massive()
    assert ask(source(massive), "ZZZ-B")["note"] == NONE
    assert massive.paths() == ["/benzinga/v1/consensus-ratings/ZZZ.B"]
    odd = Massive()
    assert ask(source(odd), "../ZZZT")["note"] == NONE
    assert odd.requests == []


# --- the figures ----------------------------------------------------------------------------------


def test_the_summary_is_seven_rows_of_massives_own_figures(source):
    view = ask(source(Massive()))
    assert view["state"] == "ok" and view["note"] is None and view["source"] == "massive"
    assert (view["asof"], view["asof_text"]) == ("2026-12-18", "18 Dec 2026")
    assert [(r["label"], r["text"], r["readout"]) for r in view["summary"]] == [
        (
            "Analysts counted",
            "84,432,752",
            "Massive counts 84,432,752 analysts with a rating on this company in the year up to "
            "18 Dec 2026.",
        ),
        ("Buy", "62,148,782", "62,148,782 of them rate it Buy or Strong Buy."),
        ("Hold", "17,350,948", "17,350,948 of them rate it Hold."),
        ("Sell", "4,933,022", "4,933,022 of them rate it Sell or Strong Sell."),
        (
            "Average target",
            "$70,418.63 from 61,940,837 analysts",
            "The average price target is $70,418.63, from 61,940,837 analysts.",
        ),
        ("High target", "$93,527.41", "The highest price target is $93,527.41."),
        ("Low target", "$51,836.29", "The lowest price target is $51,836.29."),
    ]
    assert view["summary_notes"] == REASONS and view["changes_line"] is None


def test_a_missing_or_null_figure_reads_not_given_and_never_0(source):
    view = ask(source(Massive(counts=saved("counts_gaps"))))
    shown = rows(view)
    assert view["state"] == "ok"
    for label in ("Analysts counted", "Hold", "Sell", "High target"):
        assert shown[label] == ("not given", NO_FIGURE)
    assert shown["Buy"][0] == "62,148,782" and shown["Low target"][0] == "$51,836.29"
    assert not {"0", "$0.00"} & {text for text, _ in shown.values()}


def test_an_average_target_with_no_count_of_analysts_leaves_the_count_off(source):
    counts = saved("counts_gaps")
    del counts["results"][0]["price_target_contributors"]
    shown = rows(ask(source(Massive(counts=counts))))
    assert shown["Average target"] == ("$70,418.63", "The average price target is $70,418.63.")


@pytest.mark.parametrize("target", [0, 0.0, -4.0])
def test_a_target_of_nothing_or_less_reads_not_given(source, target):
    counts = saved("counts_ok")
    counts["results"][1]["high_price_target"] = target
    changes = one_change(previous_price_target=target)
    view = ask(source(Massive(counts=counts, changes=changes)))
    assert rows(view)["High target"] == ("not given", NO_FIGURE)
    assert view["changes"][0]["target_text"] == "$78,971.65"
    assert view["changes_line"] is None  # not lost to a split


def test_a_whole_count_written_with_a_decimal_point_is_a_count(source):
    counts = saved("counts_ok")
    counts["results"][1]["hold_ratings"] = 17350948.0
    assert rows(ask(source(Massive(counts=counts))))["Hold"][0] == "17,350,948"
    counts["results"][1]["hold_ratings"] = 2.5
    assert ask(source(Massive(counts=counts)))["note"] == DOWN


def test_a_count_of_nothing_is_a_real_0(source):
    counts = saved("counts_ok")
    counts["results"][1].update(sell_ratings=0, strong_sell_ratings=0)
    shown = rows(ask(source(Massive(counts=counts))))
    assert shown["Sell"] == ("0", "0 of them rate it Sell or Strong Sell.")


ONE = [
    (
        "ratings_contributors",
        "Analysts counted",
        "1",
        "Massive counts 1 analyst with a rating on this company in the year up to 18 Dec 2026.",
    ),
    ("hold_ratings", "Hold", "1", "1 of them rates it Hold."),
    (
        "price_target_contributors",
        "Average target",
        "$70,418.63 from 1 analyst",
        "The average price target is $70,418.63, from 1 analyst.",
    ),
]


@pytest.mark.parametrize(("field", "label", "text", "readout"), ONE)
def test_a_count_of_one_reads_in_the_singular(source, field, label, text, readout):
    counts = saved("counts_ok")
    counts["results"][1][field] = 1
    assert rows(ask(source(Massive(counts=counts))))[label] == (text, readout)


def test_a_buy_or_a_sell_count_of_one_reads_in_the_singular(source):
    counts = saved("counts_ok")
    counts["results"][1].update(
        strong_buy_ratings=1, buy_ratings=0, sell_ratings=0, strong_sell_ratings=1
    )
    shown = rows(ask(source(Massive(counts=counts))))
    assert shown["Buy"] == ("1", "1 of them rates it Buy or Strong Buy.")
    assert shown["Sell"] == ("1", "1 of them rates it Sell or Strong Sell.")


def test_the_figures_travel_only_in_the_summary(source):
    view = ask(source(Massive()))
    for field in (
        *("n_firms", "sides", "target", "firms", "firms_note", "ranked_of"),
        *("tracks_asof_text", "check", "check_note"),
    ):
        assert view[field] is None, field
    assert view["rebuilt"] is False and view["stale"] == []


def test_the_view_fits_the_protocols_model(source):
    for massive in (Massive(), Massive(counts=saved("counts_empty"))):
        view = AnalystsView.model_validate({**ask(source(massive)), "report_id": "rep-1"})
        assert view.source == "massive"


# --- the changes ----------------------------------------------------------------------------------


def test_changes_after_the_reports_day_are_dropped_and_twenty_are_kept(source):
    assert [i["date"] for i in saved("changes_ok")["results"][:3]] == [
        "2026-12-22",
        "2026-12-21",
        "2026-12-19",
    ]
    changes = ask(source(Massive()))["changes"]
    assert len(changes) == 20
    assert (changes[0]["date"], changes[0]["date_text"]) == ("2026-12-18", "18 Dec 2026")
    assert changes[-1]["date"] == "2025-11-19"


def test_a_change_reads_as_the_helpers_do(source):
    first = ask(source(Massive()))["changes"][0]
    assert first == {
        "date": "2026-12-18",
        "date_text": "18 Dec 2026",
        "firm": "Example Firm Two",
        "action": "up",
        "action_label": "Upgrade",
        "from_label": "Neutral",
        "to_label": "Overweight",
        "rating_text": "Neutral → Overweight",
        "target_prior": 77868.55,
        "target_current": 78971.65,
        "target_text": "$77,868.55 → $78,971.65",
        "readout": "Example Firm Two upgraded it from Neutral to Overweight and raised its target "
        "from $77,868.55 to $78,971.65 on 18 Dec 2026.",
    }


FIRM, ON = "Example Firm Two", "18 Dec 2026"
AND_RAISED = "and raised its target from $77,868.55 to $78,971.65 on 18 Dec 2026."
ACTIONS = [
    ("upgrades", "up", "Upgrade", f"{FIRM} upgraded it from Neutral to Overweight {AND_RAISED}"),
    (
        "downgrades",
        "down",
        "Downgrade",
        f"{FIRM} downgraded it from Neutral to Overweight {AND_RAISED}",
    ),
    (
        "initiates_coverage_on",
        "init",
        "Initiated",
        f"{FIRM} started coverage at Overweight {AND_RAISED}",
    ),
    ("maintains", "main", "Maintained", f"{FIRM} maintained Overweight {AND_RAISED}"),
    ("reiterates", "reit", "Reiterated", f"{FIRM} reiterated Overweight {AND_RAISED}"),
    *(
        (word, plain, label, f"{FIRM}, {ON}: Massive lists this as '{plain}'.")
        for word, plain, label in (
            ("reinstates", "reinstates", "Reinstates"),
            ("assumes", "assumes", "Assumes"),
            ("terminates_coverage_on", "terminates coverage on", "Terminates coverage on"),
            ("removes", "removes", "Removes"),
            ("suspends", "suspends", "Suspends"),
            ("firm_dissolved", "firm dissolved", "Firm dissolved"),
            ("a_word_not_listed", "a word not listed", "A word not listed"),
        )
    ),
]


@pytest.mark.parametrize(("word", "action", "label", "readout"), ACTIONS)
def test_each_action_word(source, word, action, label, readout):
    (change,) = ask(source(Massive(changes=one_change(rating_action=word))))["changes"]
    assert (change["action"], change["action_label"], change["readout"]) == (
        action,
        label,
        readout,
    )


def test_the_made_up_answer_holds_all_eleven_action_words(source):
    listed = {i["rating_action"] for i in saved("changes_ok")["results"]}
    assert listed == {word for word, *_ in ACTIONS} - {"a_word_not_listed"}
    assert len(listed) == 11


def test_a_change_in_another_currency_shows_no_target(source):
    (euro,) = (i for i in saved("changes_ok")["results"] if i["currency"] == "EUR")
    view = ask(source(Massive()))
    (change,) = (c for c in view["changes"] if c["date"] == euro["date"])
    assert (change["target_text"], change["target_prior"], change["target_current"]) == (
        "—",
        None,
        None,
    )
    assert "target" not in change["readout"] and "$" not in change["readout"]
    assert view["changes_line"] is None  # not lost to a split


def test_a_change_with_no_currency_given_shows_its_target(source):
    answer = one_change()
    del answer["results"][0]["currency"]
    (change,) = ask(source(Massive(changes=answer)))["changes"]
    assert change["target_text"] == "$77,868.55 → $78,971.65"


def test_what_the_view_doesnt_use_is_nowhere_in_it(source):
    made = source(Massive())
    text = json.dumps(ask(made), ensure_ascii=False)
    kept = json.dumps([v for _, v in made._kept.values()], ensure_ascii=False)
    assert "Example Firm One" in text  # the search works
    dropped = {"strong_sell", "4.170639", "Zedtest", "zedtest"}
    for item in saved("changes_ok")["results"]:
        for field, value in item.items():
            if field.startswith(("benzinga_", "notes", "analyst", "adjusted", "previous_adj")):
                dropped.add(str(value))
        dropped |= {str(item["price_percent_change"]), item["time"], item["last_updated"]}
    for value in dropped - {"None"}:
        assert value not in text and value not in kept, value


# --- splits ---------------------------------------------------------------------------------------


def split_line(day: str) -> str:
    return (
        f"Price targets are not shown. This company split its stock on {day}, and Tearsheet "
        "cannot tell which share units Massive’s targets are in."
    )


def changes_line(day: str) -> str:
    return (
        f"Targets set before the split on {day} are not shown. They may be in the old share units."
    )


def known(database, *splits: tuple[date, float]) -> dict[date, float]:
    """The company's splits as the engine reads them: from its own database."""
    with database.conn:
        for day, ratio in splits:
            database.conn.execute(
                "INSERT INTO corporate_actions (cik, share_class, date, kind, ratio_or_amount, "
                "source) VALUES (7, '', ?, 'split', ?, '')",
                (day.isoformat(), ratio),
            )
    return PriceStore(database.conn).splits(7)


@pytest.mark.parametrize("day", [DAY - timedelta(days=364), DAY, DAY + timedelta(days=4)])
def test_a_split_in_the_counted_year_or_after_the_report_hides_the_targets(source, database, day):
    view = ask(source(Massive()), splits=known(database, (day, 4.0)))
    assert list(rows(view)) == ["Analysts counted", "Buy", "Hold", "Sell"]
    assert view["summary_notes"] == [split_line(f"{day.day} {day:%b %Y}"), *REASONS]
    text = json.dumps(view["summary"])
    assert "$" not in text and "arget" not in text


def test_a_split_before_the_counted_year_hides_no_summary_target(source, database):
    splits = known(database, (DAY - timedelta(days=365), 4.0))
    view = ask(source(Massive()), splits=splits)
    assert len(view["summary"]) == 7 and view["summary_notes"] == REASONS


def test_the_line_names_the_latest_known_split(source, database):
    splits = known(database, (date(2026, 9, 1), 4.0), (date(2026, 11, 30), 2.0))
    view = ask(source(Massive()), splits=splits)
    assert view["summary_notes"][0] == split_line("30 Nov 2026")
    assert view["changes_line"] == changes_line("30 Nov 2026")


def test_a_change_before_a_split_shows_no_target_and_one_after_it_does(source, database):
    view = ask(source(Massive()), splits=known(database, (date(2026, 9, 1), 4.0)))
    shown = {c["date"]: c for c in view["changes"]}
    before = shown["2026-08-19"]
    assert before["target_text"] == "—"
    assert before["target_prior"] is None and before["target_current"] is None
    assert before["readout"] == "Example Firm Two maintained Overweight on 19 Aug 2026."
    assert shown["2025-11-19"]["target_text"] == "—"  # further back than the counted year
    assert "$" in shown["2026-12-18"]["target_text"]
    assert view["changes_line"] == changes_line("1 Sep 2026")


@pytest.mark.parametrize(
    "split",
    [date(2026, 12, 1), DAY, DAY - timedelta(days=365)],
    ids=["a few days before", "on the change's own day", "365 days before"],
)
def test_a_previous_target_from_before_a_split_is_hidden_beside_the_new_one(
    source, database, split
):
    # Four new shares for each old one: the target it replaces reads four times too high.
    answer = one_change(previous_price_target=4 * 77868.55)
    view = ask(source(Massive(changes=answer)), splits=known(database, (split, 4.0)))
    (change,) = view["changes"]
    assert (change["target_prior"], change["target_current"]) == (None, 78971.65)
    assert change["target_text"] == "$78,971.65"
    assert change["readout"] == (
        "Example Firm Two upgraded it from Neutral to Overweight and set a $78,971.65 target on "
        "18 Dec 2026."
    )
    assert view["changes_line"] == changes_line(f"{split.day} {split:%b %Y}")


def test_a_change_a_year_after_a_split_shows_both_targets(source, database):
    splits = known(database, (DAY - timedelta(days=366), 4.0))
    view = ask(source(Massive(changes=one_change())), splits=splits)
    assert view["changes"][0]["target_text"] == "$77,868.55 → $78,971.65"
    assert view["changes_line"] is None


@pytest.mark.parametrize("ratio", [0.0, -4.0])
def test_a_split_with_a_ratio_of_zero_or_less_doesnt_count(source, database, ratio):
    view = ask(source(Massive()), splits=known(database, (date(2026, 11, 30), ratio)))
    assert len(view["summary"]) == 7 and view["changes_line"] is None


def test_with_no_split_the_targets_show(source, database):
    view = ask(source(Massive()), splits=known(database))
    assert len(view["summary"]) == 7 and view["changes_line"] is None
    assert all(c["target_text"] != "—" for c in view["changes"][:5])


# --- the states -----------------------------------------------------------------------------------


def figureless(view: dict, state: str, note: str) -> None:
    assert (view["state"], view["note"]) == (state, note)
    assert view["source"] == "massive"
    assert view["summary"] is None and view["changes"] is None
    assert view["summary_notes"] == [] and view["changes_line"] is None


def test_with_no_key_nothing_is_asked(source):
    massive = Massive()
    figureless(ask(source(massive, has_key=False)), "off", NO_KEY)
    assert massive.requests == []


def test_a_refused_plan_is_off_with_the_day_and_doesnt_blame_the_key(source, settings):
    massive = Massive(counts=(403, saved("not_on_plan")))
    figureless(ask(source(massive)), "off", OFF_PLAN.format(day="30 Dec"))
    assert massive.paths() == [COUNTS]
    assert settings.get("analyst_wait_until") == "2026-12-30"
    assert config.refused_keys(settings) == []


def test_a_refused_key_is_down_with_todays_words_and_starts_no_wait(source, settings):
    refusal = {"status": "ERROR", "request_id": "example-request", "error": "Unknown API Key"}
    massive = Massive(counts=(401, refusal))
    figureless(ask(source(massive)), "down", KEY_REFUSED)
    assert massive.paths() == [COUNTS] and not settings.get("analyst_wait_until")
    assert config.refused_keys(settings) == ["massive"]


@pytest.mark.parametrize("name", ["counts_empty", "counts_no_results"])
def test_no_results_is_none_for_this_company(source, name):
    massive = Massive(counts=saved(name))
    figureless(ask(source(massive)), "missing", NONE)
    assert massive.paths() == [COUNTS]


def test_an_answer_about_another_company_only_is_none_for_this_one(source):
    counts = saved("counts_ok")
    counts["results"] = counts["results"][:1]
    assert counts["results"][0]["ticker"] == "ZZZU"
    figureless(ask(source(Massive(counts=counts))), "missing", NONE)


def test_an_item_with_no_figure_at_all_is_none_for_this_company(source):
    counts = saved("counts_ok")
    item = {"ticker": "ZZZT", "consensus_rating": "buy", "hold_ratings": None}
    counts["results"] = [item]
    figureless(ask(source(Massive(counts=counts))), "missing", NONE)


@pytest.mark.parametrize(
    "counts",
    [
        (500, {}),
        (404, {}),
        ["a list"],
        {"status": "OK", "results": "text"},
        {"status": "OK", "results": ["text"]},
        {"status": "OK", "results": [{"ticker": "ZZZT", "hold_ratings": "many"}]},
        {"status": "OK", "results": [{"ticker": "ZZZT", "high_price_target": "high"}]},
    ],
)
def test_a_failed_or_odd_answer_is_down(source, settings, counts):
    figureless(ask(source(Massive(counts=counts))), "down", DOWN)
    assert not settings.get("analyst_wait_until")


@pytest.mark.parametrize(
    "changes",
    [
        (500, {}),
        (403, {"status": "ERROR", "error": "You are not entitled to this data."}),
        {"status": "OK", "results": [{"date": "yesterday"}]},
        {"status": "OK", "results": "text"},
    ],
)
def test_counts_without_changes_show_the_summary_and_say_so(source, settings, changes):
    made = source(massive := Massive(changes=changes))
    view = ask(made)
    assert view["state"] == "ok" and len(view["summary"]) == 7
    assert view["changes"] is None and view["changes_note"] == CHANGES_DOWN
    assert view["changes_line"] is None and not settings.get("analyst_wait_until")
    ask(made)  # not a complete view, so it isn't kept
    assert massive.paths().count(COUNTS) == 2


@pytest.mark.parametrize("changes", [saved("changes_empty"), {"status": "OK"}])
def test_no_changes_is_an_empty_list(source, changes):
    view = ask(source(Massive(changes=changes)))
    assert view["changes"] == [] and view["changes_note"] is None


# --- time -----------------------------------------------------------------------------------------


def test_a_request_that_never_answers_ends_at_the_limit(source):
    figureless(ask(source(Massive(counts="never"), time_limit=0.05)), "down", DOWN)


def test_changes_that_never_come_leave_the_counts(source):
    view = ask(source(Massive(changes="never"), time_limit=0.5))
    assert view["state"] == "ok" and len(view["summary"]) == 7
    assert view["changes"] is None and view["changes_note"] == CHANGES_DOWN


def test_the_limit_is_45_seconds_around_both(source):
    from tearsheet.data import analyst_massive

    assert analyst_massive.TIME_LIMIT_S == 45


# --- what is kept in memory -----------------------------------------------------------------------


def test_a_complete_view_is_kept_four_hours_for_its_company_and_day(source):
    massive, clock = Massive(), Clock()
    made = source(massive, clock=clock)
    first = ask(made)
    clock.now = 4 * 60 * 60 - 1
    assert ask(made) == first and len(massive.requests) == 2
    ask(made, day=DAY - timedelta(days=1))
    assert len(massive.requests) == 4
    clock.now = 4 * 60 * 60 + 1
    ask(made)
    assert len(massive.requests) == 6


def test_a_split_learned_since_is_applied_to_a_kept_company(source):
    made = source(Massive())
    assert len(ask(made)["summary"]) == 7
    assert len(ask(made, splits={date(2026, 11, 30): 4.0})["summary"]) == 4


def test_a_change_to_an_answer_doesnt_reach_the_kept_one(source):
    made = source(Massive())
    first = ask(made)
    before = copy.deepcopy(first)
    first["summary"].clear()
    assert ask(made) == before


# --- the wait -------------------------------------------------------------------------------------


def test_the_wait_asks_nothing_until_its_day_and_a_good_answer_clears_it(source, settings):
    ask(source(Massive(counts=(403, saved("not_on_plan")))))
    waiting = Massive()
    figureless(ask(source(waiting, today=date(2026, 12, 29))), "off", OFF_PLAN.format(day="30 Dec"))
    assert waiting.requests == []
    over = Massive()
    assert ask(source(over, today=date(2026, 12, 30)))["state"] == "ok"
    assert len(over.requests) == 2 and settings.get("analyst_wait_until") == ""


def test_a_second_refusal_starts_the_wait_again(source, settings):
    refused = (403, saved("not_on_plan"))
    ask(source(Massive(counts=refused)))
    view = ask(source(Massive(counts=refused), today=date(2026, 12, 31)))
    assert view["note"] == OFF_PLAN.format(day="7 Jan")
    assert settings.get("analyst_wait_until") == "2027-01-07"


@pytest.mark.parametrize("value", ["off", "helper", "massive"])
def test_setting_the_source_clears_the_wait(settings, value):
    settings.set_internal("analyst_wait_until", "2026-12-30")
    settings.set("analyst_source", value)
    assert not settings.get("analyst_wait_until")


def test_another_setting_leaves_the_wait_and_a_person_cant_set_it(settings):
    settings.set_internal("analyst_wait_until", "2026-12-30")
    settings.set("watch_notifications", "off")
    assert settings.get("analyst_wait_until") == "2026-12-30"
    with pytest.raises(ValueError, match="Unknown setting"):
        settings.set("analyst_wait_until", "2026-12-31")


def test_the_app_and_the_terminal_both_clear_the_wait(tmp_path, capsys):
    h = Harness(tmp_path)
    settings = Settings(h.server.db.conn)
    settings.set_internal("analyst_wait_until", "2026-12-30")
    reply = run(h.call("set_setting", {"key": "analyst_source", "value": "massive"}))
    assert reply["result"] == {"ok": True} and not settings.get("analyst_wait_until")
    settings.set_internal("analyst_wait_until", "2026-12-30")
    h.server.close()
    data = str(h.paths.data_dir)
    assert cli.main(["--data-dir", data, "set-setting", "analyst_source", "massive"]) == 0
    db = open_database(h.paths.db)
    assert not Settings(db.conn).get("analyst_wait_until")
    db.close()


# --- the panel and Dig deeper ---------------------------------------------------------------------


def test_the_panel_is_a_link_and_dig_deeper_says_why_it_has_none(source, database, rawstore):
    massive = Massive()
    made = source(massive)
    assert asyncio.run(made.panel("ZZZT", DAY)) == {"state": "link"}
    figureless(
        asyncio.run(made.saved_view("ZZZT", DAY, rawstore, "dig-1")),
        "off",
        "Dig deeper shows analyst ratings only from the helper program.",
    )
    assert massive.requests == []


def test_the_chooser_gives_the_massive_source(source, settings):
    made, helper = source(Massive()), object()
    settings.set("analyst_source", "massive")
    assert chosen(settings, helper, made) is made
    settings.set("analyst_source", "helper")
    assert chosen(settings, helper, made) is helper


# --- through the engine ---------------------------------------------------------------------------


def for_t0(answer: dict) -> dict:
    """A made-up answer as if for T0, the company the engine's fakes report on."""
    return json.loads(json.dumps(answer).replace("ZZZT", "T0").replace("2026-12", "2026-10"))


def on_massive(tmp_path, massive: Massive) -> Harness:
    config.set_key("massive", KEY)
    h = Harness(tmp_path, log_predictions=True)
    Settings(h.server.db.conn).set("analyst_source", "massive")

    @asynccontextmanager
    async def http_factory(run_id, conn, rawstore):
        async with client(conn, rawstore, massive)() as http:
            yield http

    h.server.http_factory = http_factory
    return h


def test_the_engine_gives_the_view_with_the_splits_it_knows(tmp_path):
    massive = Massive(for_t0(saved("counts_ok")), for_t0(saved("changes_ok")))
    h = on_massive(tmp_path, massive)

    async def go():
        ready = await _one_report(h)
        asked = {"report_id": ready["report_id"]}
        plain = await h.call("get_analysts", asked, id_=2)
        conn = h.server.db.conn
        cik = conn.execute("SELECT cik FROM runs WHERE run_id = ?", (ready["run_id"],)).fetchone()[
            0
        ]
        with conn:
            conn.execute(
                "INSERT INTO corporate_actions (cik, share_class, date, kind, ratio_or_amount, "
                "source) VALUES (?, '', '2026-10-20', 'split', 2.0, '')",
                (cik,),
            )
        return plain, await h.call("get_analysts", asked, id_=3)

    plain, split = (AnalystsView.model_validate(r["result"]) for r in run(go()))
    assert (plain.state, plain.source, plain.ticker) == ("ok", "massive", "T0")
    assert len(plain.summary) == 7 and len(split.summary) == 4
    assert split.summary_notes[0] == split_line("20 Oct 2026")
    h.server.close()


def every_text(h: Harness, root: Path) -> dict[str, str]:
    """Everything the engine has on disk, as text: each file as it is, unpacked where it is
    packed, and each row of the database."""
    found = {}
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        data = path.read_bytes()
        if data[:2] == b"\x1f\x8b":
            data = gzip.decompress(data)
        found[str(path.relative_to(root))] = data.decode("utf-8", "replace")
    found["the database's rows"] = "\n".join(h.server.db.conn.iterdump())
    return found


def unpacked(blob: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        return "\n".join(z.read(n).decode("utf-8", "replace") for n in z.namelist())


def written_ways(answer: dict, view: dict) -> set[str]:
    """Each name and number in an answer, and each figure the view made from it."""
    found: set[str] = set()

    def walk(value):
        if isinstance(value, dict):
            for v in value.values():
                walk(v)
        elif isinstance(value, list):
            for v in value:
                walk(v)
        elif isinstance(value, float) or (isinstance(value, int) and value > 1000):
            found.update({str(value), f"{value:,}"})
        elif isinstance(value, str) and re.search(r"(?i)zedtest|example firm|made-up", value):
            found.add(value)

    walk(answer)
    walk(view)
    return found


def test_nothing_from_massive_is_saved_or_passed_on(tmp_path):
    from tests.test_server_take import with_ai

    counts, changes = for_t0(saved("counts_ok")), for_t0(saved("changes_ok"))
    massive = Massive(counts, changes)
    h = on_massive(tmp_path, massive)
    asked_the_ai: list[str] = []

    async def go():
        ready = await _one_report(h)
        asked = {"report_id": ready["report_id"]}
        view = (await h.call("get_analysts", asked, id_=2))["result"]
        given = {"report page": (await h.call("get_report", asked, id_=3))["result"]["html"]}
        for id_, kind in enumerate(("pdf", "pptx", "xlsx"), 4):
            made = (await h.call("export_report", {**asked, "kind": kind}, id_=id_))["result"]
            blob = made.get("data_base64")
            given[kind] = unpacked(base64.b64decode(blob)) if blob else made["html"]
        everything = await h.call("export_all", {"app_version": "1.2.3"}, id_=8)
        given["Export all data"] = unpacked(base64.b64decode(everything["result"]["data_base64"]))
        # Dig deeper with the source the engine chooses, and a take written from its page.
        with_fake_sources(h)
        plain_factory = h.server.dig_factory

        @asynccontextmanager
        async def dig_factory(snapshot_id, conn, rawstore):
            from dataclasses import replace

            async with plain_factory(snapshot_id, conn, rawstore) as made:
                yield replace(made, analystdb=h.server._analysts())

        h.server.dig_factory = dig_factory
        clients = with_ai(h)
        await h.call("write_take", {"cik": T0}, id_=9)
        await h.server.wait_for_take()
        asked_the_ai.extend(repr(r) for r in clients[0].connector.requests)
        page = await h.call("get_dig_deeper", {"cik": T0}, id_=10)
        given["Dig deeper"] = json.dumps(page["result"], ensure_ascii=False)
        return view, given

    view, given = run(go())
    assert view["state"] == "ok" and len(massive.requests) == 2
    assert json.loads(given["Dig deeper"])["snapshot"]["analysts"]["view"] is None
    assert asked_the_ai  # a take was written, and this is all it was given
    figures = written_ways([counts, changes], view)
    assert {"84432752", "84,432,752", "78971.65", "78,971.65", "Example Firm One"} <= figures
    assert len(figures) > 200
    places = {**every_text(h, tmp_path), **given, "the AI tool": "\n".join(asked_the_ai)}
    assert any(name.endswith(".gz") for name in places) and "the database's rows" in places
    for name, text in places.items():
        assert [f for f in figures if f in text] == [], name
    logged = h.server.db.conn.execute(
        "SELECT COUNT(*) FROM fetch_log WHERE run_id = 'analysts-1' OR request_key LIKE '%benzinga%'"
    ).fetchone()[0]
    assert logged == 0
    h.server.close()


# --- the honesty line -----------------------------------------------------------------------------


def says_untested(text: str) -> int:
    """How often the line is in a text, capital letters and its full stop aside."""
    return " ".join(text.split()).lower().count(ANALYSTS_UNTESTED.rstrip(".").lower())


def test_the_honesty_line_is_in_every_place_that_describes_the_source(settings):
    from tearsheet import server

    assert ANALYSTS_UNTESTED == "Not yet tested with a real paid plan."
    settings.set("analyst_source", "massive")
    row = next(r for r in server.services(settings) if r["name"] == "Massive")
    assert says_untested(row["sent"]) == 1
    assert says_untested(section("README.md", "### What you need")) == 1
    assert says_untested(section("README.md", "## What leaves your Mac")) == 1
    assert says_untested(section("CHANGELOG.md", "## [0.4.0-beta] - 2026-12-31")) == 1
    listed = json.loads((ROOT / "docs/addresses.json").read_text())["api.massive.com"]
    assert says_untested(json.dumps(listed)) == 1
    assert says_untested((ROOT / "docs/what-leaves-your-mac.md").read_text()) == 1
