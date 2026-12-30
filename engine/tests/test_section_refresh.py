"""The engine's updated version of a report (a section refresh): its records and what it leaves
out of Goal 1 and the typical figures. Every run here uses the fake data and the fake AI tool."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from collections import Counter
from dataclasses import fields, replace
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import pytest

from tearsheet import batch, config, goal1, report_marks, wording
from tearsheet.ai.client import AIClient, AIUsageLimit, CallRequest, ToolState
from tearsheet.ai.schemas import (
    DraftSentence,
    SectionDraft,
    SectionKey,
    SkepticFinding,
    SkepticReport,
)
from tearsheet.data import membership
from tearsheet.db import open_database
from tearsheet.methodology import load
from tearsheet.pipeline import (
    FULL_SECTIONS,
    Run,
    RunResult,
    resume_run,
    typical_seconds,
    why_not_resumable,
)
from tearsheet.prompts import load_prompt
from tearsheet.rawstore import RawStore
from tearsheet.render import PlaceholderValue
from tearsheet.section_refresh import (
    NEWS_DAYS,
    RECORDED_PROMPTS,
    REPORT_ORDER,
    SECTION_PROMPTS,
    TRENDS_DAYS,
    CarrySource,
    SourceDoc,
    UpdatePlan,
    carry_sources,
    check,
    confirmed_errors,
    newest_version,
    numbers_moved,
    open_flags,
    out_of_date_on_record,
    visible_versions,
)
from tearsheet.sources import Doc
from tests.fakes.ai import FakeConnector, answer
from tests.test_pipeline import (
    COMPANY,
    WithFilingList,
    WithNews,
    WithTrends,
    clean_ai,
    news_ai,
    prediction_rows,
    release,
    ten_k,
    ten_q,
)
from tests.test_pipeline import NOW as RUN_AT
from tests.test_pipeline import run_full as _run_full
from tests.test_replay import LoggedNewQuarter


def run_full(database, tmp_path):
    """One finished full report on the fake company, written to its own folder."""
    return _run_full(database, tmp_path)


def mark_as_update(conn, run_id: str, *, of: str) -> None:
    """Make a finished run an update of the report `of`."""
    with conn:
        conn.execute("UPDATE runs SET updates_report_id = ? WHERE run_id = ?", (of, run_id))


def test_every_run_records_its_prompt_versions(database, tmp_path):
    run_full(database, tmp_path)
    row = database.conn.execute(
        "SELECT prompt_versions_json, updates_report_id FROM runs"
    ).fetchone()
    versions = json.loads(row[0])
    assert versions == {
        name: load_prompt(name).version for name in ("narrate", "extract", "skeptic", "news_search")
    }
    assert row[1] is None


def test_updates_never_count_toward_goal1_or_the_typical_figures(database, tmp_path):
    conn = database.conn
    run_ids = []
    for k in range(batch.TYPICAL_MIN_RUNS):
        _, result = run_full(database, tmp_path / f"r{k}")
        run_ids.append(result.run_id)
    # Full reports are counted, so the checks below say something once they are updates.
    assert len(goal1.counted_reports(conn, goal1_round=1)) == batch.TYPICAL_MIN_RUNS
    assert batch.typical_report(conn) is not None
    assert typical_seconds(conn) is not None
    for run_id in run_ids:
        mark_as_update(conn, run_id, of="rep-older")
    assert goal1.counted_reports(conn, goal1_round=1) == []
    assert batch.typical_report(conn) is None
    assert typical_seconds(conn) is None


# --- The out-of-date rules ---------------------------------------------------------------------

NOW = datetime(2026, 11, 26, 12, 0, tzinfo=UTC)
V1 = {name: f"{name}-1" for name in ("narrate", "extract", "skeptic", "news_search")}
CURRENT = {
    "10-K": SourceDoc("K1", date(2026, 2, 15)),
    "10-Q": SourceDoc("Q1", date(2026, 8, 1)),
    "earnings 8-K": SourceDoc("E1", date(2026, 8, 1)),
    "peer 2002": SourceDoc("P1", date(2026, 2, 20)),
}
ALL_FILINGS = {"K1", "Q1", "E1", "P1"}


def sources_for(*, filings=None, age_days=1, prompts=None):
    written = NOW - timedelta(days=age_days)
    return {
        key: CarrySource(
            key=key,
            report_id="rep-a",
            written_report_id="rep-a",
            written_at=written,
            section={"key": key.value, "sentences": [{"id": "s1", "text": "x"}]},
            claims=[],
            removed=[],
            filings=frozenset(ALL_FILINGS if filings is None else filings),
            prompts=prompts if prompts is not None else dict(V1),
            checked_rating="Buy",
            templates=None,
        )
        for key in REPORT_ORDER
    }


def out_of_date(statuses):
    return [k for k, v in statuses.items() if v.out_of_date]


def test_a_new_10q_dates_risks_results_and_watch_but_not_the_business():
    current = {
        "10-K": SourceDoc("K1", date(2026, 2, 15)),
        "10-Q": SourceDoc("Q2", date(2026, 10, 30)),
    }
    s = check(sources_for(filings={"K1", "Q1"}), current, now=NOW, prompts=V1)
    assert out_of_date(s) == [SectionKey.RISKS, SectionKey.RESULTS, SectionKey.WATCH]
    assert s[SectionKey.RESULTS].why == "New 10-Q on 30 Oct"
    assert s[SectionKey.RESULTS].new_docs == ("10-Q",)
    assert s[SectionKey.BUSINESS].why == "No new 10-K"
    assert s[SectionKey.RISKS].why == "New 10-Q on 30 Oct"
    assert s[SectionKey.WATCH].why == "New 10-Q on 30 Oct"


def test_current_sections_say_what_they_have_not_got():
    s = check(sources_for(), CURRENT, now=NOW, prompts=V1)
    assert out_of_date(s) == []
    assert s[SectionKey.RISKS].why == "No new 10-K or 10-Q"
    assert s[SectionKey.RESULTS].why == "No new 10-K, 10-Q or earnings release"
    assert s[SectionKey.TRENDS].why == "No new peer 10-K"
    assert s[SectionKey.BUSINESS].from_report_id == "rep-a"


def test_a_new_earnings_release_dates_only_the_results():
    current = dict(CURRENT, **{"earnings 8-K": SourceDoc("E2", date(2026, 11, 5))})
    s = check(sources_for(), current, now=NOW, prompts=V1)
    assert out_of_date(s) == [SectionKey.RESULTS]
    assert s[SectionKey.RESULTS].why == "New earnings release on 5 Nov"


def test_news_goes_out_of_date_after_7_days():
    assert NEWS_DAYS == 7
    assert not check(sources_for(age_days=7), CURRENT, now=NOW, prompts=V1)[
        SectionKey.NEWS
    ].out_of_date
    s = check(sources_for(age_days=8), CURRENT, now=NOW, prompts=V1)[SectionKey.NEWS]
    assert s.out_of_date and s.why == "8 days old"
    assert check(sources_for(age_days=3), CURRENT, now=NOW, prompts=V1)[SectionKey.NEWS].why == (
        "3 days old"
    )


def test_trends_go_out_of_date_after_90_days_or_a_new_peer_10k():
    assert TRENDS_DAYS == 90
    assert not check(sources_for(age_days=90), CURRENT, now=NOW, prompts=V1)[
        SectionKey.TRENDS
    ].out_of_date
    old = check(sources_for(age_days=91), CURRENT, now=NOW, prompts=V1)[SectionKey.TRENDS]
    assert old.out_of_date and old.why == "91 days old"
    current = dict(CURRENT, **{"peer 2002": SourceDoc("P2", date(2026, 11, 2))})
    s = check(sources_for(), current, now=NOW, prompts=V1)[SectionKey.TRENDS]
    assert s.out_of_date and s.why == "New peer 10-K on 2 Nov"
    assert s.new_docs == ("peer 2002",)


def test_a_newer_prompt_dates_every_section_it_feeds():
    s = check(sources_for(), CURRENT, now=NOW, prompts=dict(V1, narrate="narrate-2"))
    assert out_of_date(s) == list(REPORT_ORDER)
    assert {v.why for v in s.values()} == {"Written with an older prompt"}
    # The link search feeds only the news; the filing read feeds the others, not the news's.
    s = check(sources_for(), CURRENT, now=NOW, prompts=dict(V1, news_search="news_search-2"))
    assert out_of_date(s) == [SectionKey.NEWS]
    assert "skeptic" not in {p for ps in SECTION_PROMPTS.values() for p in ps}


def test_a_method_code_change_alone_dates_nothing(database):
    conn = database.conn
    seed_report(
        conn,
        created_at=DAY1,
        filings=["K1", "Q1", "E1", "P1"],
        sections=FULL,
        prompts=V1,
        method_code_version=3,
    )
    sources = carry_sources(conn, CIK)
    assert len(sources) == len(REPORT_ORDER)
    assert out_of_date(check(sources, CURRENT, now=DAY1 + timedelta(days=1), prompts=V1)) == []


def test_runs_without_prompt_versions_count_as_version_1():
    sources = sources_for(prompts={})
    assert out_of_date(check(sources, CURRENT, now=NOW, prompts=V1)) == []
    s = check(sources, CURRENT, now=NOW, prompts=dict(V1, extract="extract-2"))
    assert out_of_date(s) == list(REPORT_ORDER)


def test_a_section_missing_from_the_sources_is_out_of_date():
    sources = sources_for()
    del sources[SectionKey.RISKS]
    s = check(sources, CURRENT, now=NOW, prompts=V1)
    assert out_of_date(s) == [SectionKey.RISKS]
    assert s[SectionKey.RISKS].why == "Not written in any version yet"
    assert s[SectionKey.RISKS].written_at is None and s[SectionKey.RISKS].from_report_id is None


def test_numbers_move_past_10_percent_or_change_sign():
    def tmpl(old, kind="percent"):
        return {
            "sentences": {"s1": "Margin was {{metric:x}} last year."},
            "values": {"metric:x": [kind, old], "metric:unused": ["percent", 1]},
        }

    def now(new, kind="percent"):
        return {"metric:x": PlaceholderValue("metric:x", kind, new)}

    assert not numbers_moved(tmpl(100), now(110))
    assert numbers_moved(tmpl(100), now(110.01))
    assert numbers_moved(tmpl(100), now(89.9))
    assert numbers_moved(tmpl(5), now(-1))
    assert numbers_moved(tmpl(0), now(1))
    assert not numbers_moved(tmpl(0), now(0))
    assert not numbers_moved(None, now(1))
    # Dates and text don't count; a placeholder gone from today's values doesn't either.
    assert not numbers_moved(tmpl("a", "text"), now("b", "text"))
    assert not numbers_moved(tmpl(100), {})
    # A figure no sentence uses doesn't count, however far it moves.
    unused = {"metric:unused": PlaceholderValue("metric:unused", "percent", 50)}
    assert not numbers_moved(tmpl(100), unused)
    for kind in ("ratio", "price", "amount", "count"):
        assert numbers_moved(tmpl(100, kind), now(200, kind))


# --- Which version a section is carried from ---------------------------------------------------

CIK = 4242


def seed_report(
    conn: sqlite3.Connection,
    *,
    cik=CIK,
    created_at,
    filings,
    sections,
    hidden=False,
    prompts=None,
    rating="Buy",
    method_code_version=4,
    updates=None,
    origins=None,
    mode="full",
    name=None,
    bodies=None,
    complete=True,
):
    """One report built straight into the tables. `sections` maps a key to its sentence ids
    (an empty list is a section the run cut); `filings` is the accessions its run used;
    `origins` maps a key to (written_at, written_report_id, checked_rating) for an update.
    `bodies` adds to a section's JSON (its paragraphs or links); `complete` is the report's
    narrative_complete."""
    n = conn.execute("SELECT COUNT(*) FROM reports").fetchone()[0]
    name = name or f"{n:03d}"
    run_id, report_id = f"run-{name}", f"rep-{name}"
    with conn:
        conn.execute(
            "INSERT OR IGNORE INTO companies (cik, name) VALUES (?, ?)", (cik, "Fake Company")
        )
        conn.execute(
            "INSERT INTO runs (run_id, cik, mode, started_at, status, engine_version,"
            " method_code_version, methodology_hash, reference_version, prompt_versions_json,"
            " updates_report_id) VALUES (?, ?, ?, ?, 'done', 'x', ?, 'h', 'r', ?, ?)",
            (
                run_id,
                cik,
                mode,
                created_at.isoformat(),
                method_code_version,
                json.dumps(prompts) if prompts is not None else None,
                updates,
            ),
        )
        conn.execute(
            "INSERT INTO reports (report_id, run_id, created_at, narrative_complete)"
            " VALUES (?, ?, ?, ?)",
            (report_id, run_id, created_at.isoformat(), int(complete)),
        )
        removed = []
        for key, ids in sections.items():
            body = {
                "key": key,
                "sentences": [{"id": f"{key}-{i}", "text": f"text {i}"} for i in ids],
                **(bodies or {}).get(key, {}),
            }
            conn.execute(
                "INSERT INTO sections (report_id, key, json) VALUES (?, ?, ?)",
                (report_id, key, json.dumps(body)),
            )
            for i in ids:
                conn.execute(
                    "INSERT INTO claims (claim_id, report_id, section, sentence_id, stance,"
                    " citations_json, check_results_json, removed) VALUES (?, ?, ?, ?, 'neutral',"
                    " '[]', '[]', 0)",
                    (f"{report_id}:{key}-{i}", report_id, key, f"{key}-{i}"),
                )
            conn.execute(
                "INSERT INTO claims (claim_id, report_id, section, sentence_id, stance,"
                " citations_json, check_results_json, removed) VALUES (?, ?, ?, ?, 'neutral',"
                " '[]', '[]', 1)",
                (f"{report_id}:{key}-gone", report_id, key, f"{key}-gone"),
            )
            removed.append({"id": f"{key}-gone", "text": "cut", "reasons": ["numeric"]})
        report = {
            "sections": [],
            "removed": removed,
            "filings": [{"form": "10-K", "accession": a, "url": None} for a in filings],
        }
        conn.execute(
            "INSERT INTO sections (report_id, key, json) VALUES (?, 'report', ?)",
            (report_id, json.dumps(report)),
        )
        conn.execute(
            "INSERT INTO step_outputs (run_id, step, json) VALUES (?, 'rate', ?)",
            (run_id, json.dumps({"rating": rating})),
        )
        for key, (written_at, written_report_id, checked) in (origins or {}).items():
            conn.execute(
                "INSERT INTO section_origins (report_id, key, status, written_at,"
                " written_report_id, checked_rating, why) VALUES (?, ?, 'carried', ?, ?, ?, 'x')",
                (report_id, key, written_at.isoformat(), written_report_id, checked),
            )
        if hidden:
            conn.execute(
                "INSERT INTO hidden_reports (report_id, hidden_at) VALUES (?, ?)",
                (report_id, created_at.isoformat()),
            )
    return report_id


DAY1 = datetime(2026, 10, 1, 12, 0, tzinfo=UTC)
DAY2 = datetime(2026, 10, 10, 12, 0, tzinfo=UTC)
DAY3 = datetime(2026, 10, 20, 12, 0, tzinfo=UTC)
FULL = {k.value: ["s1", "s2"] for k in REPORT_ORDER}


def test_the_newest_complete_version_is_the_source(database):
    conn = database.conn
    seed_report(conn, created_at=DAY1, filings=["K1"], sections=FULL, name="a")
    seed_report(
        conn,
        created_at=DAY2,
        filings=["K1", "Q1"],
        sections=FULL,
        prompts=V1,
        name="b",
        rating="Hold",
    )
    src = carry_sources(conn, CIK)
    assert list(src) == list(REPORT_ORDER)
    s = src[SectionKey.BUSINESS]
    assert (s.report_id, s.written_report_id) == ("rep-b", "rep-b")
    assert s.written_at == DAY2
    assert s.filings == frozenset({"K1", "Q1"})
    assert s.prompts == V1
    assert s.checked_rating == "Hold"
    assert s.templates is None
    assert [c["sentence_id"] for c in s.claims if not c["removed"]] == [
        "business-s1",
        "business-s2",
    ]
    assert [c["removed"] for c in s.claims].count(1) == 1
    assert [e["id"] for e in s.removed] == ["business-gone"]
    assert s.section["sentences"][0]["id"] == "business-s1"
    # Runs that recorded no prompt versions count as version 1.
    assert src[SectionKey.NEWS].prompts == V1
    assert carry_sources(conn, 999) == {}


def test_runs_without_recorded_prompts_read_as_version_1(database):
    seed_report(database.conn, created_at=DAY1, filings=["K1"], sections=FULL)
    assert carry_sources(database.conn, CIK)[SectionKey.RISKS].prompts == V1


def test_a_hidden_version_is_never_a_source(database):
    conn = database.conn
    seed_report(conn, created_at=DAY1, filings=["K1"], sections=FULL, name="a")
    seed_report(conn, created_at=DAY2, filings=["K1", "Q1"], sections=FULL, hidden=True, name="b")
    assert {s.report_id for s in carry_sources(conn, CIK).values()} == {"rep-a"}


def test_an_erased_version_is_never_a_source(database):
    conn = database.conn
    seed_report(conn, created_at=DAY1, filings=["K1"], sections=FULL, name="a")
    seed_report(conn, created_at=DAY2, filings=["K1", "Q1"], sections=FULL, hidden=True, name="b")
    assert report_marks.erase(conn, ["rep-b"])["erased"] == ["rep-b"]
    src = carry_sources(conn, CIK)
    assert {s.report_id for s in src.values()} == {"rep-a"}
    assert all("Q1" not in s.filings for s in src.values())


def test_slice_reports_are_never_a_source(database):
    conn = database.conn
    seed_report(conn, created_at=DAY1, filings=["K1"], sections=FULL, name="a")
    seed_report(conn, created_at=DAY2, filings=["K1"], sections=FULL, mode="slice", name="b")
    assert {s.report_id for s in carry_sources(conn, CIK).values()} == {"rep-a"}


def test_a_section_cut_in_the_latest_version_is_carried_from_an_earlier_one(database):
    conn = database.conn
    seed_report(conn, created_at=DAY1, filings=["K1"], sections=FULL, name="a")
    cut = dict(FULL, news=[], trends=[])
    seed_report(conn, created_at=DAY2, filings=["K1"], sections=cut, name="b")
    src = carry_sources(conn, CIK)
    assert src[SectionKey.NEWS].report_id == "rep-a"
    assert src[SectionKey.TRENDS].report_id == "rep-a"
    assert src[SectionKey.BUSINESS].report_id == "rep-b"
    # A section no version wrote complete is left out.
    conn.execute("UPDATE sections SET json = '{\"sentences\": []}' WHERE key = 'watch'")
    src = carry_sources(conn, CIK)
    assert SectionKey.WATCH not in src
    assert SectionKey.BUSINESS in src


def test_the_quick_count_agrees_with_the_whole_check(database):
    """out_of_date_on_record looks at News first and stops there if it can, and the line's lists
    read every company's versions at once: neither changes the answer."""
    conn = database.conn
    seed_report(conn, created_at=DAY1, filings=["K1"], sections=FULL, prompts=V1, name="a")
    seed_report(
        conn,
        created_at=DAY2,
        filings=["K1"],
        sections=dict(FULL, trends=[]),
        prompts=V1,
        name="b",
    )
    answers = set()

    def agree(now, prompts):
        versions = visible_versions(conn).get(CIK, [])
        whole = check(carry_sources(conn, CIK, light=True), {}, now=now, prompts=prompts)
        expected = any(s.out_of_date for s in whole.values())
        assert out_of_date_on_record(conn, CIK, now=now, prompts=prompts) is expected
        assert (
            out_of_date_on_record(conn, CIK, now=now, prompts=prompts, versions=versions)
            is expected
        )
        answers.add(expected)

    soon = DAY2 + timedelta(days=1)
    agree(soon, V1)  # up to date
    agree(DAY2 + timedelta(days=NEWS_DAYS + 1), V1)  # News alone
    for name in V1:  # an older prompt, in the sections that use it
        agree(soon, dict(V1, **{name: "newer"}))
    conn.execute("UPDATE sections SET json = '{\"sentences\": []}' WHERE key = 'watch'")
    agree(soon, V1)  # a section no version wrote, with News up to date
    conn.execute("INSERT INTO hidden_reports (report_id, hidden_at) VALUES ('rep-b', 'now')")
    assert [v[0] for v in visible_versions(conn)[CIK]] == ["rep-a"]
    agree(soon, V1)
    assert answers == {True, False}


