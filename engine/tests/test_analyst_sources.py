"""Where analyst ratings come from (data/analyst_sources.py): the `analyst_source` setting, read
each time a source is asked for. Off is the default and asks nothing."""

from __future__ import annotations

import asyncio
from datetime import date

import pytest

from tearsheet.config import Settings
from tearsheet.data.analyst_sources import OFF_LINE, NoSource, analyst_source, chosen
from tearsheet.rawstore import RawStore
from tests.test_analystdb import Service

DAY = date(2026, 11, 6)
OFF_WORDS = "Analyst ratings are off. Choose a source in Settings."


def test_with_nothing_stored_the_source_is_the_one_that_asks_nothing(database):
    settings = Settings(database.conn)
    assert analyst_source(settings) == "off"
    assert isinstance(chosen(settings, Service().client()), NoSource)


def test_off_makes_no_request_and_answers_with_the_off_line(database, tmp_path):
    settings = Settings(database.conn)
    settings.set("analyst_source", "off")
    service = Service()
    source = chosen(settings, service.client())
    store = RawStore(tmp_path, database.conn)
    assert asyncio.run(source.panel("AMD", DAY)) is None
    view = asyncio.run(source.view("AMD", DAY))
    saved = asyncio.run(source.saved_view("AMD", DAY, store, "dig-1"))
    assert view == saved
    assert view["state"] == "off" and view["note"] == OFF_LINE == OFF_WORDS
    assert (view["asof"], view["asof_text"]) == ("2026-11-06", "6 Nov 2026")
    assert view["rebuilt"] is False and view["stale"] == []
    said = {"state", "note", "ticker", "asof", "asof_text", "rebuilt", "stale"}
    assert all(v is None for k, v in view.items() if k not in said)
    assert service.requests == []
    assert database.conn.execute("SELECT COUNT(*) FROM fetch_log").fetchone()[0] == 0


def test_an_off_answer_has_the_same_fields_as_the_helpers(database):
    off = asyncio.run(NoSource().view("AMD", DAY))
    assert set(off) == set(asyncio.run(Service().client().view("AMD", DAY)))


def test_the_helper_is_the_very_client_that_was_handed_in(database):
    settings = Settings(database.conn)
    settings.set("analyst_source", "helper")
    client = Service().client()
    assert chosen(settings, client) is client


def test_the_setting_is_read_each_time_so_a_change_needs_no_restart(database):
    settings, client = Settings(database.conn), Service().client()
    settings.set("analyst_source", "helper")
    assert chosen(settings, client) is client
    settings.set("analyst_source", "off")
    assert isinstance(chosen(settings, client), NoSource)


@pytest.mark.parametrize("stored", ["something-new", "", "HELPER"])
def test_a_stored_value_this_copy_doesnt_know_is_read_as_off(database, stored):
    settings = Settings(database.conn)
    settings.set_internal("analyst_source", stored)
    assert analyst_source(settings) == "off"
    assert isinstance(chosen(settings, Service().client()), NoSource)
