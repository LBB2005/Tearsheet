"""Which companies each stored filing belongs to (`filing_companies`, migration 0011).

`paragraphs` keeps a filing's text under its accession number and nothing about whose filing it
is. The download log does: every filing's address holds the company's SEC number and the
accession. The form and the filing date come from the stored filing lists.
"""

from __future__ import annotations

import json
import logging
import re
import sqlite3
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from tearsheet.data.sec import filings_from
from tearsheet.rawstore import RawStore

log = logging.getLogger(__name__)

_ADDRESS = re.compile(r"/Archives/edgar/data/(\d+)/(\d{10})(\d{2})(\d{6})/")
INDEX_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{folder}/{accession}-index.htm"
SUBMISSIONS = "https://data.sec.gov/submissions/CIK"


def parts_of(url: str) -> tuple[int, str] | None:
    """The SEC number and the accession in a filing's address."""
    found = _ADDRESS.search(url)
    if found is None:
        return None
    return int(found.group(1)), f"{found.group(2)}-{found.group(3)}-{found.group(4)}"


def index_url(cik: int, accession: str) -> str:
    return INDEX_URL.format(cik=cik, folder=accession.replace("-", ""), accession=accession)


def link(
    conn: sqlite3.Connection,
    *,
    accession: str,
    cik: int,
    form: str | None,
    filed: str | None,
    url: str | None = None,
) -> None:
    """Say that a filing is a company's. A form or date already known is kept when the new row
    has none."""
    conn.execute(
        "INSERT INTO filing_companies (accession, cik, form, filed, url) VALUES (?, ?, ?, ?, ?)"
        " ON CONFLICT (accession, cik) DO UPDATE SET form = COALESCE(excluded.form, form),"
        " filed = COALESCE(excluded.filed, filed)",
        (accession, cik, form, filed, url or index_url(cik, accession)),
    )


def link_docs(conn: sqlite3.Connection, docs: Iterable[Any]) -> None:
    """Link a run's downloaded filings (sources.Doc), each to the company in its address."""
    with conn:
        for doc in docs:
            found = parts_of(doc.url) or parts_of(doc.index_url or "")
            if found is None:
                continue
            link(
                conn,
                accession=doc.accession,
                cik=found[0],
                form=doc.form,
                filed=doc.filed.isoformat() if doc.filed else None,
                url=index_url(found[0], doc.accession),
            )


def missing(conn: sqlite3.Connection) -> set[str]:
    """Stored filings no company is linked to yet. Articles are not filings."""
    return {
        r[0]
        for r in conn.execute(
            "SELECT DISTINCT source_id FROM paragraphs WHERE section != 'article'"
            " AND source_id NOT IN (SELECT accession FROM filing_companies)"
        )
    }


def _forms(conn: sqlite3.Connection, raw_dir: Path, ciks: set[int]) -> dict[str, tuple[str, str]]:
    """Accession -> (form, filing date), from the newest stored filing list of each company and
    the older pages beside it."""
    found: dict[str, tuple[str, str]] = {}
    rows = conn.execute(
        "SELECT request_key, raw_hash FROM fetch_log WHERE provider = 'sec'"
        " AND request_key >= ? AND request_key < ? ORDER BY fetched_at",
        (SUBMISSIONS, SUBMISSIONS + "~"),
    )
    newest: dict[str, str] = {r[0]: r[1] for r in rows}
    for key, raw_hash in newest.items():
        digits = re.match(r"(\d{10})", key[len(SUBMISSIONS) :])
        if digits is None or int(digits.group(1)) not in ciks:
            continue
        try:
            doc = json.loads(RawStore.read(raw_dir, raw_hash))
            for block in (doc.get("filings", {}).get("recent", {}), doc):
                if isinstance(block, dict) and block.get("accessionNumber"):
                    for f in filings_from(block, int(digits.group(1))):
                        found[f.accession] = (f.form, f.filed.isoformat())
        except (OSError, ValueError, KeyError, AttributeError, TypeError):
            log.info("a stored filing list couldn't be read: %s", key)
    return found


def backfill(conn: sqlite3.Connection, raw_dir: Path) -> int:
    """Link every stored filing that has no company yet. Returns how many are left without one."""
    want = missing(conn)
    if not want:
        return 0
    pairs: set[tuple[str, int]] = set()
    for (key,) in conn.execute(
        "SELECT DISTINCT request_key FROM fetch_log WHERE provider = 'sec'"
        " AND request_key LIKE 'https://www.sec.gov/Archives/edgar/data/%'"
    ):
        found = parts_of(key)
        if found is not None and found[1] in want:
            pairs.add((found[1], found[0]))
    forms = _forms(conn, raw_dir, {cik for _, cik in pairs})
    with conn:
        for accession, cik in sorted(pairs):
            form, filed = forms.get(accession, (None, None))
            link(conn, accession=accession, cik=cik, form=form, filed=filed)
    return len(want - {accession for accession, _ in pairs})