# News and trends written with nothing to write them from: a run with no press release and
# article reading off lists links only; one with no trend peer's 10-K says so.
NOTHING = {
    "news": {
        "paragraphs": [
            "No press releases from the company were found, so this section has no news."
        ],
        "links": [{"title": "Coverage", "url": "https://example.com/a", "note": "Not read"}],
    },
    "trends": {"paragraphs": ["The trends section has no peer filings in this run."]},
}
EMPTY_NEWS_AND_TRENDS = dict(FULL, news=[], trends=[])


def test_news_and_trends_written_with_nothing_to_write_from_are_dated_by_that_version(database):
    """With nothing to write them from, a version's News and trends have no sentence, but
    they are still its own: they are dated from it, and carried whole, not read as never
    written (or as an older version's text)."""
    conn = database.conn
    seed_report(conn, created_at=DAY1, filings=["K1", "P1"], sections=FULL, name="a")
    seed_report(
        conn,
        created_at=DAY2,
        filings=["K1", "Q1", "E1", "P1"],
        sections=EMPTY_NEWS_AND_TRENDS,
        bodies=NOTHING,
        prompts=V1,
        name="b",
    )
    src = carry_sources(conn, CIK)
    for key in (SectionKey.NEWS, SectionKey.TRENDS):
        assert (src[key].report_id, src[key].written_at) == ("rep-b", DAY2)
        assert src[key].section["sentences"] == [] and src[key].claims
    assert src[SectionKey.NEWS].section["links"] == NOTHING["news"]["links"]
    soon = DAY2 + timedelta(days=3)
    s = check(src, CURRENT, now=soon, prompts=V1)
    assert out_of_date(s) == []
    assert s[SectionKey.NEWS].why == "No press releases or articles to write from"
    assert s[SectionKey.TRENDS].why == "No peer filings to write from"
    assert s[SectionKey.NEWS].from_report_id == "rep-b"
    assert not out_of_date_on_record(conn, CIK, now=soon, prompts=V1)
    # The 7-day and 90-day rules run from it, and a new filing still dates the trends.
    later = DAY2 + timedelta(days=8)
    s = check(src, CURRENT, now=later, prompts=V1)
    assert out_of_date(s) == [SectionKey.NEWS]
    assert s[SectionKey.NEWS].why == "8 days old"
    assert out_of_date_on_record(conn, CIK, now=later, prompts=V1)
    peer = dict(CURRENT, **{"peer 2003": SourceDoc("P2", date(2026, 10, 12))})
    s = check(src, peer, now=soon, prompts=V1)
    assert out_of_date(s) == [SectionKey.TRENDS]
    assert s[SectionKey.TRENDS].why == "New peer 10-K on 12 Oct"
    assert check(src, CURRENT, now=DAY2 + timedelta(days=91), prompts=V1)[
        SectionKey.TRENDS
    ].why == ("91 days old")


def test_news_and_trends_no_version_wrote_text_for_are_dated_too(database):
    """The company's only version had nothing for its News and trends: they are current from
    it, not "Not written in any version yet" for good."""
    conn = database.conn
    seed_report(
        conn,
        created_at=DAY2,
        filings=["K1", "Q1", "E1", "P1"],
        sections=EMPTY_NEWS_AND_TRENDS,
        bodies=NOTHING,
        prompts=V1,
    )
    s = check(carry_sources(conn, CIK), CURRENT, now=DAY2 + timedelta(days=1), prompts=V1)
    assert out_of_date(s) == []
    assert "Not written in any version yet" not in {v.why for v in s.values()}


def test_an_empty_news_or_trends_counts_only_from_a_complete_version_that_shows_why(database):
    """A version that stopped (its narrative isn't complete) may never have tried them, and a
    section cut shows nothing: neither dates them, so the older text is the source."""
    conn = database.conn
    seed_report(conn, created_at=DAY1, filings=["K1", "P1"], sections=FULL, name="a")
    seed_report(
        conn,
        created_at=DAY2,
        filings=["K1"],
        sections=EMPTY_NEWS_AND_TRENDS,
        bodies=NOTHING,
        complete=False,
        name="b",
    )
    seed_report(conn, created_at=DAY3, filings=["K1"], sections=EMPTY_NEWS_AND_TRENDS, name="c")
    src = carry_sources(conn, CIK)
    assert src[SectionKey.NEWS].report_id == "rep-a" and src[SectionKey.NEWS].section["sentences"]
    assert src[SectionKey.TRENDS].report_id == "rep-a"
    # Only News and trends may be written with no sentence: any other section is cut.
    seed_report(
        conn,
        created_at=DAY3 + timedelta(days=1),
        filings=["K1"],
        sections=dict(FULL, business=[]),
        bodies={"business": {"paragraphs": ["This section couldn't be written in this run."]}},
        name="d",
    )
    assert carry_sources(conn, CIK)[SectionKey.BUSINESS].report_id == "rep-c"


def test_a_twice_carried_section_keeps_its_first_date_and_filings(database):
    conn = database.conn
    seed_report(conn, created_at=DAY1, filings=["K1"], sections=FULL, prompts=V1, name="a")
    # b is an update of a that rewrote only risks; the rest it carried from a.
    origins_b = {k.value: (DAY1, "rep-a", "Buy") for k in REPORT_ORDER if k is not SectionKey.RISKS}
    origins_b["risks"] = (DAY2, "rep-b", "Buy")
    seed_report(
        conn,
        created_at=DAY2,
        filings=["K1", "Q1"],
        sections=FULL,
        updates="rep-a",
        origins=origins_b,
        prompts=V1,
        name="b",
    )
    # c is an update of b that carried everything from b.
    origins_c = dict(origins_b)
    seed_report(
        conn,
        created_at=DAY3,
        filings=["K1", "Q1", "Q2"],
        sections=FULL,
        updates="rep-b",
        origins=origins_c,
        prompts=V1,
        name="c",
    )
    src = carry_sources(conn, CIK)
    business = src[SectionKey.BUSINESS]
    assert business.report_id == "rep-c"
    assert business.written_report_id == "rep-a"
    assert business.written_at == DAY1
    assert business.filings == frozenset({"K1"})  # not the middle version's, nor c's own
    risks = src[SectionKey.RISKS]
    assert (risks.written_report_id, risks.written_at) == ("rep-b", DAY2)
    assert risks.filings == frozenset({"K1", "Q1"})


