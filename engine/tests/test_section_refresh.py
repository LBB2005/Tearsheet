"""The engine's updated version of a report (a section refresh): its records and what it leaves
out of Goal 1 and the typical figures. Every run here uses the fake data and the fake AI tool."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from datetime import UTC, date, datetime, timedelta

from tearsheet import batch, goal1, report_marks
from tearsheet.ai.schemas import SectionKey
from tearsheet.pipeline import typical_seconds
from tearsheet.prompts import load_prompt
from tearsheet.render import PlaceholderValue
from tearsheet.section_refresh import (
    NEWS_DAYS,
    RECORDED_PROMPTS,
    REPORT_ORDER,
    SECTION_PROMPTS,
    TRENDS_DAYS,
    CarrySource,
    SourceDoc,
    carry_sources,
    check,
    confirmed_errors,
    numbers_moved,
    open_flags,
)
from tests.test_pipeline import run_full as _run_full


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
):
    """One report built straight into the tables. `sections` maps a key to its sentence ids
    (an empty list is a section the run cut); `filings` is the accessions its run used;
    `origins` maps a key to (written_at, written_report_id, checked_rating) for an update."""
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
            " VALUES (?, ?, ?, 1)",
            (report_id, run_id, created_at.isoformat()),
        )
        removed = []
        for key, ids in sections.items():
            body = {
                "key": key,
                "sentences": [{"id": f"{key}-{i}", "text": f"text {i}"} for i in ids],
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
