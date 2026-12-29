"""Which company a filing belongs to (chat/filings.py, migration 0011)."""

from __future__ import annotations

import json
from datetime import date
from types import SimpleNamespace

from tearsheet.chat import filings
from tests.chat_data import AAPL, add_passage

URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{folder}/{file}"
A, B = "0000320193-26-000001", "0000019617-26-000044"


def address(cik: int, accession: str, file: str = "doc.htm") -> str:
    return URL.format(cik=cik, folder=accession.replace("-", ""), file=file)


def rows(conn) -> list[tuple]:
    return [
        tuple(r)
        for r in conn.execute(
            "SELECT accession, cik, form, filed FROM filing_companies ORDER BY accession, cik"
        )
    ]


def test_an_address_gives_the_company_and_the_filing():
    assert filings.parts_of(address(AAPL, A)) == (AAPL, A)
    assert filings.parts_of("https://www.sec.gov/cgi-bin/browse-edgar") is None
    assert filings.parts_of(filings.index_url(AAPL, A)) == (AAPL, A)


def test_stored_filings_are_linked_from_the_download_log(database, rawstore):
    conn = database.conn
    add_passage(conn, A, "Item 1", 1, "Words.")
    add_passage(conn, B, "Item 1", 1, "Words.")
    add_passage(conn, "https://news.example/x", "article", 1, "An article, not a filing.")
    add_passage(conn, "0000000001-26-000009", "Item 1", 1, "A filing nobody logged.")
    # B is one report of two companies.
    for cik, accession in ((AAPL, A), (19617, B), (19618, B)):
        rawstore.put(b"<html>", address(cik, accession), "sec", "text/html", "run-1")
    lists = {
        "filings": {
            "recent": {
                "accessionNumber": [A],
                "form": ["10-K"],
                "filingDate": ["2026-10-30"],
                "reportDate": ["2026-09-26"],
                "acceptanceDateTime": ["2026-10-30T16:30:00.000Z"],
                "items": [""],
                "primaryDocument": ["doc.htm"],
            }
        }
    }
    rawstore.put(
        json.dumps(lists).encode(),
        f"https://data.sec.gov/submissions/CIK{AAPL:010d}.json",
        "sec",
        "application/json",
        "run-1",
    )
    raw_dir = next(p for p in database.path.parent.iterdir() if p.name == "raw")
    assert filings.backfill(conn, raw_dir) == 1  # the one nobody logged
    assert rows(conn) == [
        (B, 19617, None, None),
        (B, 19618, None, None),
        (A, AAPL, "10-K", "2026-10-30"),
    ]
    assert filings.missing(conn) == {"0000000001-26-000009"}
    assert filings.backfill(conn, raw_dir) == 1 and len(rows(conn)) == 3


def test_a_new_download_is_linked_and_keeps_what_is_known(database):
    doc = SimpleNamespace(
        accession=A, url=address(AAPL, A), index_url=None, form="10-K", filed=date(2026, 10, 30)
    )
    exhibit = SimpleNamespace(
        accession=A, url=address(AAPL, A, "ex99.htm"), index_url=None, form=None, filed=None
    )
    elsewhere = SimpleNamespace(
        accession="x", url="https://example.com/a", index_url=None, form="8-K", filed=None
    )
    filings.link_docs(database.conn, [doc, exhibit, elsewhere])
    assert rows(database.conn) == [(A, AAPL, "10-K", "2026-10-30")]


def test_a_run_links_its_filings(tmp_path, monkeypatch):
    """The fakes' addresses aren't SEC's, so this checks that the run hands every filing over."""
    from tearsheet import pipeline
    from tests.test_protocol import Harness, run
    from tests.test_server_lookups import _one_report

    given: list[str] = []
    monkeypatch.setattr(
        pipeline, "link_docs", lambda conn, docs: given.extend(d.accession for d in docs)
    )
    h = Harness(tmp_path)

    async def go():
        await _one_report(h)
        stored = filings.missing(h.server.db.conn)
        h.server.close()
        return stored

    stored = run(go())
    assert stored and stored <= set(given)