def test_a_confirmed_error_stops_its_section_being_carried(database):
    conn = database.conn
    seed_report(conn, created_at=DAY1, filings=["K1"], sections=FULL, name="a")
    seed_report(conn, created_at=DAY2, filings=["K1"], sections=FULL, name="b")
    flag = goal1.add_review(
        conn, report_id="rep-b", claim_id="rep-b:business-s1", origin="reader_flag", label="open"
    )
    assert [r["review_id"] for r in open_flags(conn, "rep-b")] == [flag]
    assert confirmed_errors(conn, "rep-b") == set()
    goal1.add_review(
        conn,
        report_id="rep-b",
        claim_id="rep-b:business-s1",
        origin="reader_flag",
        label="confirmed_error",
        resolves=flag,
    )
    assert open_flags(conn, "rep-b") == []
    assert confirmed_errors(conn, "rep-b") == {"rep-b:business-s1"}
    goal1.add_review(
        conn,
        report_id="rep-b",
        claim_id="rep-b:business-s2",
        origin="spot_check",
        citation_index=0,
        label="supported",
    )
    src = carry_sources(conn, CIK)
    assert SectionKey.BUSINESS not in src  # not from the older version either
    assert src.stopped == {SectionKey.BUSINESS}
    status = check(src, CURRENT, now=DAY3, prompts=V1)[SectionKey.BUSINESS]
    assert status.out_of_date and status.why == "An error was confirmed in it"
    assert SectionKey.RISKS in src and src[SectionKey.RISKS].report_id == "rep-b"


def test_a_wrong_spot_check_stops_its_section_too(database):
    conn = database.conn
    seed_report(conn, created_at=DAY1, filings=["K1"], sections=FULL, name="a")
    goal1.add_review(
        conn,
        report_id="rep-a",
        claim_id="rep-a:business-s2",
        origin="spot_check",
        citation_index=0,
        label="wrong",
    )
    src = carry_sources(conn, CIK)
    assert confirmed_errors(conn, "rep-a") == {"rep-a:business-s2"}
    assert SectionKey.BUSINESS not in src
    assert len(src) == len(REPORT_ORDER) - 1


def test_an_error_on_the_writing_version_stops_a_carried_copy(database):
    conn = database.conn
    seed_report(conn, created_at=DAY1, filings=["K1"], sections=FULL, name="a")
    seed_report(
        conn,
        created_at=DAY2,
        filings=["K1"],
        sections=FULL,
        updates="rep-a",
        origins={k.value: (DAY1, "rep-a", "Buy") for k in REPORT_ORDER},
        name="b",
    )
    goal1.add_review(
        conn,
        report_id="rep-a",
        claim_id="rep-a:business-s1",
        origin="spot_check",
        citation_index=0,
        label="wrong",
    )
    src = carry_sources(conn, CIK)
    assert SectionKey.BUSINESS not in src
    assert len(src) == len(REPORT_ORDER) - 1


# --- Today's sources, from SEC's filing lists alone ----------------------------------------------

COMPANY_CIK = CIK
TODAY = date(2026, 11, 26)


def filing_list(*rows):
    """A submissions block: (accession, form, filed, items) per filing."""
    return {
        "filings": {
            "recent": {
                "accessionNumber": [r[0] for r in rows],
                "form": [r[1] for r in rows],
                "filingDate": [r[2] for r in rows],
                "items": [r[3] if len(r) > 3 else "" for r in rows],
                "primaryDocument": ["doc.htm" for _ in rows],
            }
        }
    }


def stored_data(tmp_path, lists: dict[int, dict]):
    """StoredData over recorded submissions only: no filing body is stored at all."""
    from tearsheet import config
    from tearsheet.data.sec import SUBMISSIONS_URL
    from tearsheet.db import open_database
    from tearsheet.rawstore import RawStore
    from tearsheet.sources import StoredData

    paths = config.Paths(tmp_path / "stored").ensure()
    stored = open_database(paths.db)
    raw = RawStore(paths.raw, stored.conn)
    for cik, subs in lists.items():
        raw.put(json.dumps(subs).encode(), SUBMISSIONS_URL.format(cik=cik), "sec", "x", "run-1")
    stored.close()
    return StoredData([tmp_path / "stored"], risk_free=0.04, risk_free_date=TODAY)


COMPANY_FILINGS = filing_list(
    ("K-old", "10-K", "2025-02-10"),
    ("K-new", "10-K", "2026-02-15"),
    ("Q-new", "10-Q", "2026-10-30"),
    ("E-old", "8-K", "2026-07-30", "2.02,9.01"),
    ("E-new", "8-K", "2026-10-29", "2.02,9.01"),
    ("X-other", "8-K", "2026-11-10", "5.02"),
    ("K-later", "10-K", "2027-02-15"),  # after today: never used
)


def current(data, **kwargs):
    kwargs.setdefault("trend_peers", [])
    return asyncio.run(data.current_sources(COMPANY_CIK, today=TODAY, **kwargs))


def test_current_sources_name_the_latest_filing_for_each_role(tmp_path):
    data = stored_data(
        tmp_path,
        {
            COMPANY_CIK: COMPANY_FILINGS,
            1001: filing_list(("P1-old", "10-K", "2025-02-20"), ("P1-new", "10-K", "2026-02-20")),
            1002: filing_list(("P2", "10-K", "2026-03-01")),
        },
    )
    found = current(data, trend_peers=[1001, 1002, 1003])  # 1003 has no filing list at all
    assert found == {
        "10-K": SourceDoc("K-new", date(2026, 2, 15)),
        "10-Q": SourceDoc("Q-new", date(2026, 10, 30)),
        "earnings 8-K": SourceDoc("E-new", date(2026, 10, 29)),
        "peer 1001": SourceDoc("P1-new", date(2026, 2, 20)),
        "peer 1002": SourceDoc("P2", date(2026, 3, 1)),
    }


def test_current_sources_agree_with_the_documents_a_fetch_would_choose(tmp_path):
    from tearsheet.data import sec as sec_data
    from tearsheet.sources import _release_filings

    data = stored_data(tmp_path, {COMPANY_CIK: COMPANY_FILINGS})
    filings = [
        f
        for f in sec_data.filings_from(COMPANY_FILINGS["filings"]["recent"], COMPANY_CIK)
        if f.filed <= TODAY
    ]
    chosen = {
        "10-K": sec_data.latest(filings, "10-K"),
        "10-Q": sec_data.latest(filings, "10-Q"),
        **{r: f for r, f in _release_filings(filings, TODAY) if r == "earnings 8-K"},
    }
    found = current(data)
    assert {r: d.accession for r, d in found.items()} == {r: f.accession for r, f in chosen.items()}


def test_a_predecessors_filings_count_too(tmp_path, database):
    """The 10-K is filed only under the old CIK. Found there, a section written from it is
    not out of date; looked up under the new CIK alone, it would read as missing."""
    data = stored_data(
        tmp_path,
        {
            COMPANY_CIK: filing_list(("Q-new", "10-Q", "2026-10-30")),
            900: filing_list(("K-old-cik", "10-K", "2026-02-15")),
        },
    )
    assert "10-K" not in current(data)
    found = current(data, predecessors={COMPANY_CIK: (900,)})
    assert found["10-K"] == SourceDoc("K-old-cik", date(2026, 2, 15))
    seed_report(
        database.conn,
        created_at=DAY1,
        filings=["K-old-cik", "Q-new"],
        sections=FULL,
        prompts={name: load_prompt(name).version for name in RECORDED_PROMPTS},
    )
    now = datetime(2026, 10, 2, 12, 0, tzinfo=UTC)
    statuses = check(carry_sources(database.conn, CIK), found, now=now, prompts=current_prompts())
    assert set(out_of_date(statuses)) <= {SectionKey.NEWS}


def current_prompts():
    return {name: load_prompt(name).version for name in RECORDED_PROMPTS}


class NoDownloads:
    """A data source that has only SEC's filing list: any other read is a failure."""

    def __init__(self, inner):
        self.inner = inner
        self.asked = []

    async def current_sources(self, cik, **kwargs):
        self.asked.append(cik)
        return await self.inner.current_sources(cik, **kwargs)

    async def filing_documents(self, cik, *, today):
        raise AssertionError("a filing was downloaded")

    async def peer_documents(self, ciks, **kwargs):
        raise AssertionError("a peer filing was downloaded")


def test_check_company_downloads_no_document(database, tmp_path):
    from tearsheet.data.membership import HoldingRow, Holdings
    from tearsheet.methodology import load
    from tearsheet.section_refresh import check_company

    rows = [HoldingRow("T0", COMPANY_CIK, "Company", "Industrials", 100.0)] + [
        HoldingRow(f"T{i}", 1000 + i, f"Company {i}", "Industrials", float(100 - i))
        for i in range(1, 8)
    ]
    holdings = Holdings(date(2026, 11, 3), "bundled", rows)
    data = NoDownloads(
        stored_data(
            tmp_path,
            {
                COMPANY_CIK: COMPANY_FILINGS,
                1001: filing_list(("P1", "10-K", "2026-02-20")),
            },
        )
    )
    seed_report(
        database.conn,
        created_at=DAY1,
        filings=["K-new", "Q-new", "E-new", "P1"],
        sections=FULL,
        prompts=current_prompts(),
    )
    now = datetime(2026, 11, 26, 12, 0, tzinfo=UTC)
    statuses = asyncio.run(
        check_company(database.conn, data, COMPANY_CIK, method=load(), holdings=holdings, now=now)
    )
    assert data.asked == [COMPANY_CIK]
    assert set(statuses) == set(REPORT_ORDER)
    assert not statuses[SectionKey.BUSINESS].out_of_date
    assert not statuses[SectionKey.RESULTS].out_of_date


# --- An update run rewrites only what it should ------------------------------------------------

# The words each section's draft (narrate) and check (skeptic) is asked for by.
_DRAFT_MARKS = (
    ("business", "Section 4"),
    ("risks", "Section 5"),
    ("results", "Section 6"),
    ("news", "Section 7"),
    ("trends", "Section 8"),
    ("watch", "What to watch"),
)


class Asked(CallRequest):
    """A request the update sent, with what it was for."""

    @classmethod
    def of(cls, request: CallRequest) -> Asked:
        return cls(**{f.name: getattr(request, f.name) for f in fields(request)})

    @property
    def task_section(self) -> str | None:
        """The report section a draft, rewrite or check is for ("risks", ...)."""
        if self.task == "skeptic":
            return next(
                (k.value for k in REPORT_ORDER if f"Section: {k.value}." in self.instructions), None
            )
        if self.task == "narrate":
            return next((k for k, mark in _DRAFT_MARKS if mark in self.instructions), None)
        return None

    def _source(self) -> list[str]:
        # A filing paragraph's ID is `accession#item#pN@parser`; an article's has no '#'.
        parts = self.sources[0].id.split("#") if self.task == "extract" and self.sources else []
        return parts if len(parts) == 3 else []

    @property
    def section(self) -> str | None:
        """The filing section a read is of ("Item 1A", ...); None for an article."""
        parts = self._source()
        return parts[1].replace("_", " ") if parts else None

    @property
    def accession(self) -> str | None:
        """The filing a read is of; None for an article."""
        parts = self._source()
        return parts[0] if parts else None


class Counting(FakeConnector):
    """The update's own connector: it keeps each request as an `Asked`."""

    async def call(self, request):
        return await super().call(Asked.of(request))

    def requests_after_base(self) -> list[Asked]:
        """Every request sent after the base report. The base runs on a connector of its own,
        so that is every request this one got."""
        return list(self.requests)


PRESS = Doc(
    "press 0001-26-000004",
    "8-K",
    "0001-26-000004",
    "https://www.sec.gov/pr.htm",
    "https://www.sec.gov/pr-index.htm",
    date(2026, 10, 20),
    release("A new plant opens.").encode(),
)
NEW_10Q = Doc(
    "10-Q",
    "10-Q",
    "0001-26-000003",
    "https://www.sec.gov/q2.htm",
    "https://www.sec.gov/q2-index.htm",
    date(2026, 11, 20),
    ten_q(),
)


class Base(WithTrends):
    """The base report's data: FakeData's 10-K and 10-Q, a company press release (for News and
    views) and three trend peers' 10-Ks (for Industry trends), so the base writes all six AI
    sections. FakeData alone writes four: it has no news and no peer filings."""

    async def filing_documents(self, cik, *, today):
        return [*await super().filing_documents(cik, today=today), PRESS]


class NewQuarter(Base):
    """The base's data, with a newer 10-Q (filed 20 Nov 2026) in place of its own."""

    async def filing_documents(self, cik, *, today):
        docs = await super().filing_documents(cik, today=today)
        return [NEW_10Q if d.role == "10-Q" else d for d in docs]


# When the refresh was confirmed: before the new 10-Q of 20 Nov.
CONFIRMED = datetime(2026, 11, 15, tzinfo=UTC)
NEW_PEER_FILED = date(2026, 11, 18)


class NewPeerYear(Base):
    """The base's data, with a newer 10-K from the first trend peer."""

    async def peer_documents(self, ciks, *, today):
        first, *rest = await super().peer_documents(ciks, today=today)
        cik = first.role.split()[1]
        return [replace(first, accession=f"000{cik}-26-000010", filed=NEW_PEER_FILED), *rest]


class Articles(WithNews, Base):
    """The base's data, with article pages the link search's links lead to."""


def _client(conn, connector) -> AIClient:
    state = ToolState(conn, "claude")
    state.record_check(version="1.0", model_ids=["fake-small"], form="full", passed=True)
    return AIClient(connector, state, retry_wait_s=0)


def run_base(database, tmp_path, *, age_days=21, fake=clean_ai) -> RunResult:
    """A full report on Base data, written by `fake` (clean_ai) and never logged, then dated
    `age_days` before RUN_AT, when the update runs."""
    conn = database.conn
    run = Run(
        conn,
        Base(),
        _client(conn, FakeConnector(default=fake)),
        load(),
        mode="full",
        now=RUN_AT,
        out_dir=tmp_path / "base",
    )
    result = asyncio.run(run.run("T0"))
    with conn:
        conn.execute(
            "UPDATE reports SET created_at = ? WHERE report_id = ?",
            ((RUN_AT - timedelta(days=age_days)).isoformat(), result.report_id),
        )
    return result


