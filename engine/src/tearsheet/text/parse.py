"""Filing sections and paragraphs (design item 23).

Splits 10-K Items 1, 1A, 3, 7, 7A and 9A, the auditor's report, the 10-Q MD&A and Part II
Item 1A, by edgartools route 1 (Phase 0). MD&A "incorporated by reference" falls back to
Exhibit 13. An empty or missing section is recorded as "not available," never skipped.
Paragraph IDs are `accession#item#pN@parser-version`.

Raising PARSER_VERSION also raises METHOD_CODE_VERSION, because the risk-factor red flag
depends on the text layer.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

from tearsheet.data.sec import auditor_report, decode_filing, split_sections

PARSER_VERSION = 1
TEN_K_SECTIONS = ("Item 1", "Item 1A", "Item 3", "Item 7", "Item 7A", "Item 9A")
TEN_Q_SECTIONS = ("Part I Item 2", "Part II Item 1A")
AUDITOR = "auditor's report"
EXHIBIT_99 = "Exhibit 99.1"
_BY_REFERENCE = re.compile(r"incorporated\s+(herein\s+)?by\s+reference", re.I)
MIN_PARAGRAPH_CHARS = 2


@dataclass(frozen=True)
class Section:
    key: str
    text: str
    source: str = "filing"

    @property
    def available(self) -> bool:
        return bool(self.text.strip())


@dataclass(frozen=True)
class Paragraph:
    id: str
    source_id: str
    section: str
    ordinal: int
    text: str
    marked: bool


def paragraph_id(source_id: str, section: str, ordinal: int) -> str:
    return f"{source_id}#{section.replace(' ', '_')}#p{ordinal}@{PARSER_VERSION}"


def split_paragraphs(
    source_id: str, section: str, text: str, phrases: Iterable[str]
) -> list[Paragraph]:
    """Paragraphs are separated by blank lines (or single lines, when the text has none)."""
    patterns = [re.compile(p, re.I) for p in phrases]
    blocks = (
        re.split(r"\n\s*\n", text.strip()) if "\n\n" in text.strip() else text.strip().split("\n")
    )
    out = []
    for block in blocks:
        cleaned = " ".join(block.split())
        if len(cleaned) < MIN_PARAGRAPH_CHARS:
            continue
        n = len(out) + 1
        out.append(
            Paragraph(
                paragraph_id(source_id, section, n),
                source_id,
                section,
                n,
                cleaned,
                any(p.search(cleaned) for p in patterns),
            )
        )
    return out


CELL, ROW, PROSE_CELL = "\x1f", "\x1e", 300
_A_PAGE = re.compile(r"\d{1,3}")
_A_FIGURE = re.compile(r"\s*\(?\$?\s?[\d.,]*\d\)?\s*%?\s*")


def _set_out(table: str) -> str:
    """A table's text: one paragraph when it holds figures. The top of a page, a list of contents
    or a whole page can be set out in one too, and those stay a paragraph to each line or long
    cell."""
    cells = re.split(f"[{CELL}{ROW}]", table)
    if any(len(c) > PROSE_CELL for c in cells):
        return re.sub(f"[{CELL}{ROW}]", "\n\n", table)
    lines = [[c.strip() for c in row.split(CELL) if c.strip()] for row in table.split(ROW)]
    figures = [[c for c in line if _A_FIGURE.fullmatch(c)] for line in lines]
    # In a list of contents each line has one figure at most, the number of a page.
    contents = all(
        len(f) < 2 and (not f or _A_PAGE.fullmatch(line[-1]))
        for line, f in zip(lines, figures, strict=True)
    )
    return table.replace(CELL, " ").replace(ROW, "\n\n" if contents else " ")


def _plain_text(html: bytes, *, tables: bool = False) -> str:
    """Body text of a simple HTML document (an exhibit), one paragraph per block. With `tables`,
    each table is one paragraph with its cells apart; the passages saved with a report were cut
    without it, a row to a paragraph and its cells run together."""
    from html.parser import HTMLParser

    class Text(HTMLParser):
        BLOCKS = {"p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4", "table"}
        INSIDE = {"td": CELL, "th": CELL, "tr": ROW}  # what a tag stands for in a table

        def __init__(self):
            super().__init__()
            self.parts: list[str] = []
            self.skip = 0
            self.depth = self.opened = 0

        def handle_starttag(self, tag, attrs):
            if tag in ("script", "style"):
                self.skip += 1
            elif tables and tag == "table":
                if not self.depth:
                    self.parts.append("\n\n")
                    self.opened = len(self.parts)
                self.depth += 1
            elif self.depth:
                self.parts.append(self.INSIDE.get(tag, " " if tag in self.BLOCKS else ""))
            elif tag in self.BLOCKS:
                self.parts.append("\n\n")

        def handle_endtag(self, tag):
            if tag in ("script", "style") and self.skip:
                self.skip -= 1
            elif self.depth and tag == "table":
                self.depth -= 1
                if not self.depth:
                    whole = "".join(self.parts[self.opened :])
                    self.parts[self.opened :] = [_set_out(whole), "\n\n"]
            elif self.depth:
                self.parts.append(" " if tag in self.BLOCKS else "")
            elif tag in self.BLOCKS:
                self.parts.append("\n\n")

        def handle_data(self, data):
            if not self.skip:
                self.parts.append(data)

    parser = Text()
    parser.feed(decode_filing(html))
    text = re.sub(f"[{CELL}{ROW}]", " ", "".join(parser.parts))
    return "\n\n".join(" ".join(b.split()) for b in re.split(r"\n\s*\n", text) if b.strip())


def filing_sections(
    html: bytes, form: str, *, exhibit_13: bytes | None = None
) -> dict[str, Section]:
    if form.startswith("8-K"):
        return {EXHIBIT_99: Section(EXHIBIT_99, _plain_text(html))}
    split = split_sections(html, "10-K" if form.startswith("10-K") else "10-Q")
    wanted = TEN_K_SECTIONS if form.startswith("10-K") else TEN_Q_SECTIONS
    sections = {key: Section(key, split.get(key, "")) for key in wanted}
    if form.startswith("10-K"):
        sections[AUDITOR] = Section(AUDITOR, auditor_report(split) or "")
        mdna = sections["Item 7"]
        if exhibit_13 is not None and (
            not mdna.available or (len(mdna.text) < 3000 and _BY_REFERENCE.search(mdna.text))
        ):
            sections["Item 7"] = Section("Item 7", _plain_text(exhibit_13), "Exhibit 13")
    return sections


def exhibit_text(html: bytes) -> str:
    return _plain_text(html, tables=True)
