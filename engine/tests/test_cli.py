"""The Phase 0 terminal commands (design item 12)."""

from __future__ import annotations

from pathlib import Path

import pytest

from tearsheet import cli, config
from tearsheet.db import open_database


@pytest.mark.parametrize(
    "argv",
    [
        ["--data-dir", "/x", "set-setting", "primary_tool", "claude"],
        ["set-setting", "--data-dir", "/x", "primary_tool", "claude"],
        ["--data-dir", "/x", "lockdown-check"],
        ["lockdown-check", "--data-dir", "/x", "--short"],
    ],
)
def test_data_dir_works_before_or_after_the_command(argv):
    assert cli.build_parser().parse_args(argv).data_dir == "/x"


def test_data_dir_falls_back_to_the_default(tmp_path, monkeypatch):
    args = cli.build_parser().parse_args(["lockdown-check"])
    assert getattr(args, "data_dir", None) is None
    assert config.resolve_data_dir(None) == config.DEFAULT_DATA_DIR
    monkeypatch.setenv(config.DATA_DIR_ENV, str(tmp_path / "env-dir"))
    assert config.resolve_data_dir(None) == tmp_path / "env-dir"
    assert config.resolve_data_dir(str(tmp_path / "flag")) == tmp_path / "flag"


def test_set_setting_checks_and_stores_the_value(tmp_path, capsys):
    data = tmp_path / "data"
    assert (
        cli.main(["--data-dir", str(data), "set-setting", "sec_contact_email", "liam@example.com"])
        == 0
    )
    assert "Set sec_contact_email" in capsys.readouterr().out
    assert (
        cli.main(["--data-dir", str(data), "set-setting", "sec_contact_email", "not-an-email"]) == 2
    )
    assert "email" in capsys.readouterr().err
    db = open_database(data / "tearsheet.sqlite")
    assert config.Settings(db.conn).get("sec_contact_email") == "liam@example.com"
    db.close()


def test_set_setting_takes_the_analyst_source(tmp_path, capsys):
    data = tmp_path / "data"
    assert cli.main(["--data-dir", str(data), "set-setting", "analyst_source", "helper"]) == 0
    assert cli.main(["--data-dir", str(data), "set-setting", "analyst_source", "someone"]) == 2
    assert "helper" in capsys.readouterr().err
    db = open_database(data / "tearsheet.sqlite")
    assert config.Settings(db.conn).get("analyst_source") == "helper"
    db.close()


def test_set_setting_takes_massive_and_clears_its_wait(tmp_path, capsys):
    data = tmp_path / "data"
    db = open_database(config.Paths(data).ensure().db)
    config.Settings(db.conn).set_internal("analyst_wait_until", "2026-12-30")
    db.close()
    assert cli.main(["--data-dir", str(data), "set-setting", "analyst_source", "massive"]) == 0
    assert "Set analyst_source to massive." in capsys.readouterr().out
    db = open_database(config.Paths(data).db)
    settings = config.Settings(db.conn)
    assert settings.get("analyst_source") == "massive"
    assert not settings.get("analyst_wait_until")
    db.close()