def run_update(
    database,
    tmp_path,
    *,
    data=None,
    ticked=None,
    fake=clean_ai,
    log=False,
    ai=True,
    confirmed_at=None,
    now=RUN_AT,
) -> tuple[Run, RunResult, Counting]:
    """An update of the company's newest report at `now` (RUN_AT by default), on `data` (Base
    by default), with a counting connector (or with no AI tool at all). `confirmed_at` is when
    its refresh was confirmed (None, as from the CLI: not known)."""
    conn = database.conn
    connector = Counting(default=fake)
    run = Run(
        conn,
        data or Base(),
        _client(conn, connector) if ai else None,
        load(),
        mode="full",
        now=now,
        out_dir=tmp_path / "update",
        log_predictions=log,
        backup_dir=tmp_path / "backups",
        update=UpdatePlan(ticked, confirmed_at),
    )
    return run, asyncio.run(run.run("T0")), connector


def base_and_update(
    database,
    tmp_path,
    *,
    data=None,
    ticked=None,
    age_days=21,
    fake=clean_ai,
    log=False,
    confirmed_at=None,
) -> tuple[RunResult, RunResult, FakeConnector]:
    """A full base report, dated `age_days` before the update, then an update of it with a
    counting connector. The base is always Base data written by clean_ai, and never logged;
    `data`, `ticked`, `fake`, `log` and `confirmed_at` are the update's."""
    base = run_base(database, tmp_path, age_days=age_days)
    _, update, connector = run_update(
        database,
        tmp_path,
        data=data,
        ticked=ticked,
        fake=fake,
        log=log,
        confirmed_at=confirmed_at,
    )
    return base, update, connector


def test_an_update_with_a_new_10q_rewrites_only_its_sections(database, tmp_path):
    _, update, ai = base_and_update(database, tmp_path, data=NewQuarter())  # 10-Q filed 20 Nov
    asked = {r.task_section for r in ai.requests if r.task == "narrate"}
    assert asked == {"risks", "results", "news", "watch"}  # news is 21 days old
    assert not any(r.task == "extract" and "Item 1" == r.section for r in ai.requests)
    # Only the new 10-Q costs a read: the 10-K's and the press release's are saved.
    assert {(r.accession, r.section) for r in ai.requests if r.task == "extract"} == {
        (NEW_10Q.accession, "Part II Item 1A"),
        (NEW_10Q.accession, "Part I Item 2"),
    }
    # Verify checks only the drafts.
    assert {r.task_section for r in ai.requests if r.task == "skeptic"} == asked


def test_an_update_reads_only_the_sources_of_the_sections_it_rewrites(database, tmp_path):
    run_base(database, tmp_path)
    with database.conn:  # every read costs a call again
        database.conn.execute("DELETE FROM evidence_cache")
    _, _, ai = run_update(database, tmp_path, data=NewQuarter())
    reads = {(r.accession, r.section) for r in ai.requests if r.task == "extract"}
    # Not the 10-K's Item 1 (the business only), nor the peers' 10-Ks (the trends only).
    assert reads == {
        ("0001-26-000001", "Item 7"),  # the results' source (the business's and trends' too)
        ("0001-26-000001", "Item 1A"),
        (NEW_10Q.accession, "Part II Item 1A"),
        (NEW_10Q.accession, "Part I Item 2"),
        (PRESS.accession, "Exhibit 99.1"),
    }


def test_nothing_out_of_date_makes_no_ai_call(database, tmp_path):
    _, update, ai = base_and_update(database, tmp_path, age_days=1)
    assert ai.requests_after_base() == []


def test_each_status_says_why_and_the_out_of_date_ones_are_rewritten(database, tmp_path):
    base = run_base(database, tmp_path)
    run, _, _ = run_update(database, tmp_path, data=NewQuarter())
    assert run.update_of == base.report_id
    assert {k: s.why for k, s in run.statuses.items()} == {
        SectionKey.BUSINESS: "No new 10-K",
        SectionKey.RISKS: "New 10-Q on 20 Nov",
        SectionKey.RESULTS: "New 10-Q on 20 Nov",
        SectionKey.NEWS: "21 days old",
        SectionKey.TRENDS: "No new peer 10-K",
        SectionKey.WATCH: "New 10-Q on 20 Nov",
    }
    assert run.writes == {SectionKey.RISKS, SectionKey.RESULTS, SectionKey.NEWS, SectionKey.WATCH}
    assert run.late == frozenset()
    assert {s.from_report_id for s in run.statuses.values()} == {base.report_id}


def test_ticked_sections_are_exactly_what_is_rewritten(database, tmp_path):
    _, _, ai = base_and_update(
        database, tmp_path, data=NewQuarter(), ticked=frozenset({SectionKey.NEWS})
    )
    assert {r.task_section for r in ai.requests_after_base() if r.task == "narrate"} == {"news"}
    # The new 10-Q dates risks, results and watch, but none of them was ticked: it isn't read.
    assert [r for r in ai.requests_after_base() if r.task == "extract"] == []


def test_out_of_date_sections_left_unticked_are_late(database, tmp_path):
    run_base(database, tmp_path)
    ticked = frozenset({SectionKey.BUSINESS, SectionKey.NEWS})  # the business is current
    run, _, ai = run_update(
        database, tmp_path, data=NewQuarter(), ticked=ticked, confirmed_at=CONFIRMED
    )
    assert run.writes == ticked
    assert run.late == {SectionKey.RISKS, SectionKey.RESULTS, SectionKey.WATCH}
    assert {r.task_section for r in ai.requests if r.task == "narrate"} == {"business", "news"}


@pytest.mark.parametrize(
    ("age_days", "ticked", "searches"),
    [
        (21, None, 1),  # News is out of date
        (1, None, 0),  # News is current
        (21, frozenset({SectionKey.RISKS}), 0),  # out of date, but not ticked
        (1, frozenset({SectionKey.NEWS}), 1),  # current, but ticked
    ],
)
def test_the_link_search_runs_only_when_news_is_rewritten(
    database, tmp_path, age_days, ticked, searches
):
    _, _, ai = base_and_update(
        database, tmp_path, data=Articles(), ticked=ticked, age_days=age_days, fake=news_ai
    )
    asked = ai.requests_after_base()
    assert [r.task for r in asked].count("link_search") == searches
    # Its two readable articles are read only when it runs.
    articles = [r for r in asked if r.task == "extract" and r.accession is None]
    assert len(articles) == 2 * searches


@pytest.mark.parametrize(
    ("ticked", "cut"), [(frozenset({SectionKey.NEWS}), False), (frozenset(REPORT_ORDER), True)]
)
def test_the_call_budget_counts_only_the_sections_rewritten(
    database, tmp_path, monkeypatch, ticked, cut
):
    run_base(database, tmp_path)
    # Every filing read is saved from the base. This budget has room for the link search, the
    # 3 allowlisted articles and News's draft, check, rewrite and re-check; six sections'
    # drafts and checks don't fit, so ticking all six leaves no room for rewrites.
    monkeypatch.setattr(config, "CALL_BUDGET", 1 + 3 + 4)
    run, _, _ = run_update(database, tmp_path, data=Articles(), ticked=ticked, fake=news_ai)
    assert len(run.articles) == 2  # the projection was made: it comes before the articles
    assert run.rewrites_cut is cut
    assert ("no section rewrites, to stay within the call budget" in run.cuts) is cut


def test_a_new_peer_10k_found_late_in_the_fetch_rewrites_the_trends(database, tmp_path):
    run_base(database, tmp_path, age_days=1)
    run, _, ai = run_update(database, tmp_path, data=NewPeerYear())
    assert run.writes == {SectionKey.TRENDS}
    assert run.statuses[SectionKey.TRENDS].why == "New peer 10-K on 18 Nov"
    assert {r.task_section for r in ai.requests if r.task == "narrate"} == {"trends"}
    # The new peer filing is the only read not saved from the base.
    [peer] = [d for d in run.peer_docs if d.filed == NEW_PEER_FILED]
    assert {r.accession for r in ai.requests if r.task == "extract"} == {peer.accession}


@pytest.mark.parametrize(
    ("ticked", "stored"),
    [(None, None), (frozenset({SectionKey.NEWS, SectionKey.RISKS}), ["risks", "news"])],
)
def test_an_update_records_its_base_and_where_each_section_comes_from(
    database, tmp_path, ticked, stored
):
    base, update, _ = base_and_update(database, tmp_path, data=NewQuarter(), ticked=ticked)
    conn = database.conn
    row = conn.execute(
        "SELECT json FROM step_outputs WHERE run_id = ? AND step = 'update'", (update.run_id,)
    ).fetchone()
    assert json.loads(row[0]) == {
        "base_report_id": base.report_id,
        "ticked": stored,
        "sources": {k.value: base.report_id for k in REPORT_ORDER},
        "confirmed_at": None,
    }
    updates = conn.execute(
        "SELECT updates_report_id FROM runs WHERE run_id = ?", (update.run_id,)
    ).fetchone()[0]
    assert updates == base.report_id


def test_the_base_is_the_newest_version_that_is_not_hidden(database, tmp_path):
    older = run_base(database, tmp_path / "a", age_days=30)
    newer = run_base(database, tmp_path / "b", age_days=21)
    report_marks.hide(database.conn, [newer.report_id])
    run, _, _ = run_update(database, tmp_path, data=NewQuarter())
    assert run.update_of == older.report_id
    assert {s.report_id for s in run.carry.values()} == {older.report_id}
    assert run.statuses[SectionKey.NEWS].why == "30 days old"


def test_the_sections_to_rewrite_are_decided_without_an_ai_tool(database, tmp_path):
    base = run_base(database, tmp_path)
    run, _, _ = run_update(database, tmp_path, data=NewQuarter(), ai=False)
    assert run.update_of == base.report_id
    assert set(run.statuses) == set(REPORT_ORDER)
    assert run.writes == {SectionKey.RISKS, SectionKey.RESULTS, SectionKey.NEWS, SectionKey.WATCH}


def test_a_full_report_writes_every_section_and_records_no_update(database, tmp_path):
    run, _ = run_full(database, tmp_path)
    assert run.update is None and run.update_of is None and run.carry == {}
    assert run.writes == frozenset(FULL_SECTIONS)
    assert all(run._writes(k) for k in FULL_SECTIONS)
    steps = {r[0] for r in database.conn.execute("SELECT step FROM step_outputs")}
    assert "update" not in steps


def test_an_update_is_a_full_method_run(database):
    with pytest.raises(ValueError, match="full"):
        Run(database.conn, Base(), None, load(), mode="slice", update=UpdatePlan())


# --- Saving an updated version -----------------------------------------------------------------

# The day the base report is dated (base_and_update's age_days=21 before RUN_AT).
base_day = (RUN_AT - timedelta(days=21)).date().isoformat()


def section(database, report_id: str, key: str) -> dict:
    """A stored section's JSON (key "report" is the whole report)."""
    row = database.conn.execute(
        "SELECT json FROM sections WHERE report_id = ? AND key = ?", (report_id, key)
    ).fetchone()
    return json.loads(row[0])


def claim_count(database, report_id: str, key: str) -> int:
    return database.conn.execute(
        "SELECT COUNT(*) FROM claims WHERE report_id = ? AND section = ?", (report_id, key)
    ).fetchone()[0]


def claim_rows(database, report_id: str, key: str) -> list[dict]:
    return [
        dict(r)
        for r in database.conn.execute(
            "SELECT * FROM claims WHERE report_id = ? AND section = ? ORDER BY sentence_id",
            (report_id, key),
        )
    ]


def origin_rows(database, report_id: str) -> dict[str, dict]:
    """An update's section_origins rows by key, without the writing run's filings they keep
    (test_a_carried_section_keeps_its_writers_filings_when_that_report_is_erased checks those)."""
    return {
        r["key"]: {k: r[k] for k in r.keys() if k != "written_filings"}
        for r in database.conn.execute(
            "SELECT * FROM section_origins WHERE report_id = ?", (report_id,)
        )
    }


def created_at(database, report_id: str) -> str:
    return database.conn.execute(
        "SELECT created_at FROM reports WHERE report_id = ?", (report_id,)
    ).fetchone()[0]


def templates_of(database, run_id: str) -> dict | None:
    row = database.conn.execute(
        "SELECT json FROM step_outputs WHERE run_id = ? AND step = 'templates'", (run_id,)
    ).fetchone()
    return json.loads(row[0]) if row else None


def one_cut(request):
    """clean_ai, with a fifth sentence in the business that the numeric guard removes."""
    if request.task == "narrate" and "Section 4" in request.instructions:
        ids = [s.id for s in request.sources]
        return answer(
            SectionDraft(
                section="business",
                sentences=[
                    DraftSentence(
                        text="Operating margin was {{metric:operating_margin}} over the past year.",
                        citations=[ids[0]],
                        stance="positive",
                    ),
                    DraftSentence(
                        text="Demand for widgets grew in 2026.",
                        citations=[ids[0]],
                        stance="positive",
                    ),
                    DraftSentence(
                        text="Competition is rising.", citations=[ids[-1]], stance="negative"
                    ),
                    DraftSentence(text="Costs are steady.", citations=[ids[-1]], stance="neutral"),
                    DraftSentence(text="Revenue doubled.", citations=[ids[0]], stance="positive"),
                ],
            ),
            model_id="fake-large",
        )
    return clean_ai(request)


