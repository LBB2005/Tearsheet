"""scripts/make_test_log.py, which makes a data folder with a made-up prediction log."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "make_test_log.py"


def script():
    spec = importlib.util.spec_from_file_location("make_test_log", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_it_stops_when_the_folder_exists_and_writes_nothing_there(tmp_path):
    folder = tmp_path / "in-use"
    folder.mkdir()
    (folder / "mine.txt").write_text("keep")
    with pytest.raises(SystemExit) as stopped:
        script().main([str(folder), "--batches", "1", "--companies", "3"])
    assert "already exists" in str(stopped.value)
    assert [p.name for p in folder.iterdir()] == ["mine.txt"]


def test_a_small_log_has_one_left_out_and_no_real_company(tmp_path):
    from tearsheet.data.membership import load_bundled
    from tearsheet.db import open_database
    from tearsheet.grading import log_totals

    folder = tmp_path / "log"
    assert script().main([str(folder), "--batches", "3", "--companies", "6"]) == 0
    newest, middle, oldest = log_totals(folder / "tearsheet.sqlite")["batches"]
    assert [b["left_out"] for b in (newest, middle, oldest)] == [0, 0, 1]
    assert [s["graded"] for s in oldest["spans"]] == [5, 5, 5]
    assert [s["graded"] for s in middle["spans"]] == [6, 6, 0]
    assert [s["graded"] for s in newest["spans"]] == [0, 0, 0]
    assert (oldest["method_code_version"], middle["method_code_version"]) == (4, 5)
    assert (oldest["buys"], oldest["sells"]) == (2, 2)
    db = open_database(folder / "tearsheet.sqlite")
    tickers = {r[0] for r in db.conn.execute("SELECT ticker FROM predictions")}
    db.close()
    real = {t for c in load_bundled().companies() for t in c.tickers}
    assert len(tickers) == 18 and not tickers & real
