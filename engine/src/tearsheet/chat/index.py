"""The search index over filing passages: SQLite's own word search (FTS5), in a file of its own.

It sits beside the database (`ask-index.sqlite`) and holds only the index, never the text, so it
stays out of the database's backups and can be thrown away: it is filled again from the
database, a batch at a time, whenever passages are missing from it. It never writes to the
database.
"""

from __future__ import annotations

import logging
import re
import sqlite3
import threading
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

FILE_NAME = "ask-index.sqlite"
VERSION = 1
BATCH = 20_000
# A heading ("Japan", "Gross Margin") matches a search and says nothing.
SHORTEST = 40
MAX_TERMS = 16
# How many other words may stand between a phrase's own.
WITHIN = 8
# One open at a time: an index that doesn't fit the database is deleted and made again.
_opening = threading.Lock()


@dataclass(frozen=True)
class Hit:
    id: str
    accession: str
    section: str
    ordinal: int
    text: str
    cik: int
    form: str
    filed: str
    url: str


def match_query(terms: Iterable[str]) -> str:
    """The index's query for some words and phrases: any of them, the words of a phrase within a
    few words of each other ("memory costs" finds "costs for memory"). Everything but letters
    and digits is dropped, so no term can hold query syntax."""
    phrases = []
    for term in terms:
        words = re.findall(r"[^\W_]+", term)
        if words:
            quoted = " ".join(f'"{w}"' for w in dict.fromkeys(words[:6]))
            phrase = f"NEAR({quoted}, {WITHIN})" if " " in quoted else quoted
            if phrase not in phrases:
                phrases.append(phrase)
    return " OR ".join(phrases[:MAX_TERMS])