def test_carried_sections_are_copied_exactly(database, tmp_path):
    base, update, _ = base_and_update(database, tmp_path, data=NewQuarter())
    old, new = (
        section(database, base.report_id, "business"),
        section(database, update.report_id, "business"),
    )
    assert new["sentences"] == old["sentences"]
    assert new["origin"]["status"] == "carried" and new["origin"]["written_at"].startswith(base_day)
    assert claim_count(database, update.report_id, "business") == claim_count(
        database, base.report_id, "business"
    )
    assert new["origin"] == {
        "status": "carried",
        "written_at": created_at(database, base.report_id),
        "from_report_id": base.report_id,
        "why": "No new 10-K",
        # Its sentences quote figures: as of when they were written, the whole time stored.
        "figures_as_of": created_at(database, base.report_id),
    }
    assert "origin" not in old
    # Only a claim's ID and report change; its checks, citations and stance are the base's.
    for key in ("business", "trends"):
        before, after = (
            claim_rows(database, base.report_id, key),
            claim_rows(database, update.report_id, key),
        )
        assert [r["claim_id"] for r in after] == [
            f"{update.report_id}:{r['sentence_id']}" for r in before
        ]
        assert [
            {k: v for k, v in r.items() if k not in ("claim_id", "report_id")} for r in after
        ] == [{k: v for k, v in r.items() if k not in ("claim_id", "report_id")} for r in before]
    # The report JSON's copy of the section says the same.
    report = section(database, update.report_id, "report")
    [business] = [s for s in report["sections"] if s["key"] == "business"]
    assert business == new
    row = origin_rows(database, update.report_id)["business"]
    assert row == {
        "report_id": update.report_id,
        "key": "business",
        "status": "carried",
        "written_at": created_at(database, base.report_id),
        "written_report_id": base.report_id,
        "checked_rating": base.rating,
        "why": "No new 10-K",
    }


def test_a_carried_sections_removed_claims_come_with_it(database, tmp_path):
    base = run_base(database, tmp_path, fake=one_cut)
    _, update, _ = run_update(database, tmp_path, data=NewQuarter())
    old = section(database, base.report_id, "report")
    [cut] = [e for e in old["removed"] if e["id"].startswith("business.")]
    report = section(database, update.report_id, "report")
    assert cut in report["removed"]
    assert report["direction_split"].get("positive") == 1  # the cut sentence's stance
    removed = [r for r in claim_rows(database, update.report_id, "business") if r["removed"]]
    assert [r["sentence_id"] for r in removed] == [cut["id"]]


def test_rewritten_sections_say_so(database, tmp_path):
    base, update, _ = base_and_update(database, tmp_path, data=NewQuarter())
    written = created_at(database, update.report_id)
    results = section(database, update.report_id, "results")
    assert results["origin"] == {
        "status": "rewritten",
        "written_at": written,
        "from_report_id": None,
        "why": "New 10-Q on 20 Nov",
        "figures_as_of": None,
    }
    assert [s["id"] for s in results["sentences"]] == [f"results.{n}" for n in range(1, 5)]
    rows = origin_rows(database, update.report_id)
    assert rows["results"] == {
        "report_id": update.report_id,
        "key": "results",
        "status": "rewritten",
        "written_at": written,
        "written_report_id": update.report_id,
        "checked_rating": update.rating,
        "why": "New 10-Q on 20 Nov",
    }
    # One row per AI section.
    assert {k: r["status"] for k, r in rows.items()} == {
        "business": "carried",
        "risks": "rewritten",
        "results": "rewritten",
        "news": "rewritten",
        "trends": "carried",
        "watch": "rewritten",
    }
    report = section(database, update.report_id, "report")
    assert (
        report["mode_note"] == "Updated version: 4 of 6 sections rewritten. No prediction logged."
    )
    base_on = (RUN_AT - timedelta(days=21)).astimezone()  # the base's day on the Mac's calendar
    assert (
        f"Updated from the report of {base_on.day} {base_on:%b %Y}; the other sections are"
        " carried over with their dates." in report["methodology"]
    )
    # The code-written sections carry no origin: they are always today's.
    assert [s["key"] for s in report["sections"] if "origin" not in s] == [
        "rating",
        "score",
        "valuation",
    ]


def test_risks_and_watch_keep_todays_code_lines(database, tmp_path):
    base = run_base(database, tmp_path)
    conn = database.conn
    # The base's code lines read differently, so a copy of them would show.
    for key in ("risks", "watch", "trends", "news"):
        body = section(database, base.report_id, key)
        body["paragraphs"] = [f"A {key} line from the base."]
        if key == "news":
            body["links"] = [
                {"title": "Old coverage", "url": "https://example.com/a", "publisher": "Ex"}
            ]
        with conn:
            conn.execute(
                "UPDATE sections SET json = ? WHERE report_id = ? AND key = ?",
                (json.dumps(body), base.report_id, key),
            )
    run, update, ai = run_update(database, tmp_path, ticked=frozenset())  # rewrites nothing
    assert ai.requests_after_base() == []
    render = json.loads(
        conn.execute(
            "SELECT json FROM step_outputs WHERE run_id = ? AND step = 'render'", (update.run_id,)
        ).fetchone()[0]
    )
    risks, watch, trends, news = (
        section(database, update.report_id, k) for k in ("risks", "watch", "trends", "news")
    )
    assert {s["origin"]["status"] for s in (risks, watch, trends)} == {"carried"}
    assert risks["paragraphs"] == render["risk_lines"] == run._risk_lines()
    assert watch["paragraphs"] == render["triggers"] and watch["paragraphs"]
    assert watch["sentences"] == section(database, base.report_id, "watch")["sentences"]
    assert trends["paragraphs"] == [
        "Economic series (FRED): UNRATE 4.3% (1 Oct 2026); DGS10 4.2% (4 Nov 2026)."
    ]
    # News is copied whole: its paragraphs and links are the base's.
    assert news["paragraphs"] == ["A news line from the base."]
    assert news["links"] == [
        {"title": "Old coverage", "url": "https://example.com/a", "publisher": "Ex"}
    ]
    # 21 days old and not ticked: out of date before the confirm, so carried, not late.
    assert news["origin"]["status"] == "carried"


def test_an_open_flag_follows_its_sentence(database, tmp_path):
    base = run_base(database, tmp_path)
    conn = database.conn
    old = f"{base.report_id}:business.1"
    goal1.add_review(
        conn, report_id=base.report_id, claim_id=old, origin="reader_flag", label="open"
    )
    settled = goal1.add_review(
        conn,
        report_id=base.report_id,
        claim_id=f"{base.report_id}:business.2",
        origin="reader_flag",
        label="open",
    )
    goal1.add_review(
        conn,
        report_id=base.report_id,
        claim_id=f"{base.report_id}:business.2",
        origin="reader_flag",
        label="not_an_error",
        resolves=settled,
    )
    # Risks is rewritten: its old sentence isn't in the new version, so neither is its flag.
    goal1.add_review(
        conn,
        report_id=base.report_id,
        claim_id=f"{base.report_id}:risks.1",
        origin="reader_flag",
        label="open",
    )
    _, update, _ = run_update(database, tmp_path, data=NewQuarter())
    flags = open_flags(conn, update.report_id)
    assert [(f["claim_id"], f["note"]) for f in flags] == [
        (f"{update.report_id}:business.1", f"Carried from {old}")
    ]
    assert (flags[0]["origin"], flags[0]["label"]) == ("reader_flag", "open")
    # The base keeps its own flags.
    assert {f["claim_id"] for f in open_flags(conn, base.report_id)} == {
        old,
        f"{base.report_id}:risks.1",
    }


@pytest.mark.parametrize(("data", "age_days", "rewritten"), [(NewQuarter, 21, 4), (Base, 1, 0)])
def test_the_update_counts_as_complete_with_its_carried_sections(
    database, tmp_path, data, age_days, rewritten
):
    _, update, _ = base_and_update(database, tmp_path, data=data(), age_days=age_days)
    assert update.status == "done"
    row = database.conn.execute(
        "SELECT r.narrative_complete, u.status FROM reports r JOIN runs u ON u.run_id = r.run_id"
        " WHERE r.report_id = ?",
        (update.report_id,),
    ).fetchone()
    assert tuple(row) == (1, "done")
    report = section(database, update.report_id, "report")
    assert report["mode_note"].startswith(f"Updated version: {rewritten} of 6 sections rewritten.")
    assert not any(
        "couldn't be written" in p for s in report["sections"] for p in s.get("paragraphs", [])
    )


def test_a_twice_carried_section_keeps_its_first_written_date(database, tmp_path):
    base, first, _ = base_and_update(database, tmp_path, data=NewQuarter())
    _, second, ai = run_update(database, tmp_path / "second", data=NewQuarter())
    assert ai.requests_after_base() == []  # nothing is out of date after the first update
    business = section(database, second.report_id, "business")
    assert business["origin"]["from_report_id"] == first.report_id
    assert business["origin"]["written_at"].startswith(base_day)
    assert business["origin"]["figures_as_of"] == created_at(database, base.report_id)
    assert business["sentences"] == section(database, base.report_id, "business")["sentences"]
    rows = origin_rows(database, second.report_id)
    assert rows["business"]["written_report_id"] == base.report_id
    assert rows["business"]["written_at"] == created_at(database, base.report_id)
    # A section the first update rewrote keeps that update's date.
    first_day = created_at(database, first.report_id)
    risks = section(database, second.report_id, "risks")["origin"]
    assert (risks["status"], risks["written_at"], risks["from_report_id"]) == (
        "carried",
        first_day,
        first.report_id,
    )
    assert risks["figures_as_of"] == first_day
    assert rows["risks"]["written_report_id"] == first.report_id
    # Its claims came along twice, under each version's own IDs.
    assert claim_count(database, second.report_id, "business") == claim_count(
        database, base.report_id, "business"
    )


def test_a_carried_section_keeps_its_writers_filings_when_that_report_is_erased(database, tmp_path):
    """The first update carries the business from the base. Once the base is erased (its
    report and run are gone), the business is still dated by the filings the base's run used,
    which the update's origin row kept: a second update finds nothing new in it."""
    conn = database.conn
    base, first, _ = base_and_update(database, tmp_path)  # Base data: only the news is old
    business = carry_sources(conn, COMPANY)[SectionKey.BUSINESS]
    assert (business.report_id, business.written_report_id) == (first.report_id, base.report_id)
    used = business.filings
    assert used and used == {
        f["accession"] for f in section(database, base.report_id, "report")["filings"]
    }
    kept = conn.execute(
        "SELECT key, written_filings FROM section_origins WHERE report_id = ?",
        (first.report_id,),
    ).fetchall()
    written_now = set(json.loads(dict(kept)["news"]))  # rewritten: the first update's own
    assert written_now == {
        f["accession"] for f in section(database, first.report_id, "report")["filings"]
    }
    assert set(json.loads(dict(kept)["business"])) == used

    report_marks.hide(conn, [base.report_id])
    assert report_marks.erase(conn, [base.report_id])["erased"] == [base.report_id]
    assert not conn.execute("SELECT 1 FROM runs WHERE run_id = ?", (base.run_id,)).fetchone()
    after = carry_sources(conn, COMPANY)[SectionKey.BUSINESS]
    assert (after.report_id, after.written_report_id, after.filings) == (
        first.report_id,
        base.report_id,
        used,
    )
    _, second, ai = run_update(database, tmp_path / "second")
    assert ai.requests_after_base() == []  # nothing new: nothing rewritten, nothing read
    origin = section(database, second.report_id, "business")["origin"]
    assert (origin["status"], origin["why"]) == ("carried", "No new 10-K")


def test_templates_are_saved_for_the_numbers_check(database, tmp_path):
    base, update, _ = base_and_update(database, tmp_path, data=NewQuarter())
    saved, base_saved = templates_of(database, update.run_id), templates_of(database, base.run_id)
    # A full report saves them too, from this build on: its sections can be carried later.
    assert set(base_saved) == set(saved) == {k.value for k in REPORT_ORDER}
    risks = saved["risks"]
    assert risks["sentences"] == {
        "risks.1": "Operating margin was {{metric:operating_margin}} over the past year.",
        "risks.2": "Demand for widgets grew in 2026.",
        "risks.3": "Competition is rising.",
        "risks.4": "Costs are steady.",
    }
    kind, margin = risks["values"]["metric:operating_margin"]
    assert kind == "percent" and isinstance(margin, float)
    assert section(database, update.report_id, "risks")["sentences"][0]["text"] == (
        f"Operating margin was {margin * 100:.1f}% over the past year."
    )
    # Carried sections pass on the templates of the version they come from.
    assert saved["business"] == base_saved["business"]
    assert saved["trends"] == base_saved["trends"]
    assert "macro:UNRATE" in saved["trends"]["values"]

    # The numbers check reads this shape.
    def now(value):
        return {
            "metric:operating_margin": PlaceholderValue("metric:operating_margin", "percent", value)
        }

    assert not numbers_moved(risks, now(margin))
    assert numbers_moved(risks, now(margin * 1.2))
    cik = database.conn.execute(
        "SELECT cik FROM runs WHERE run_id = ?", (update.run_id,)
    ).fetchone()[0]
    assert carry_sources(database.conn, cik)[SectionKey.RISKS].templates == risks


def test_a_full_report_saves_no_origins(database, tmp_path):
    _, result = run_full(database, tmp_path)
    conn = database.conn
    for (body,) in conn.execute(
        "SELECT json FROM sections WHERE report_id = ?", (result.report_id,)
    ):
        body = json.loads(body)
        assert "origin" not in body
        assert all("origin" not in s for s in body.get("sections", []))
    assert origin_rows(database, result.report_id) == {}
    report = section(database, result.report_id, "report")
    assert report["mode_note"] == "Full-method report. No prediction logged."
    assert not any(line.startswith("Updated from") for line in report["methodology"])


def test_a_confirmed_error_is_not_carried_even_when_left_unticked(database, tmp_path):
    base = run_base(database, tmp_path)
    goal1.add_review(
        database.conn,
        report_id=base.report_id,
        claim_id=f"{base.report_id}:business.1",
        origin="spot_check",
        citation_index=0,
        label="wrong",
    )
    _, update, ai = run_update(database, tmp_path, ticked=frozenset({SectionKey.NEWS}))
    assert {r.task_section for r in ai.requests if r.task == "narrate"} == {"news"}
    business = section(database, update.report_id, "business")
    assert business["sentences"] == []  # no version has it without the error
    assert business["origin"] == {
        "status": "not_updated",
        "written_at": None,
        "from_report_id": None,
        "why": "An error was confirmed in it",
        "figures_as_of": None,
    }
    assert claim_count(database, update.report_id, "business") == 0
    assert origin_rows(database, update.report_id)["business"]["status"] == "not_updated"