def test_set_key_reads_a_hidden_prompt_and_never_prints_the_key(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(cli.getpass, "getpass", lambda prompt: "  massive-secret-123  ")
    assert cli.main(["--data-dir", str(tmp_path), "set-key", "massive"]) == 0
    out = capsys.readouterr()
    assert "massive-secret-123" not in out.out + out.err
    assert config.get_key("massive") == "massive-secret-123"


def test_set_key_with_nothing_entered_saves_nothing(monkeypatch, tmp_path):
    monkeypatch.setattr(cli.getpass, "getpass", lambda prompt: "")
    assert cli.main(["--data-dir", str(tmp_path), "set-key", "fred"]) == 1
    assert config.get_key("fred") is None


def test_lockdown_check_without_codex_explains(tmp_path, capsys):
    assert cli.main(["--data-dir", str(tmp_path), "lockdown-check", "--tool", "codex"]) == 2
    err = capsys.readouterr().err
    assert "Codex wasn't found" in err and "codex login" in err


def test_lockdown_check_without_claude_code_explains(tmp_path, capsys):
    assert cli.main(["--data-dir", str(tmp_path), "lockdown-check", "--tool", "claude"]) == 2
    assert "wasn't found" in capsys.readouterr().err


def test_commands_refuse_a_newer_database(tmp_path, capsys):
    import sqlite3

    data = tmp_path / "data"
    open_database(data / "tearsheet.sqlite").close()
    raw = sqlite3.connect(data / "tearsheet.sqlite")
    raw.execute("PRAGMA user_version = 999")
    raw.close()
    assert cli.main(["--data-dir", str(data), "set-setting", "primary_tool", "claude"]) == 2
    assert "newer Tearsheet" in capsys.readouterr().err


def test_never_touches_the_real_default_folder(tmp_path):
    assert str(config.DEFAULT_DATA_DIR).startswith(str(tmp_path))
    assert not Path.home().joinpath(".tearsheet-canary").exists()


def test_run_offline_with_no_ai(monkeypatch, tmp_path, capsys):
    from tearsheet import pipeline
    from tearsheet.pipeline import RunResult

    seen = {}

    async def fake_run(self, query):
        seen["query"], seen["ai"], seen["data"] = query, self.ai, type(self.data).__name__
        return RunResult(
            self.run_id, "rep-1", "done_incomplete", tmp_path / "r.html", "Hold", ["a note"]
        )

    monkeypatch.setattr(pipeline.Run, "run", fake_run)
    code = cli.main(
        ["--data-dir", str(tmp_path / "d"), "run", "AAPL", "--no-ai", "--stored", str(tmp_path)]
    )
    out = capsys.readouterr().out
    assert code == 0
    assert seen == {"query": "AAPL", "ai": None, "data": "StoredData"}
    assert "Rating: Hold" in out and "a note" in out and "r.html" in out


def _update_setup(monkeypatch, tmp_path, *, base=True):
    """A data folder holding one full base report on the fake company (written a day before the
    update, from Base data and the fake AI tool), with the clock and StoredData faked so the
    update reads the same data at the same moment, offline."""
    from tearsheet import pipeline, sources
    from tests.test_pipeline import NOW
    from tests.test_section_refresh import Base, run_base

    monkeypatch.setattr(pipeline, "_now", lambda: NOW)
    monkeypatch.setattr(sources, "StoredData", lambda *args, **kwargs: Base())
    folder = tmp_path / "data"
    database = open_database(config.Paths(folder).ensure().db)
    try:
        if base:
            run_base(database, tmp_path, age_days=1)
    finally:
        database.close()
    return folder


def _update_argv(folder, tmp_path, *extra):
    return [
        "--data-dir",
        str(folder),
        "run",
        "T0",
        "--full",
        "--update",
        "--no-ai",
        "--stored",
        str(tmp_path),
        *extra,
    ]


def test_run_update_with_stored_data_and_no_ai_carries_every_section(monkeypatch, tmp_path, capsys):
    folder = _update_setup(monkeypatch, tmp_path)
    assert cli.main(_update_argv(folder, tmp_path)) == 0
    assert "Update of T0 (full method)" in capsys.readouterr().out
    database = open_database(config.Paths(folder).db)
    try:
        conn = database.conn
        [report_id] = [
            r[0]
            for r in conn.execute(
                "SELECT r.report_id FROM reports r JOIN runs u ON u.run_id = r.run_id"
                " WHERE u.updates_report_id IS NOT NULL"
            )
        ]
        origins = dict(
            conn.execute(
                "SELECT key, status FROM section_origins WHERE report_id = ?", (report_id,)
            ).fetchall()
        )
        assert set(origins) == {"business", "risks", "results", "news", "trends", "watch"}
        # Nothing was out of date (same filings, a day old, current prompts), so no section was
        # rewritten and none fell back to old text: all six are carried.
        assert set(origins.values()) == {"carried"}
        assert conn.execute("SELECT COUNT(*) FROM predictions").fetchone()[0] == 0
    finally:
        database.close()


def test_run_update_refuses_without_full(monkeypatch, tmp_path, capsys):
    folder = _update_setup(monkeypatch, tmp_path)
    argv = [a for a in _update_argv(folder, tmp_path) if a != "--full"]
    assert cli.main(argv) == 2
    assert "--update needs --full" in capsys.readouterr().err


def test_run_update_refuses_a_company_with_no_report(monkeypatch, tmp_path, capsys):
    folder = _update_setup(monkeypatch, tmp_path, base=False)
    assert cli.main(_update_argv(folder, tmp_path)) == 2
    assert "T0 has no report to update." in capsys.readouterr().err


def test_run_update_refuses_an_unknown_section(monkeypatch, tmp_path, capsys):
    folder = _update_setup(monkeypatch, tmp_path)
    assert cli.main(_update_argv(folder, tmp_path, "--sections", "risks,gossip")) == 2
    err = capsys.readouterr().err
    assert "gossip" in err and "business, risks, results, news, trends, watch" in err


def test_run_sections_needs_update(monkeypatch, tmp_path, capsys):
    folder = _update_setup(monkeypatch, tmp_path)
    argv = [a for a in _update_argv(folder, tmp_path) if a != "--update"]
    assert cli.main([*argv, "--sections", "risks"]) == 2
    assert "--sections needs --update" in capsys.readouterr().err


def test_run_update_sections_make_a_ticked_plan(monkeypatch, tmp_path):
    from tearsheet.ai.schemas import SectionKey

    assert cli.update_plan("").ticked == frozenset()
    assert cli.update_plan(None).ticked is None
    assert cli.update_plan("risks, news").ticked == {SectionKey.RISKS, SectionKey.NEWS}


def test_news_sites_with_nothing_read_yet(tmp_path, capsys):
    assert cli.main(["--data-dir", str(tmp_path), "news-sites"]) == 0
    assert "No articles have been read or skipped yet." in capsys.readouterr().out


def test_prices_status_says_how_many_have_the_window(tmp_path, capsys):
    from tearsheet.cli import main

    assert main(["--data-dir", str(tmp_path / "d"), "prices", "status"]) == 0
    out = capsys.readouterr().out
    assert "of " in out and "have 14 months of prices" in out
    assert "hasn't finished" in out


def test_prices_backfill_needs_a_massive_key(tmp_path, capsys):
    from tearsheet.cli import main

    assert main(["--data-dir", str(tmp_path / "d"), "prices", "backfill"]) == 1
    assert "No Massive key" in capsys.readouterr().out


def test_grade_prints_the_label_and_each_batch(tmp_path, monkeypatch, capsys):
    from tearsheet import grading
    from tests.test_grading import log_batch

    data = tmp_path / "data"
    db = open_database(data / "tearsheet.sqlite")
    log_batch(db)
    db.close()

    async def nothing_new(*args, **kwargs):
        return {"graded": 3}

    monkeypatch.setattr(grading, "grade_job", nothing_new)
    assert cli.main(["--data-dir", str(data), "grade"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[:4] == [
        "Graded 3 new horizons.",
        "Cannot tell yet. No failure so far, and no two batches that started at least six months apart have both passed.",
        "This log grades the companies you chose to look up, not the method as a whole.",
        "Method version 5, January to June 2025, started 2025-01-06: Passes. Passed both tests.",
    ]
    assert lines[4:6] == ["  3 months: None graded yet.", "  6 months: None graded yet."]
    [twelve] = lines[6:]
    assert twelve.startswith(
        "  12 months: 90 graded; hit rate 100% (95% margin 96%-100%); random ratings "
    )
    assert "; always Hold 33%; Buys minus Sells +20.0 points (" in twelve
    assert twelve.endswith("; gap to the fund: Buys +5.0, Sells -5.0; price in the range n/a")


def test_grade_prints_the_note_of_a_batch_from_before_the_split_fixes(
    tmp_path, monkeypatch, capsys
):
    from tearsheet import grading
    from tests.test_grading import log_prediction

    data = tmp_path / "data"
    db = open_database(data / "tearsheet.sqlite")
    log_prediction(db, "a", 1, "2026-12-08T15:00:00+00:00", version=4)
    db.close()

    async def nothing_new(*args, **kwargs):
        return {"graded": 0}

    monkeypatch.setattr(grading, "grade_job", nothing_new)
    assert cli.main(["--data-dir", str(data), "grade"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[3:5] == [
        "Method version 4, July to December 2026, started 2026-12-08: Pending. Waiting for 1 of 1 12-month grades.",
        "  Made before two split bugs were fixed in method version 5.",
    ]