class SearchIndex:
    """One connection to the index, with the database attached read-only. Made and used on one
    thread at a time."""

    def __init__(self, db_path: Path, path: Path | None = None):
        self.db_path = db_path
        self.path = path or db_path.with_name(FILE_NAME)
        with _opening:
            self.conn = self._open()

    def _connect(self) -> sqlite3.Connection:
        uri = self.path.resolve().as_uri()
        conn = sqlite3.connect(uri, uri=True, check_same_thread=False)
        try:
            conn.row_factory = sqlite3.Row
            conn.execute("ATTACH ? AS d", (f"{self.db_path.resolve().as_uri()}?mode=ro",))
            # Reading never waits for a writer, so an index that is there is opened without
            # writing to it: the background job may be filling it for a while.
            if not self._made(conn):
                conn.execute("PRAGMA journal_mode = WAL")
                conn.executescript(
                    "BEGIN IMMEDIATE;"
                    "CREATE TABLE IF NOT EXISTS state (id INTEGER PRIMARY KEY CHECK (id = 1),"
                    " version INTEGER NOT NULL, upto INTEGER NOT NULL, upto_id TEXT);"
                    "CREATE VIRTUAL TABLE IF NOT EXISTS passages USING fts5("
                    "text, content='', tokenize='porter unicode61');"
                    f"INSERT OR IGNORE INTO state VALUES (1, {VERSION}, 0, NULL);"
                    "COMMIT;"
                )
            self._mode()
        except BaseException:
            conn.close()
            raise
        return conn

    @staticmethod
    def _made(conn: sqlite3.Connection) -> bool:
        tables = {
            r[0]
            for r in conn.execute(
                "SELECT name FROM main.sqlite_master WHERE name IN ('state', 'passages')"
            )
        }
        return len(tables) == 2 and conn.execute("SELECT 1 FROM main.state").fetchone() is not None

    def _mode(self) -> None:
        self.path.chmod(0o600)

    def _open(self) -> sqlite3.Connection:
        try:
            conn = self._connect()
            if self._fits(conn):
                return conn
            conn.close()
        except sqlite3.OperationalError:
            # Busy, or the disk refused: the file itself may be fine, and another connection may
            # be using it, so it is never deleted for this.
            raise
        except sqlite3.DatabaseError:
            log.warning("the search index couldn't be read; it is made again")
        self._remove()
        return self._connect()

    def _remove(self) -> None:
        for suffix in ("", "-wal", "-shm"):
            self.path.with_name(self.path.name + suffix).unlink(missing_ok=True)

    @staticmethod
    def _fits(conn: sqlite3.Connection) -> bool:
        """Whether the index was made from this database: the last passage it holds is still the
        same one. After a restored backup it isn't, and the index is made again."""
        row = conn.execute("SELECT version, upto, upto_id FROM state").fetchone()
        if row["version"] != VERSION:
            return False
        if row["upto"] == 0:
            return True
        there = conn.execute(
            "SELECT id FROM d.paragraphs WHERE rowid = ?", (row["upto"],)
        ).fetchone()
        return there is not None and there["id"] == row["upto_id"]

    def close(self) -> None:
        self.conn.close()

    # --- filling ----------------------------------------------------------------------------

    def fill_some(self, batch: int = BATCH) -> bool:
        """Add the next batch. False when every stored passage is in the index."""
        with self.conn:
            # Taken before reading where it got to: the background job and a question's own
            # catch-up may both be here.
            self.conn.execute("BEGIN IMMEDIATE")
            upto = self.conn.execute("SELECT upto FROM state").fetchone()[0]
            last = self.conn.execute(
                "SELECT MAX(rowid) FROM (SELECT rowid FROM d.paragraphs WHERE rowid > ?"
                " ORDER BY rowid LIMIT ?)",
                (upto, batch),
            ).fetchone()[0]
            if last is None:
                return False
            self.conn.execute(
                "INSERT INTO passages (rowid, text) SELECT rowid, text FROM d.paragraphs"
                " WHERE rowid > ? AND rowid <= ? AND section != 'article' AND marked = 0"
                " AND length(text) >= ?",
                (upto, last, SHORTEST),
            )
            self.conn.execute(
                "UPDATE state SET upto = ?, upto_id ="
                " (SELECT id FROM d.paragraphs WHERE rowid = ?)",
                (last, last),
            )
        return True

    def fill(self) -> None:
        while self.fill_some():
            pass

    def catch_up(self, most: int = 3 * BATCH) -> None:
        """Add what was stored since the last fill, when that is a moment's work; the whole
        index is the background job's."""
        upto = self.conn.execute("SELECT upto FROM state").fetchone()[0]
        newest = self.conn.execute("SELECT MAX(rowid) FROM d.paragraphs").fetchone()[0] or 0
        if newest - upto <= most:
            try:
                self.fill()
            except sqlite3.OperationalError as exc:  # the background job holds it
                log.info("the search index is busy: %s", exc)

    def ready(self) -> bool:
        """Whether every stored passage can be found."""
        upto = self.conn.execute("SELECT upto FROM state").fetchone()[0]
        newest = self.conn.execute("SELECT MAX(rowid) FROM d.paragraphs").fetchone()[0]
        return (newest or 0) <= upto

    # --- searching --------------------------------------------------------------------------

    @staticmethod
    def _where(
        ciks: Sequence[int] | None,
        forms: Sequence[str] | None,
        sections: Sequence[str] | None,
        since: str | None,
        until: str | None,
    ) -> tuple[str, list]:
        """The filter on `filing_companies` (f) and `paragraphs` (p)."""
        sql, args = "", []
        for column, values in (("f.cik", ciks), ("f.form", forms), ("p.section", sections)):
            if values is not None:
                sql += f" AND {column} IN ({', '.join('?' for _ in values)})"
                args += list(values)
        if since:
            sql += " AND f.filed >= ?"
            args.append(since)
        if until:
            sql += " AND f.filed <= ?"
            args.append(until)
        return sql, args

    def search(
        self,
        terms: Iterable[str],
        *,
        ciks: Sequence[int] | None = None,
        forms: Sequence[str] | None = None,
        sections: Sequence[str] | None = None,
        since: str | None = None,
        until: str | None = None,
        limit: int = 12,
        per_company: int | None = None,
    ) -> list[Hit]:
        """The best passages, best first. The same words in two filings (a risk repeated each
        quarter) count once, from the newer filing."""
        query = match_query(terms)
        if not query or (ciks is not None and not ciks):
            return []
        where, args = self._where(ciks, forms, sections, since, until)
        rows = self.conn.execute(
            "SELECT p.id, p.source_id, p.section, p.ordinal, p.text, f.cik, f.form, f.filed, f.url"
            " FROM passages JOIN d.paragraphs p ON p.rowid = passages.rowid"
            " JOIN d.filing_companies f ON f.accession = p.source_id"
            f" WHERE passages MATCH ?{where}"
            " ORDER BY bm25(passages), f.filed DESC, p.id LIMIT ?",
            (query, *args, max(200, limit * 12)),
        ).fetchall()
        best: dict[tuple[int, str], int] = {}
        kept: list[Hit] = []
        for r in rows:
            hit = Hit(
                r["id"],
                r["source_id"],
                r["section"],
                r["ordinal"],
                r["text"],
                r["cik"],
                r["form"] or "",
                r["filed"] or "",
                r["url"],
            )
            same = (hit.cik, " ".join(hit.text.split()).casefold()[:400])
            at = best.get(same)
            if at is None:
                best[same] = len(kept)
                kept.append(hit)
            elif hit.filed > kept[at].filed:
                kept[at] = hit
        out, seen, count = [], set(), {}
        for hit in kept:
            if hit.id in seen:  # one filing of two companies
                continue
            if per_company is not None and count.get(hit.cik, 0) >= per_company:
                continue
            seen.add(hit.id)
            count[hit.cik] = count.get(hit.cik, 0) + 1
            out.append(hit)
            if len(out) == limit:
                break
        return out

    def searched(
        self,
        *,
        ciks: Sequence[int] | None = None,
        forms: Sequence[str] | None = None,
        since: str | None = None,
        until: str | None = None,
    ) -> tuple[int, set[int]]:
        """How many filings such a search looks through, and the SEC numbers they are under."""
        where, args = self._where(ciks, forms, None, since, until)
        found = self.conn.execute(
            f"SELECT f.accession, f.cik FROM d.filing_companies f WHERE 1 = 1{where}", args
        ).fetchall()
        return len({r[0] for r in found}), {r[1] for r in found}

    def before(self, hit: Hit, count: int = 3) -> list[str]:
        """The passages just before one, nearest first: a table's lead-in and its unit."""
        return [
            r[0]
            for r in self.conn.execute(
                "SELECT text FROM d.paragraphs WHERE source_id = ? AND section = ?"
                " AND ordinal < ? AND ordinal >= ? AND marked = 0 ORDER BY ordinal DESC",
                (hit.accession, hit.section, hit.ordinal, hit.ordinal - count),
            )
        ]

    def after(self, hit: Hit, count: int) -> list[tuple[str, str]]:
        """The passages just after one, nearest first: what a heading or a lead-in opens."""
        return [
            (r[0], r[1])
            for r in self.conn.execute(
                "SELECT id, text FROM d.paragraphs WHERE source_id = ? AND section = ?"
                " AND ordinal > ? AND ordinal <= ? AND marked = 0 ORDER BY ordinal",
                (hit.accession, hit.section, hit.ordinal, hit.ordinal + count),
            )
        ]