# --- Rating changes, the numbers check and late findings ---------------------------------------


def rated_before(database, base: RunResult, rating: str) -> None:
    """Make the base read as rated `rating` (its run's `rate` step), so its sections were
    checked against that rating, not the one the update gives."""
    conn = database.conn
    row = conn.execute(
        "SELECT json FROM step_outputs WHERE run_id = ? AND step = 'rate'", (base.run_id,)
    ).fetchone()
    with conn:
        conn.execute(
            "UPDATE step_outputs SET json = ? WHERE run_id = ? AND step = 'rate'",
            (json.dumps({**json.loads(row[0]), "rating": rating}), base.run_id),
        )


def figures_were(database, base: RunResult, key: str, name: str, value: float) -> None:
    """Make the base's saved templates say the section quoted `value` for `name`."""
    conn = database.conn
    saved = templates_of(database, base.run_id)
    saved[key]["values"][name][1] = value
    with conn:
        conn.execute(
            "UPDATE step_outputs SET json = ? WHERE run_id = ? AND step = 'templates'",
            (json.dumps(saved), base.run_id),
        )


def marking(*sections: str, mark: str = "tone", fake=clean_ai):
    """`fake`, with a skeptic that marks the first sentence of each check of `sections`."""

    def ai(request):
        section = Asked.of(request).task_section if request.task == "skeptic" else None
        if section not in sections:
            return fake(request)
        first = next(
            line.split(":", 1)[0].strip("- ")
            for line in request.instructions.splitlines()
            if line.startswith(f"- {section}.")
        )
        finding = SkepticFinding(
            sentence_id=first, mark=mark, problem_type="tone", explanation="reads like a Buy"
        )
        return answer(SkepticReport(findings=[finding]), model_id="fake-large")

    return ai


def checks(ai) -> Counter:
    return Counter(r.task_section for r in ai.requests if r.task == "skeptic")


def drafted(ai) -> set[str]:
    return {r.task_section for r in ai.requests if r.task == "narrate"}


def test_the_late_label_reads_as_the_spec_says():
    assert (
        wording.LATE_FILING.format(label="10-Q", filed=date(2026, 11, 27))
        == "A new 10-Q came out on 27 Nov, after this refresh was confirmed"
    )


@pytest.mark.parametrize(
    ("ticked", "carried"),
    [
        (None, {"business", "trends"}),
        # Out of date at the confirm but left unticked: carried, so checked too.
        (frozenset({SectionKey.NEWS}), {"business", "risks", "results", "trends", "watch"}),
    ],
)
def test_a_rating_change_checks_each_carried_section_once(database, tmp_path, ticked, carried):
    base = run_base(database, tmp_path)
    rated_before(database, base, "Buy")
    run, update, ai = run_update(database, tmp_path, data=NewQuarter(), ticked=ticked)
    assert update.rating == "Sell"
    assert not carried & drafted(ai)
    assert checks(ai) == Counter(carried | drafted(ai))  # one each
    rows = origin_rows(database, update.report_id)
    for key in carried:
        assert rows[key]["status"] == "carried"
        assert rows[key]["checked_rating"] == "Sell"  # checked against today's rating
        assert (
            section(database, update.report_id, key)["sentences"]
            == section(database, base.report_id, key)["sentences"]
        )
    # The check is the carried text, its cited paragraphs, today's rating and its saved reads.
    [business] = [r for r in ai.requests if r.task == "skeptic" and r.task_section == "business"]
    sentences = section(database, base.report_id, "business")["sentences"]
    cited = list(dict.fromkeys(c["id"] for s in sentences for c in s["citations"]))
    assert [s.id for s in business.sources] == cited
    for s in sentences:
        assert f"- {s['id']}: {s['text']} (cites:" in business.instructions
    assert "The rating, score and range from code: rating Sell;" in business.instructions
    assert "Evidence items given to the writer:\n- [driver] Demand for widgets grew." in (
        business.instructions
    )
    assert [r for r in ai.requests if r.task == "extract" and r.section == "Item 1"] == []


@pytest.mark.parametrize("mark", ["tone", "unsupported"])
@pytest.mark.parametrize("ticked", [None, frozenset({SectionKey.NEWS})])
def test_a_flagged_carried_section_is_rewritten(database, tmp_path, ticked, mark):
    base = run_base(database, tmp_path)
    rated_before(database, base, "Buy")
    run, update, ai = run_update(
        database, tmp_path, data=NewQuarter(), ticked=ticked, fake=marking("business", mark=mark)
    )
    assert SectionKey.BUSINESS in run.writes
    assert "business" in drafted(ai)  # its reads (saved from the base) gave it evidence
    assert checks(ai)["business"] == 2  # as carried, then as rewritten
    business = section(database, update.report_id, "business")
    assert business["origin"]["status"] == "rewritten"
    assert business["origin"]["why"] == "Checked again against the new rating"
    rows = origin_rows(database, update.report_id)
    assert rows["business"]["why"] == "Checked again against the new rating"
    assert rows["business"]["checked_rating"] == "Sell"
    # The trends passed their check: carried, and now checked against Sell.
    assert (rows["trends"]["status"], rows["trends"]["checked_rating"]) == ("carried", "Sell")


def test_no_rating_change_means_no_check(database, tmp_path):
    # Any check of the business or the trends would flag them.
    base, update, ai = base_and_update(
        database, tmp_path, data=NewQuarter(), fake=marking("business", "trends")
    )
    assert update.rating == base.rating
    assert set(checks(ai)) == drafted(ai) == {"risks", "results", "news", "watch"}
    rows = origin_rows(database, update.report_id)
    for key in ("business", "trends"):
        assert (rows[key]["status"], rows[key]["checked_rating"]) == ("carried", base.rating)


def test_a_check_that_fails_leaves_the_section_checked_against_its_old_rating(database, tmp_path):
    def broken(request):
        if request.task == "skeptic" and Asked.of(request).task_section == "business":
            return answer("not an answer", model_id="fake-large")
        return clean_ai(request)

    base = run_base(database, tmp_path)
    rated_before(database, base, "Buy")
    run, update, ai = run_update(database, tmp_path, ticked=frozenset(), fake=broken)
    assert run.writes == frozenset()
    rows = origin_rows(database, update.report_id)
    assert (rows["business"]["status"], rows["business"]["checked_rating"]) == ("carried", "Buy")
    assert (rows["trends"]["status"], rows["trends"]["checked_rating"]) == ("carried", "Sell")


def test_a_check_without_saved_reads_has_no_evidence_and_reads_nothing(database, tmp_path):
    base = run_base(database, tmp_path)
    rated_before(database, base, "Buy")
    with database.conn:
        database.conn.execute("DELETE FROM evidence_cache")
    _, _, ai = run_update(database, tmp_path, ticked=frozenset())
    assert set(checks(ai)) == {k.value for k in REPORT_ORDER}
    [business] = [r for r in ai.requests if r.task == "skeptic" and r.task_section == "business"]
    assert "Evidence items given to the writer:\n- none" in business.instructions
    assert [r.task for r in ai.requests] == ["skeptic"] * len(REPORT_ORDER)


def test_a_news_section_the_check_sends_to_a_rewrite_gets_its_link_search(database, tmp_path):
    base = run_base(database, tmp_path, age_days=1)  # the news is current: no early search
    rated_before(database, base, "Buy")
    run, update, ai = run_update(
        database, tmp_path, data=Articles(), fake=marking("news", fake=news_ai)
    )
    assert run.writes == {SectionKey.NEWS}
    assert [r.task for r in ai.requests].count("link_search") == 1
    assert len(run.articles) == 2
    assert drafted(ai) == {"news"}
    assert section(database, update.report_id, "news")["origin"]["status"] == "rewritten"


@pytest.mark.parametrize(("budget", "cut"), [(16, True), (17, False)])
def test_the_call_budget_counts_the_sections_the_check_sends_to_a_rewrite(
    database, tmp_path, monkeypatch, budget, cut
):
    base = run_base(database, tmp_path)
    rated_before(database, base, "Buy")
    # The projection: the link search, 5 checks of carried sections, News's and the business's
    # drafts and checks (every read is saved), 3 allowlisted articles and room for 2 rewrites
    # with their re-checks: 1 + 5 + 4 + 3 + 4 = 17.
    monkeypatch.setattr(config, "CALL_BUDGET", budget)
    run, _, _ = run_update(
        database,
        tmp_path,
        data=Articles(),
        ticked=frozenset({SectionKey.NEWS}),
        fake=marking("business", fake=news_ai),
    )
    assert run.writes == {SectionKey.NEWS, SectionKey.BUSINESS}
    assert run.rewrites_cut is cut


@pytest.mark.parametrize(("moved", "rewritten"), [(1.2, True), (1.05, False)])
def test_moved_numbers_rewrite_a_section_carried_from_a_new_version(
    database, tmp_path, moved, rewritten
):
    base = run_base(database, tmp_path, age_days=1)  # nothing else is out of date
    _, margin = templates_of(database, base.run_id)["business"]["values"]["metric:operating_margin"]
    figures_were(database, base, "business", "metric:operating_margin", margin / moved)
    run, update, ai = run_update(database, tmp_path)
    business = section(database, update.report_id, "business")["origin"]
    if rewritten:
        assert run.writes == {SectionKey.BUSINESS}
        assert drafted(ai) == {"business"}
        assert (business["status"], business["why"]) == (
            "rewritten",
            "Its figures moved more than 10%",
        )
    else:
        assert run.writes == frozenset() and ai.requests == []
        assert (business["status"], business["why"]) == ("carried", "No new 10-K")


def test_moved_numbers_in_a_ticked_refresh_label_the_section_late(database, tmp_path):
    base = run_base(database, tmp_path, age_days=1)
    _, margin = templates_of(database, base.run_id)["business"]["values"]["metric:operating_margin"]
    figures_were(database, base, "business", "metric:operating_margin", -margin)  # sign change
    run, update, ai = run_update(database, tmp_path, ticked=frozenset())
    assert ai.requests == []
    assert run.late == {SectionKey.BUSINESS}
    origin = section(database, update.report_id, "business")["origin"]
    assert origin == {
        "status": "late",
        "written_at": created_at(database, base.report_id),
        "from_report_id": base.report_id,
        "why": "Its figures moved more than 10%",
        "figures_as_of": created_at(database, base.report_id),
    }
    row = origin_rows(database, update.report_id)["business"]
    assert (row["status"], row["why"]) == ("late", "Its figures moved more than 10%")


def test_an_unticked_late_filing_is_labelled_and_costs_nothing(database, tmp_path):
    _, update, ai = base_and_update(
        database,
        tmp_path,
        data=NewQuarter(),
        ticked=frozenset({SectionKey.NEWS}),
        confirmed_at=CONFIRMED,
    )
    o = section(database, update.report_id, "results")["origin"]
    late = "A new 10-Q came out on 20 Nov, after this refresh was confirmed"
    assert o["status"] == "late" and o["why"] == late
    rows = origin_rows(database, update.report_id)
    assert {k: (r["status"], r["why"]) for k, r in rows.items() if r["status"] == "late"} == {
        key: ("late", late) for key in ("risks", "results", "watch")
    }
    assert drafted(ai) == {"news"}
    assert not any(r.accession == NEW_10Q.accession for r in ai.requests)
    stored = database.conn.execute(
        "SELECT json FROM step_outputs WHERE run_id = ? AND step = 'update'", (update.run_id,)
    ).fetchone()[0]
    assert json.loads(stored)["confirmed_at"] == CONFIRMED.isoformat()


def test_a_section_out_of_date_at_the_confirm_and_left_unticked_is_carried_with_its_own_why(
    database, tmp_path
):
    run_base(database, tmp_path)
    run, update, _ = run_update(
        database,
        tmp_path,
        data=NewQuarter(),
        ticked=frozenset({SectionKey.NEWS}),
        confirmed_at=datetime(2026, 11, 23, 15, tzinfo=UTC),  # after the 10-Q of 20 Nov
    )
    assert run.late == frozenset()
    for key in ("risks", "results", "watch"):
        origin = section(database, update.report_id, key)["origin"]
        assert (origin["status"], origin["why"]) == ("carried", "New 10-Q on 20 Nov")
        row = origin_rows(database, update.report_id)[key]
        assert (row["status"], row["why"]) == ("carried", "New 10-Q on 20 Nov")


@pytest.mark.parametrize(
    ("confirmed_at", "late"),
    [
        (datetime(2026, 11, 20, 3, tzinfo=UTC), True),  # 19 Nov in New York
        (datetime(2026, 11, 21, 2, tzinfo=UTC), False),  # 20 Nov in New York: the 10-Q's day
        (None, False),  # not known (the CLI): nothing is late by its filing
    ],
)
def test_a_filing_is_late_when_it_came_out_after_the_confirms_new_york_day(
    database, tmp_path, confirmed_at, late
):
    run_base(database, tmp_path)
    run, _, _ = run_update(
        database,
        tmp_path,
        data=NewQuarter(),
        ticked=frozenset({SectionKey.NEWS}),
        confirmed_at=confirmed_at,
    )
    assert run.late == (
        {SectionKey.RISKS, SectionKey.RESULTS, SectionKey.WATCH} if late else frozenset()
    )


NEW_10K = Doc(
    "10-K",
    "10-K",
    "0001-26-000005",
    "https://www.sec.gov/k2.htm",
    "https://www.sec.gov/k2-index.htm",
    date(2026, 11, 22),
    ten_k(),
)


class NewYear(NewQuarter):
    """The new quarter's data, with a newer 10-K too (filed 22 Nov 2026)."""

    async def filing_documents(self, cik, *, today):
        docs = await super().filing_documents(cik, today=today)
        return [NEW_10K if d.role == "10-K" else d for d in docs]


