"""In depth only: today's newest filings for the companies asked about, from SEC, through the
engine's one client and its shared limit. A filing already stored is not downloaded again."""

from __future__ import annotations

import asyncio
import logging
import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from tearsheet.chat.filings import link_docs
from tearsheet.chat.names import Names

log = logging.getLogger(__name__)

MOST = 25
AT_ONCE = 4


@dataclass
class Downloaded:
    new: int = 0  # filings that weren't stored before
    failed: list[int] = field(default_factory=list)
    checked: int = 0


async def fetch(
    conn: sqlite3.Connection,
    live: Any,
    ciks: Sequence[int],
    names: Names,
    phrases: Sequence[str],
    *,
    today: date,
    progress: Callable[[int, int], None] = lambda done, of: None,
) -> Downloaded:
    """Read each company's filing list and store the text of any new filing. A company whose
    filings can't be read is named, never passed over in silence."""
    out, wanted, slots = Downloaded(), list(ciks)[:MOST], asyncio.Semaphore(AT_ONCE)
    done = 0

    async def one(cik: int) -> None:
        nonlocal done
        async with slots:
            try:
                older = names.predecessors.get(cik, ())
                docs = await live.filing_documents(
                    cik, today=today, **({"predecessors": older} if older else {})
                )
                stored: dict[str, set[str]] = {}
                for r in conn.execute(
                    "SELECT DISTINCT source_id, section FROM paragraphs WHERE source_id IN"
                    f" ({', '.join('?' for _ in docs) or 'NULL'})",
                    [d.accession for d in docs],
                ):
                    stored.setdefault(r[0], set()).add(r[1])
                rows = await asyncio.to_thread(_paragraphs, docs, stored, list(phrases))
                with conn:
                    conn.executemany(
                        "INSERT OR IGNORE INTO paragraphs (id, source_id, section, ordinal, text,"
                        " parser_version, marked) VALUES (?, ?, ?, ?, ?, ?, ?)",
                        rows,
                    )
                link_docs(conn, docs)
                out.new += len({r[1] for r in rows} - set(stored))
                out.checked += 1
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - named in the answer, logged here
                log.warning("reading the filings of CIK %s failed: %s", cik, exc)
                out.failed.append(cik)
            done += 1
            progress(done, len(wanted))

    progress(0, len(wanted))
    await asyncio.gather(*(one(c) for c in wanted))
    return out


def _paragraphs(
    docs: Sequence[Any], stored: dict[str, set[str]], phrases: Sequence[str]
) -> list[tuple]:
    """The rows to add. A company read only as someone's peer has just its 10-K's Item 7 stored,
    so such a filing is read again for the rest."""
    from tearsheet.text.parse import filing_sections, split_paragraphs

    rows = []
    for doc in docs:
        if stored.get(doc.accession, set()) - {"Item 7"}:
            continue
        for key, section in filing_sections(doc.body, doc.form, exhibit_13=doc.exhibit_13).items():
            if not section.available:
                continue
            for p in split_paragraphs(doc.accession, key, section.text, phrases):
                version = int(p.id.rsplit("@", 1)[1])
                rows.append(
                    (p.id, p.source_id, p.section, p.ordinal, p.text, version, int(p.marked))
                )
    return rows
