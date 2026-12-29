"""In depth's downloads (chat/download.py), with a stand-in for SEC."""

from __future__ import annotations

import asyncio
from datetime import date

from tearsheet.chat.download import MOST, fetch
from tearsheet.chat.names import Names
from tearsheet.sources import Doc
from tests.chat_data import AAPL, OLD_XOM, XOM, add_passage, seed

ACCESSION = "0000320193-26-000001"


def ten_k() -> Doc:
    item = "<p>Item {}. {}</p><p>{}</p>"
    body = "".join(
        item.format(n, title, words * 12)
        for n, title, words in (
            ("1", "Business", "The company sells phones in many countries. "),
            ("1A", "Risk Factors", "Tariffs could raise what the company pays for parts. "),
            ("7", "Management’s Discussion and Analysis", "Net sales rose on phones. "),
        )
    )
    return Doc("10-K", "10-K", ACCESSION, "https://www.sec.gov/k",
               "https://www.sec.gov/Archives/edgar/data/320193/000032019326000001/i.htm",
               date(2026, 10, 30), f"<html><body>{body}</body></html>".encode())  # fmt: skip


class Live:
    def __init__(self, docs=()):
        self.docs, self.asked = list(docs), []

    async def filing_documents(self, cik, *, today, **more):
        self.asked.append((cik, more))
        return self.docs


def go(database, live, ciks, **more):
    names = Names(database.conn)
    return asyncio.run(fetch(database.conn, live, ciks, names, [], today=date(2026, 11, 9), **more))


def sections(database):
    rows = database.conn.execute(
        "SELECT DISTINCT section FROM paragraphs WHERE source_id = ?", (ACCESSION,)
    )
    return {r[0] for r in rows}


def test_a_stored_filing_is_not_read_again(database):
    seed(database.conn)
    before = database.conn.execute("SELECT COUNT(*) FROM paragraphs").fetchone()[0]
    got = go(database, Live([ten_k()]), [AAPL])
    assert (got.new, got.checked, got.failed) == (0, 1, [])
    assert database.conn.execute("SELECT COUNT(*) FROM paragraphs").fetchone()[0] == before


def test_a_filing_read_only_as_a_peer_gets_its_other_parts(database):
    add_passage(database.conn, ACCESSION, "Item 7", 1, "Net sales rose on phones.")
    got = go(database, Live([ten_k()]), [AAPL])
    assert got.checked == 1 and "Item 1A" in sections(database)
    linked = database.conn.execute("SELECT cik, form FROM filing_companies").fetchall()
    assert [tuple(r) for r in linked] == [(AAPL, "10-K")]


def test_old_numbers_are_asked_too_and_the_count_is_capped(database):
    live, seen = Live(), []
    go(database, live, [XOM, *range(1, 60)], progress=lambda done, of: seen.append((done, of)))
    assert len(live.asked) == MOST and seen[-1] == (MOST, MOST)
    assert (XOM, {"predecessors": (OLD_XOM,)}) in live.asked