def test_the_newest_late_filing_names_the_why(database, tmp_path):
    _, update, _ = base_and_update(
        database,
        tmp_path,
        data=NewYear(),
        ticked=frozenset({SectionKey.NEWS}),
        confirmed_at=CONFIRMED,
    )
    rows = origin_rows(database, update.report_id)
    late = "A new 10-K came out on 22 Nov, after this refresh was confirmed"
    for key in ("business", "risks", "results", "trends", "watch"):
        assert (rows[key]["status"], rows[key]["why"]) == ("late", late)


# --- Fallbacks, resume and the same prediction -------------------------------------------------

# The day the base report is dated, as a label prints it: on the Mac's calendar (14 Oct in
# California, 15 Oct in UTC).
BASE_DAY = f"{(RUN_AT - timedelta(days=21)).astimezone():%-d %b}"
STOPPED = f"Not updated yet: the run stopped. This is the {BASE_DAY} text."


def limited(request):
    """clean_ai, except that every draft meets a usage limit: the AI steps stop at step 11."""
    if request.task == "narrate":
        return AIUsageLimit("You've hit your limit. Resets 3am")
    return clean_ai(request)


def refusing(*sections: str, fake=clean_ai):
    """`fake`, with a skeptic that finds every sentence of `sections` unsupported, each check."""

    def ai(request):
        section = Asked.of(request).task_section if request.task == "skeptic" else None
        if section not in sections:
            return fake(request)
        ids = [
            line.split(":", 1)[0].strip("- ")
            for line in request.instructions.splitlines()
            if line.startswith(f"- {section}.")
        ]
        findings = [
            SkepticFinding(
                sentence_id=i, mark="unsupported", problem_type="unsupported", explanation="no"
            )
            for i in ids
        ]
        return answer(SkepticReport(findings=findings), model_id="fake-large")

    return ai


def day_of(stamp: str) -> str:
    """A stored time's day as a label prints it: on the Mac's calendar."""
    return f"{datetime.fromisoformat(stamp).astimezone():%-d %b}"


def without_ids(rows: list[dict]) -> list[dict]:
    return [{k: v for k, v in r.items() if k not in ("claim_id", "report_id")} for r in rows]


def update_output(database, run_id: str) -> dict:
    row = database.conn.execute(
        "SELECT json FROM step_outputs WHERE run_id = ? AND step = 'update'", (run_id,)
    ).fetchone()
    return json.loads(row[0])


def test_the_fallback_labels_read_as_the_spec_says():
    assert (
        wording.KEPT_OLD.format(
            today=date(2026, 11, 26), written=datetime(2026, 11, 5, 10, tzinfo=UTC)
        )
        == "Couldn't be updated on 26 Nov; this is the 5 Nov text."
    )
    assert (
        wording.NOT_UPDATED_YET.format(written=datetime(2026, 11, 5, 10, tzinfo=UTC))
        == "Not updated yet: the run stopped. This is the 5 Nov text."
    )


@pytest.mark.parametrize(("zone", "day"), [("America/Los_Angeles", "14 Oct"), ("UTC", "15 Oct")])
def test_every_date_an_update_shows_is_the_local_day(database, tmp_path, monkeypatch, zone, day):
    """The base was written at 01:00 UTC on 15 Oct: 6 pm on 14 Oct in California. A carried
    heading's date and its "figures as of", the labels of a rewrite that kept its old text or
    never ran, and the methodology's line all give that day on the Mac's calendar."""
    import time

    from tearsheet.render import origin_line, version_year

    monkeypatch.setenv("TZ", zone)
    time.tzset()
    try:
        # News, 21 days old, is rewritten; its checks remove every sentence, so it keeps its
        # old text. The business is carried, and its sentences quote figures.
        base, kept, _ = base_and_update(database, tmp_path, fake=refusing("news"))
        assert created_at(database, base.report_id) == "2026-10-15T01:00:00+00:00"
        report = section(database, kept.report_id, "report")
        by_key = {s["key"]: s for s in report["sections"]}
        business = by_key["business"]
        assert origin_line(
            business["origin"], sentences=business["sentences"], year=version_year(report)
        ) == (f"Written {day} · no new 10-K since · figures as of {day}")
        today = day_of(created_at(database, kept.report_id))
        assert by_key["news"]["origin"]["why"] == (
            f"Couldn't be updated on {today}; this is the {day} text."
        )
        assert (
            f"Updated from the report of {day} 2026; the other sections are carried over with"
            " their dates." in report["methodology"]
        )
        # A new 10-Q sends the risks to a rewrite, and the drafts meet a usage limit: the risks
        # keep the base's text, carried through the first update.
        _, stopped, _ = run_update(database, tmp_path / "stopped", data=NewQuarter(), fake=limited)
        assert stopped.status == "stopped"
        risks = section(database, stopped.report_id, "risks")
        assert (
            risks["origin"]["why"] == f"Not updated yet: the run stopped. This is the {day} text."
        )
    finally:
        monkeypatch.undo()
        time.tzset()


def test_an_empty_rewrite_carries_the_old_text_labelled(database, tmp_path):
    # The news, 21 days old, is the only section rewritten. Its checks remove every sentence,
    # in its draft and again in its one rewrite.
    base, update, ai = base_and_update(database, tmp_path, fake=refusing("news"))
    assert drafted(ai) == {"news"} and checks(ai)["news"] == 2
    assert update.status == "done"
    old, new = (
        section(database, base.report_id, "news"),
        section(database, update.report_id, "news"),
    )
    assert new["sentences"] == old["sentences"] and new["sentences"]
    label = f"Couldn't be updated on {day_of(created_at(database, update.report_id))}; this is the {BASE_DAY} text."
    assert new["origin"] == {
        "status": "kept_old",
        "written_at": created_at(database, base.report_id),
        "from_report_id": base.report_id,
        "why": label,
        "figures_as_of": created_at(database, base.report_id),
    }
    assert origin_rows(database, update.report_id)["news"] == {
        "report_id": update.report_id,
        "key": "news",
        "status": "kept_old",
        "written_at": created_at(database, base.report_id),
        "written_report_id": base.report_id,
        "checked_rating": base.rating,
        "why": label,
    }
    # Its claims are the old text's; the sentences the checks removed from the rewrite aren't
    # part of this version (they would take the old sentences' IDs).
    assert without_ids(claim_rows(database, update.report_id, "news")) == without_ids(
        claim_rows(database, base.report_id, "news")
    )
    report = section(database, update.report_id, "report")
    assert not [e for e in report["removed"] if e["id"].startswith("news.")]
    assert report["direction_split"] == {}
    assert report["mode_note"].startswith("Updated version: 0 of 6 sections rewritten.")
    assert (
        templates_of(database, update.run_id)["news"] == templates_of(database, base.run_id)["news"]
    )
    complete = database.conn.execute(
        "SELECT narrative_complete FROM reports WHERE report_id = ?", (update.report_id,)
    ).fetchone()[0]
    assert complete == 1


class LinksOnly(WithNews):
    """News links to list, but no company press release and no trend peer's 10-K: today's News
    and Trends have nothing to be written from."""


def test_an_empty_news_rewrite_shows_todays_news(database, tmp_path):
    conn = database.conn
    base = run_base(database, tmp_path)
    with conn:  # article reading off, its true default: News lists today's links, unread
        conn.execute("DELETE FROM settings WHERE key = 'news_articles'")
    ticked = frozenset({SectionKey.NEWS, SectionKey.TRENDS})
    _, update, ai = run_update(database, tmp_path, data=LinksOnly(), ticked=ticked, fake=news_ai)
    assert update.status == "done"
    assert [r.task for r in ai.requests].count("link_search") == 1
    assert drafted(ai) == set()  # neither had anything to draft from
    # News is today's, as a full report on the same day shows it: no sentences, its own
    # paragraph and the links this run's search found.
    full = Run(
        conn,
        LinksOnly(),
        _client(conn, FakeConnector(default=news_ai)),
        load(),
        mode="full",
        now=RUN_AT,
        out_dir=tmp_path / "full",
    )
    today = section(database, asyncio.run(full.run("T0")).report_id, "news")
    news = section(database, update.report_id, "news")
    assert news["sentences"] == [] and claim_count(database, update.report_id, "news") == 0
    assert news["paragraphs"] == today["paragraphs"]
    assert news["links"] == today["links"] and news["links"]
    assert {link["note"] for link in news["links"]} == {"Not read"}
    assert news["origin"] == {
        "status": "rewritten",
        "written_at": created_at(database, update.report_id),
        "from_report_id": None,
        "why": "21 days old",
        "figures_as_of": None,
    }
    assert origin_rows(database, update.report_id)["news"]["status"] == "rewritten"
    # Trends with no peer filing still carry the old text, labelled.
    trends = section(database, update.report_id, "trends")
    assert trends["sentences"] == section(database, base.report_id, "trends")["sentences"]
    assert (trends["origin"]["status"], trends["origin"]["why"]) == (
        "kept_old",
        f"Couldn't be updated on {day_of(created_at(database, update.report_id))}; "
        f"this is the {BASE_DAY} text.",
    )
    report = section(database, update.report_id, "report")
    assert report["mode_note"].startswith("Updated version: 1 of 6 sections rewritten.")


def test_news_and_trends_with_nothing_to_write_from_are_carried_whole(database, tmp_path):
    """A full report with no press release (article reading off, its true default) and no
    trend peer's 10-K: its News lists links only and its trends say there are no peer filings.
    They date the sections from that report, so an update finds nothing out of date, carries
    them whole and checks nothing in them against a new rating."""
    conn = database.conn
    with conn:
        conn.execute("DELETE FROM settings WHERE key = 'news_articles'")
    full = Run(
        conn,
        LinksOnly(),
        _client(conn, FakeConnector(default=news_ai)),
        load(),
        mode="full",
        now=RUN_AT,
        out_dir=tmp_path / "full",
    )
    base = asyncio.run(full.run("T0"))
    old = {key: section(database, base.report_id, key) for key in ("news", "trends")}
    assert old["news"]["sentences"] == [] and old["news"]["links"]
    assert old["trends"]["sentences"] == []
    src = carry_sources(conn, COMPANY)
    assert {src[k].report_id for k in (SectionKey.NEWS, SectionKey.TRENDS)} == {base.report_id}
    rated_before(database, base, "an earlier rating")  # every carried section is checked again

    run, update, ai = run_update(database, tmp_path, data=LinksOnly(), fake=news_ai)
    assert update.status == "done"
    assert run.writes == frozenset()  # nothing is out of date
    assert drafted(ai) == set() and "link_search" not in {r.task for r in ai.requests}
    # The sections with sentences are checked against the new rating; these two have none,
    # so the call budget counts no check for them either.
    assert set(checks(ai)) == {"business", "risks", "results", "watch"}
    assert run._recheck_calls == 4
    whys = {"news": wording.NOTHING_FOR_NEWS, "trends": wording.NOTHING_FOR_TRENDS}
    for key, why in whys.items():
        new = section(database, update.report_id, key)
        assert new["sentences"] == [] and new["origin"] == {
            "status": "carried",
            "written_at": created_at(database, base.report_id),
            "from_report_id": base.report_id,
            "why": why,
            "figures_as_of": None,
        }
    news = section(database, update.report_id, "news")
    assert (news["paragraphs"], news["links"]) == (old["news"]["paragraphs"], old["news"]["links"])
    complete = conn.execute(
        "SELECT narrative_complete FROM reports WHERE report_id = ?", (update.report_id,)
    ).fetchone()[0]
    assert complete == 1
    # Carried twice, they keep the first report's date.
    again = carry_sources(conn, COMPANY)[SectionKey.NEWS]
    assert (again.report_id, again.written_report_id) == (update.report_id, base.report_id)


def test_trends_with_nothing_to_write_from_again_are_todays(database, tmp_path):
    """Trends with no peer filings, 91 days old: the update's rewrite has nothing to write from
    either, so it is today's trends, not the old empty one labelled "Couldn't be updated", and
    the next plan finds it current."""
    conn = database.conn
    with conn:
        conn.execute("DELETE FROM settings WHERE key = 'news_articles'")
    full = Run(
        conn,
        LinksOnly(),
        _client(conn, FakeConnector(default=news_ai)),
        load(),
        mode="full",
        now=RUN_AT,
        out_dir=tmp_path / "full",
    )
    base = asyncio.run(full.run("T0"))
    with conn:
        conn.execute(
            "UPDATE reports SET created_at = ? WHERE report_id = ?",
            ((RUN_AT - timedelta(days=TRENDS_DAYS + 1)).isoformat(), base.report_id),
        )
    run, update, _ = run_update(database, tmp_path, data=LinksOnly(), fake=news_ai)
    assert SectionKey.TRENDS in run.writes
    trends = section(database, update.report_id, "trends")
    assert trends["sentences"] == []
    assert (trends["origin"]["status"], trends["origin"]["written_at"]) == (
        "rewritten",
        created_at(database, update.report_id),
    )
    statuses = check(
        carry_sources(conn, COMPANY), {}, now=RUN_AT + timedelta(days=1), prompts=current_prompts()
    )
    assert not statuses[SectionKey.TRENDS].out_of_date
    assert statuses[SectionKey.TRENDS].why == wording.NOTHING_FOR_TRENDS


