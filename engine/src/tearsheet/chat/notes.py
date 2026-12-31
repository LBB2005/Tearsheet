"""The notes to a company's accounts, read from the whole filing kept when it was downloaded.

A report saves a filing's main parts as passages, and not these notes: they are long, and hardly a
report needs them. A question often does. Sales by country, which brands were written down and what
is owed when are set out there and nowhere else. Nothing is downloaded and nothing is saved: the
stored file is read when it is asked about, and kept in memory for the next question."""

from __future__ import annotations

import logging
import re
import sqlite3
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from tearsheet.chat.index import SHORTEST, Hit, match_query
from tearsheet.data.sec import split_sections
from tearsheet.rawstore import RawStore
from tearsheet.text.parse import exhibit_text, split_paragraphs

log = logging.getLogger(__name__)

SECTION = "notes to the accounts"
# Where the accounts are, by the kind of report. Some 10-Ks have them at the end, in Item 15.
PARTS = {"10-K": ("Item 8", "Item 15"), "10-Q": ("Part I Item 1",)}
ENOUGH = 40_000  # characters: less is a line that says the accounts are somewhere else
KEPT = 6  # filings held in memory

_NOTES = re.compile(r"^\s*(?:condensed\s+)?notes\s+to\s+(?:the\s+)?(?:\w+\s+){0,3}statements", re.I)
_UNIT = re.compile(
    r"\(?(?:u\.?s\.?\s+)?(?:dollars|amounts|\$)?\s*in\s+(millions|thousands)\b", re.I
)


@dataclass(frozen=True)
class Accounts:
    """One filing's accounts and the notes to them, a paragraph at a time."""

    accession: str
    form: str
    filed: str
    url: str
    texts: tuple[str, ...]
    unit: str | None  # "(In millions)" when the whole of it uses one


@lru_cache(maxsize=KEPT)
def _read(raw_dir: Path, raw_hash: str, form: str) -> tuple[tuple[str, ...], str | None]:
    html = RawStore.read(raw_dir, raw_hash)
    sections = split_sections(html, form)
    text = max((sections.get(p, "") for p in PARTS[form]), key=len)
    if form == "10-K" and len(text) < ENOUGH:
        text = _at_the_end(exhibit_text(html))
    texts = tuple(p.text for p in split_paragraphs("", SECTION, text, ()))
    units = Counter(m.group(1).lower() for t in texts for m in _UNIT.finditer(t))
    unit = f"(In {next(iter(units))})" if len(units) == 1 else None
    return texts, unit


def _at_the_end(text: str) -> str:
    """The notes of a filing that has them after everything else, on pages of their own."""
    blocks = re.split(r"\n\s*\n", text)
    starts = [n for n, b in enumerate(blocks) if len(b) < 160 and _NOTES.match(" ".join(b.split()))]
    late = [n for n in starts if n > len(blocks) // 3]
    return "\n\n".join(blocks[late[0] :]) if late else ""


def newest(
    conn: sqlite3.Connection,
    raw_dir: Path,
    numbers: Sequence[int],
    *,
    forms: Iterable[str] = ("10-K",),
) -> list[Accounts]:
    """The accounts in the newest filing of each kind, the newest filing first. A quarter's are
    left out when the yearly report is newer."""
    marks, out = ", ".join("?" * len(numbers)), []
    for form in forms:
        row = conn.execute(
            f"SELECT accession, filed, url FROM filing_companies WHERE cik IN ({marks})"
            " AND form = ? AND filed IS NOT NULL ORDER BY filed DESC LIMIT 1",
            (*numbers, form),
        ).fetchone()
        if row is None:
            continue
        folder = row["accession"].replace("-", "")
        kept = conn.execute(
            "SELECT raw_hash FROM fetch_log WHERE request_key LIKE ? AND request_key NOT LIKE"
            " '%-index.htm%' ORDER BY fetched_at LIMIT 1",
            (f"https://www.sec.gov/Archives/edgar/data/%/{folder}/%.htm",),
        ).fetchone()
        if kept is None:
            continue
        try:
            texts, unit = _read(raw_dir, kept["raw_hash"], form)
        except Exception as exc:  # noqa: BLE001 - the saved passages can still answer
            log.warning("the notes in %s couldn't be read: %s", row["accession"], exc)
            continue
        if texts:
            out.append(Accounts(row["accession"], form, row["filed"], row["url"], texts, unit))
    out.sort(key=lambda a: a.filed, reverse=True)
    return out if not out or out[0].form == "10-Q" else out[:1]


HEADING_CHARS = 90
_HEADING_ENDS = re.compile(r"[.!?;,:][”\"')\]]*$")


def _headings(texts: Sequence[str]) -> dict[int, str]:
    """The short lines that open a part of the notes. One said again and again is the top or the
    foot of a page, and one with a figure in it is a table's."""
    often = Counter(texts)
    return {
        n: t
        for n, t in enumerate(texts)
        if len(t) <= HEADING_CHARS
        and often[t] < 3
        and re.search(r"[A-Za-z]{4}", t)
        and not re.search(r"\d{3}|[$%|]", t)
        and not _HEADING_ENDS.search(t.strip())
    }


def _under(texts: Sequence[str], terms: Iterable[str]) -> list[int]:
    """Where the words under a heading that names one of these terms are. They are about it, and
    often don't say it again ("Matters concerning talc", then "the settlement needs 95%...")."""
    asked = [
        {
            w.rstrip("s")
            for w in re.findall(r"[a-z][a-z-]{3,}", t.casefold())
            if w not in _EVERYWHERE
        }
        for t in terms
    ]
    headings, out = _headings(texts), []
    for n, heading in headings.items():
        words = {w.rstrip("s") for w in re.findall(r"[a-z][a-z-]{3,}", heading.casefold())}
        if not any(stems and stems <= words for stems in asked):
            continue
        for at in range(n + 1, len(texts)):
            if at in headings:
                break
            if len(texts[at]) >= SHORTEST and at not in out:
                out.append(at)
    return out


# In so many headings that one with it says nothing about what is under it.
_EVERYWHERE = frozenset(
    "note notes other company companies information statement statements financial consolidated"
    " condensed total summary general related matters income loss losses revenue sales cost costs"
    " expense expenses value assets liabilities results quarter year years".split()
)


def search(held: Sequence[Accounts], cik: int, terms: Iterable[str], limit: int) -> list[Hit]:
    """The notes that use these words, best first, ranked as the saved passages are, after what
    stands under a heading that names one of them in the newest filing."""
    terms = list(terms)
    query = match_query(terms)
    if not query or not held:
        return []
    found = sqlite3.connect(":memory:")
    try:
        found.execute("CREATE VIRTUAL TABLE n USING fts5(text, tokenize='porter unicode61')")
        rows = [(a, n, t) for a in held for n, t in enumerate(a.texts, 1) if len(t) >= SHORTEST]
        found.executemany(
            "INSERT INTO n (rowid, text) VALUES (?, ?)", [(i, r[2]) for i, r in enumerate(rows, 1)]
        )
        best = [
            rows[r[0] - 1]
            for r in found.execute(
                "SELECT rowid FROM n WHERE n MATCH ? ORDER BY bm25(n), rowid LIMIT ?",
                (query, limit),
            )
        ]
    finally:
        found.close()
    first = [(held[0], n + 1, held[0].texts[n]) for n in _under(held[0].texts, terms)][:limit]
    best = [*first, *(b for b in best if b not in first)][: limit + max(1, limit // 2)]
    return [
        Hit(f"{a.accession}#notes#p{n}", a.accession, SECTION, n, t, cik, a.form, a.filed, a.url)
        for a, n, t in best
    ]