def test_a_stopped_update_never_shows_an_unwritten_section_as_updated(database, tmp_path):
    base = run_base(database, tmp_path)
    # A confirmed error stops the business being carried, so nothing can stand in for it.
    goal1.add_review(
        database.conn,
        report_id=base.report_id,
        claim_id=f"{base.report_id}:business.1",
        origin="spot_check",
        citation_index=0,
        label="wrong",
    )
    run, update, ai = run_update(database, tmp_path, data=NewQuarter(), fake=limited)
    assert update.status == "stopped"
    rewrites = {SectionKey.BUSINESS, SectionKey.RISKS, SectionKey.RESULTS, SectionKey.NEWS}
    assert run.writes == rewrites | {SectionKey.WATCH}
    # The first draft met the limit; the ones queued behind it were never sent.
    assert drafted(ai) and drafted(ai) <= {k.value for k in run.writes}
    report = section(database, update.report_id, "report")
    assert {s["key"]: s["origin"]["status"] for s in report["sections"] if "origin" in s} == {
        "business": "not_updated",
        "risks": "not_updated",
        "results": "not_updated",
        "news": "not_updated",
        "trends": "carried",
        "watch": "not_updated",
    }
    rows = origin_rows(database, update.report_id)
    for key in ("risks", "results", "news", "watch"):
        new, old = section(database, update.report_id, key), section(database, base.report_id, key)
        assert new["sentences"] == old["sentences"] and new["sentences"]
        assert new["origin"] == {
            "status": "not_updated",
            "written_at": created_at(database, base.report_id),
            "from_report_id": base.report_id,
            "why": STOPPED,
            "figures_as_of": created_at(database, base.report_id),
        }
        assert claim_count(database, update.report_id, key) == claim_count(
            database, base.report_id, key
        )
        assert (rows[key]["status"], rows[key]["why"], rows[key]["written_report_id"]) == (
            "not_updated",
            STOPPED,
            base.report_id,
        )
    # With nothing to carry, the business stays unwritten, and its heading says why.
    business = section(database, update.report_id, "business")
    assert business["sentences"] == []
    assert (business["origin"]["status"], business["origin"]["why"]) == (
        "not_updated",
        "An error was confirmed in it",
    )
    assert any("couldn't be written" in p for p in business["paragraphs"])
    assert report["mode_note"].startswith("Updated version: 0 of 6 sections rewritten.")
    complete = database.conn.execute(
        "SELECT narrative_complete FROM reports WHERE report_id = ?", (update.report_id,)
    ).fetchone()[0]
    assert complete == 0


def logged_update(database, tmp_path, *, fake, ticked=None, confirmed_at=None):
    """An update at RUN_AT on LoggedNewQuarter (a 10-Q of 3 Nov), with its inputs saved so it
    can be resumed (as `run-update`)."""
    rawstore = RawStore(tmp_path / "data" / "raw", database.conn)
    connector = Counting(default=fake)
    run = Run(
        database.conn,
        LoggedNewQuarter(rawstore, "run-update"),
        _client(database.conn, connector),
        load(),
        mode="full",
        now=RUN_AT,
        out_dir=None,
        run_id="run-update",
        rawstore=rawstore,
        update=UpdatePlan(ticked, confirmed_at),
    )
    return run, asyncio.run(run.run("T0")), connector


def resume(database, tmp_path, *, fake=clean_ai) -> tuple[RunResult, Counting]:
    connector = Counting(default=fake)
    result = resume_run(
        database.conn,
        "run-update",
        raw_dir=tmp_path / "data" / "raw",
        ai=_client(database.conn, connector),
        out_dir=None,
    )
    return result, connector


def test_a_resumed_update_carries_what_it_chose_at_the_start(database, tmp_path, monkeypatch):
    monkeypatch.setattr(membership, "MIN_ROWS", 1)
    conn = database.conn
    base = run_base(database, tmp_path)
    # The results are ticked. Risks and watch, dated by the 10-Q of 3 Nov, are left unticked by
    # a confirm two days before it, so they are late.
    confirmed = datetime(2026, 11, 1, tzinfo=UTC)
    _, stopped, _ = logged_update(
        database,
        tmp_path,
        fake=limited,
        ticked=frozenset({SectionKey.RESULTS}),
        confirmed_at=confirmed,
    )
    assert stopped.status == "stopped"
    results = section(database, stopped.report_id, "results")["origin"]
    assert (results["status"], results["why"]) == ("not_updated", STOPPED)
    chosen = update_output(database, "run-update")
    assert chosen["sources"] == {k.value: base.report_id for k in REPORT_ORDER}
    # A newer version is written before the resume (Review Focus 5): the newest there is now.
    newer = run_base(database, tmp_path / "newer")
    later = datetime.fromisoformat(created_at(database, stopped.report_id)) + timedelta(hours=1)
    with conn:
        conn.execute(
            "UPDATE reports SET created_at = ? WHERE report_id = ?",
            (later.isoformat(), newer.report_id),
        )
    assert newest_version(conn, COMPANY) == newer.report_id

    result, ai = resume(database, tmp_path)
    assert result.status == "done" and result.report_id == f"{stopped.report_id}-r1"
    assert drafted(ai) == {"results"}  # still exactly the ticks
    rows = origin_rows(database, result.report_id)
    assert {k: (r["status"], r["written_report_id"]) for k, r in rows.items()} == {
        "business": ("carried", base.report_id),
        "risks": ("late", base.report_id),
        "results": ("rewritten", result.report_id),
        "news": ("carried", base.report_id),
        "trends": ("carried", base.report_id),
        "watch": ("late", base.report_id),
    }
    late = "A new 10-Q came out on 3 Nov, after this refresh was confirmed"
    assert rows["risks"]["why"] == rows["watch"]["why"] == late
    for key in ("business", "risks", "news", "trends", "watch"):
        origin = section(database, result.report_id, key)["origin"]
        assert origin["from_report_id"] == base.report_id
        assert origin["written_at"] == created_at(database, base.report_id)
        assert (
            section(database, result.report_id, key)["sentences"]
            == section(database, base.report_id, key)["sentences"]
        )
    # What the run chose is kept as it was; the run still updates the base.
    assert update_output(database, "run-update") == chosen
    assert conn.execute(
        "SELECT updates_report_id FROM runs WHERE run_id = 'run-update'"
    ).fetchone()[0] == (base.report_id)


def test_a_resumed_update_keeps_the_rating_checks_it_made(database, tmp_path, monkeypatch):
    monkeypatch.setattr(membership, "MIN_ROWS", 1)
    base = run_base(database, tmp_path)
    rated_before(database, base, "Buy")

    def first(request):
        return limited(request) if request.task == "narrate" else marking("business")(request)

    _, stopped, ai = logged_update(database, tmp_path, fake=first)
    assert stopped.status == "stopped" and stopped.rating != "Buy"
    # The carried business and trends were checked against the new rating; the business was
    # flagged, so it is rewritten, but the drafts stopped.
    assert checks(ai) == Counter({"business": 1, "trends": 1})
    business = section(database, stopped.report_id, "business")["origin"]
    assert (business["status"], business["why"]) == ("not_updated", STOPPED)

    result, again = resume(database, tmp_path)
    assert result.status == "done"
    # The resume makes no check again: only the drafts' own checks.
    assert checks(again) == Counter({"business": 1, "risks": 1, "results": 1, "watch": 1})
    rows = origin_rows(database, result.report_id)
    assert (rows["business"]["status"], rows["business"]["why"]) == (
        "rewritten",
        "Checked again against the new rating",
    )
    assert (rows["trends"]["status"], rows["trends"]["checked_rating"]) == (
        "carried",
        result.rating,
    )


def test_each_rating_check_is_saved_as_it_comes_back(database, tmp_path, monkeypatch):
    """Tearsheet quits while the carried sections are checked against the new rating: the
    checks that came back are kept, so a resume never asks them again. Here the trends' check
    never comes back, and the run ends with it."""
    monkeypatch.setattr(membership, "MIN_ROWS", 1)
    base = run_base(database, tmp_path)
    rated_before(database, base, "Buy")

    class Quit(Exception):
        pass

    def quits(request):
        if request.task == "skeptic" and Asked.of(request).task_section == "trends":
            return Quit("Tearsheet quit")
        return marking("business")(request)

    with pytest.raises(Quit):
        logged_update(database, tmp_path, fake=quits)
    row = database.conn.execute(
        "SELECT json FROM step_outputs WHERE run_id = 'run-update' AND step = 'recheck'"
    ).fetchone()
    assert row is not None, "the business's check wasn't saved"
    saved = json.loads(row[0])
    assert saved["rating"] != "Buy"
    assert saved["checked"] == {"business": True}  # flagged, so a resume rewrites it


def test_an_update_without_its_stored_choices_is_not_resumed(database, tmp_path, monkeypatch):
    monkeypatch.setattr(membership, "MIN_ROWS", 1)
    run_base(database, tmp_path)
    logged_update(database, tmp_path, fake=limited)
    assert why_not_resumable(database.conn, "run-update") is None
    with database.conn:
        database.conn.execute(
            "DELETE FROM step_outputs WHERE run_id = 'run-update' AND step = 'update'"
        )
    assert why_not_resumable(database.conn, "run-update") == (
        "Run run-update is an update without the choices it started with, so it can't be "
        "resumed; start a new refresh instead."
    )


@pytest.mark.parametrize("hidden", [False, True])
def test_an_update_with_no_earlier_version_runs_as_a_full_report(database, tmp_path, hidden):
    conn = database.conn
    if hidden:
        report_marks.hide(conn, [run_base(database, tmp_path).report_id])
    run, result, ai = run_update(database, tmp_path)
    assert run.update is None and run.update_of is None and run.carry == {}
    assert run.writes == frozenset(FULL_SECTIONS)
    assert drafted(ai) == {k.value for k in REPORT_ORDER}
    row = conn.execute(
        "SELECT updates_report_id, status FROM runs WHERE run_id = ?", (result.run_id,)
    ).fetchone()
    assert tuple(row) == (None, "done")
    steps = {
        r[0]
        for r in conn.execute("SELECT step FROM step_outputs WHERE run_id = ?", (result.run_id,))
    }
    assert "update" not in steps
    assert origin_rows(database, result.report_id) == {}
    report = section(database, result.report_id, "report")
    assert report["mode_note"] == "Full-method report. No prediction logged."
    # Counted as a full report is, in Goal 1 and the typical figures.
    assert result.report_id in goal1.counted_reports(conn, goal1_round=1)
    assert (
        conn.execute(
            "SELECT goal1_round FROM reports WHERE report_id = ?", (result.report_id,)
        ).fetchone()[0]
        == 1
    )
    if not hidden:
        assert typical_seconds(conn) is not None


def test_a_real_update_run_is_left_out_of_goal1(database, tmp_path):
    base, update, _ = base_and_update(database, tmp_path, data=NewQuarter())
    conn = database.conn
    rounds = dict(conn.execute("SELECT report_id, goal1_round FROM reports").fetchall())
    assert rounds == {base.report_id: 1, update.report_id: None}
    assert goal1.counted_reports(conn, goal1_round=1) == [base.report_id]


PREDICTED = ("rating", "score", "probability", "bear", "base", "bull")


def prediction_after(folder, *, second: str) -> SimpleNamespace:
    """The prediction a run logs at RUN_AT on NewQuarter data, in a data folder of its own that
    already holds the base report (never logged): a full report, or an update of the base."""
    db = open_database(folder / "data" / "tearsheet.sqlite")
    try:
        run_base(db, folder)
        if second == "full":
            run = Run(
                db.conn,
                NewQuarter(),
                _client(db.conn, FakeConnector(default=clean_ai)),
                load(),
                mode="full",
                now=RUN_AT,
                out_dir=folder / "full",
                log_predictions=True,
                backup_dir=folder / "backups",
            )
            asyncio.run(run.run("T0"))
            assert run.update is None
        else:
            run, _, _ = run_update(db, folder, data=NewQuarter(), log=True)
            assert run.update_of is not None and run.writes != frozenset(FULL_SECTIONS)
        [row] = db.conn.execute("SELECT * FROM predictions").fetchall()
        assert row["run_id"] == run.run_id
        return SimpleNamespace(**dict(row))
    finally:
        db.conn.close()


def test_an_update_makes_the_same_prediction_as_a_full_report(tmp_path):
    full = prediction_after(tmp_path / "a", second="full")
    upd = prediction_after(tmp_path / "b", second="update")
    assert full.rating is not None
    assert [getattr(full, f) for f in PREDICTED] == [getattr(upd, f) for f in PREDICTED]
    assert (full.uncertainty, full.percentile_lines_json) == (
        upd.uncertainty,
        upd.percentile_lines_json,
    )


class Fresh(WithFilingList, Base):
    """The base's data, with SEC's filing list and prices up to each run's own day, so a run a
    month later is rated rather than withheld for stale prices."""


def test_the_30_day_rule_logs_one_official_prediction(database, tmp_path):
    conn = database.conn
    full = Run(
        conn,
        Fresh(),
        _client(conn, FakeConnector(default=clean_ai)),
        load(),
        mode="full",
        now=RUN_AT,
        out_dir=tmp_path / "full",
        log_predictions=True,
        backup_dir=tmp_path / "backups",
    )
    asyncio.run(full.run("T0"))
    assert full.prediction_id is not None and len(prediction_rows(database)) == 1
    # An update inside the 30 days logs nothing more.
    inside, result, _ = run_update(
        database,
        tmp_path / "inside",
        data=Fresh(),
        log=True,
        now=RUN_AT + timedelta(days=29, hours=23),
    )
    assert inside.update_of is not None and result.rating is not None
    assert inside.prediction_id is None and len(prediction_rows(database)) == 1
    assert "only the first rated run in 30 days is official" in inside.prediction_note
    assert section(database, result.report_id, "report")["mode_note"].endswith(
        "No prediction logged."
    )
    # One after them is official, through the same path as a full report.
    after, result, _ = run_update(
        database, tmp_path / "after", data=Fresh(), log=True, now=RUN_AT + timedelta(days=30)
    )
    rows = prediction_rows(database)
    assert after.update_of is not None
    assert len(rows) == 2 and rows[1]["run_id"] == after.run_id == result.run_id
    assert rows[1]["prediction_id"] == after.prediction_id
    assert rows[1]["previous_rating"] == rows[0]["rating"]
    assert section(database, result.report_id, "report")["mode_note"].endswith(
        "Logged as an official prediction."
    )
