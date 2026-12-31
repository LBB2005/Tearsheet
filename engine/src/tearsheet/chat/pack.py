"""Everything one question's lookups found: the sources the AI may cite, the figures it may point
at, and the charts, tables and filing pages it may place. All of it is made by code."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from tearsheet.chat.figures import tag
from tearsheet.chat.private import blanked
from tearsheet.render import PlaceholderValue, format_value

# A long passage is cut at a sentence's end, so a dozen fit in one call.
PASSAGE_CHARS = 1800


def shorten(text: str, limit: int = PASSAGE_CHARS) -> str:
    if len(text) <= limit:
        return text
    cut = text[:limit]
    end = max(cut.rfind(". "), cut.rfind("; "))
    return cut[: end + 1] if end > limit // 2 else cut[: cut.rfind(" ")]


def joined(names: Sequence[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


@dataclass
class Line:
    """One line of an answer (protocol.AskLine)."""

    # fact, general, say (ordinary chat), note, missing, show, head; gap: a place kept for a line being put right.
    kind: str
    text: str
    sources: list[str] = field(default_factory=list)
    block: str | None = None
    # lead: the answer itself. point: one of a list, with `label` in bold before it.
    style: str | None = None
    label: str | None = None
    struck: str | None = None  # why the second check took it out
    ai: bool = False  # the AI wrote it


@dataclass
class Item:
    """One source. `text` is what the reader sees when they open it; `shown` is what the AI is
    sent: the same words with a tag after each figure."""

    id: str
    kind: str  # report, figures, passage
    title: str
    text: str
    shown: str
    ciks: tuple[int, ...] = ()
    url: str | None = None
    date: str | None = None
    report_id: str | None = None
    section: str | None = None
    passage_id: str | None = None
    # A report section's sentences rest on filings: their passages, for the reader.
    links: list[dict[str, str]] = field(default_factory=list)
    # The title as the AI is sent it, its dates tagged too ("10-K filed 3 Nov 2026").
    heading: str = ""

    def out(self) -> dict[str, Any]:
        """protocol.AskSource."""
        return {
            "id": self.id,
            "kind": self.kind,
            "title": self.title,
            "text": self.text,
            "url": self.url,
            "date": self.date,
            "report_id": self.report_id,
            "section": self.section,
            "links": self.links,
        }


@dataclass
class Block:
    """A chart, table or filing page, drawn by the app from `data`."""

    id: str
    kind: str  # table, line, bars, ranges, score_parts, passage
    title: str
    data: dict[str, Any]
    source_ids: tuple[str, ...] = ()
    # Its newest or main figures in a sentence, for an answer code writes. Never sent to the AI.
    words: str = ""

    def out(self) -> dict[str, Any]:
        """protocol.AskBlock."""
        empty: dict[str, Any] = {
            "columns": [], "rows": [], "tickers": [], "series": [], "marks": [], "bars": [],
            "ranges": [], "text": None,
        }  # fmt: skip
        return {
            "id": self.id,
            "kind": self.kind,
            "title": self.title,
            "note": self.data.get("note"),
            "unit": self.data.get("unit"),
            "source_ids": list(self.source_ids),
            **{k: self.data.get(k, v) for k, v in empty.items()},
        }


@dataclass(frozen=True)
class Figure:
    """One labelled number a lookup found."""

    label: str
    kind: str  # render.format_value's kinds
    value: Any

    def written(self) -> str:
        text = format_value(self.kind, self.value)
        # A fall too small to show is no change, not "-0.0%".
        return text[1:] if text in ("-0.0%", "-0.0×") else text


class Pack:
    def __init__(self) -> None:
        self.items: list[Item] = []
        self.blocks: list[Block] = []
        self.values: dict[str, PlaceholderValue] = {}
        # What wasn't there, in plain words: said to the AI, and to the reader when nothing is.
        self.missing: list[str] = []
        # What was looked through ("Searched 41 filings from 12 companies").
        self.searched: list[str] = []
        self.names: dict[int, str] = {}  # every company in play
        self.tickers: dict[int, str] = {}

    def item(self, id_: str) -> Item | None:
        return next((i for i in self.items if i.id == id_), None)

    def block(self, id_: str) -> Block | None:
        return next((b for b in self.blocks if b.id == id_), None)

    def miss(self, text: str) -> None:
        if text not in self.missing:
            self.missing.append(text)

    def _next(self) -> str:
        return f"S{len(self.items) + 1}"

    def _add(self, item: Item) -> Item:
        # Numbered from 900, clear of the figures in the source's own text.
        item.heading, values = tag(item.title, item.id, first=900, prose=True)
        self.values.update({v.key: v for v in values})
        self.items.append(item)
        return item

    def add_figures(
        self,
        title: str,
        lines: Sequence[str | Figure | tuple[str, Sequence[Figure]]],
        *,
        ciks: Sequence[int] = (),
        **where: Any,
    ) -> Item:
        """A source made of labelled numbers, a line each. A plain string is a line of words;
        a pair is one line holding several numbers."""
        id_ = self._next()
        plain, shown, count = [], [], 0

        def words(text: str) -> str:
            """Words of our own that hold a date or a count: those get a tag too."""
            nonlocal count
            tagged, values = tag(text, id_, first=count + 1, prose=True)
            count += len(values)
            self.values.update({v.key: v for v in values})
            return tagged

        def write(figure: Figure) -> tuple[str, str]:
            nonlocal count
            text = f"{figure.label}: {figure.written()}"
            if figure.value is None:
                return text, text
            count += 1
            key = f"fig:{id_}.{count}"
            value = figure.written()
            self.values[key] = PlaceholderValue(key, "text", value)
            return text, f"{text}{{{{{key}}}}}"

        for line in lines:
            if isinstance(line, str):
                plain.append(line)
                shown.append(words(line))
            elif isinstance(line, Figure):
                a, b = write(line)
                plain.append(a)
                shown.append(b)
            else:
                head = words(line[0])
                pairs = [write(f) for f in line[1]]
                plain.append(f"{line[0]}: " + "; ".join(p for p, _ in pairs))
                shown.append(f"{head}: " + "; ".join(p for _, p in pairs))
        return self._add(
            Item(id_, "figures", title, "\n".join(plain), "\n".join(shown), tuple(ciks), **where)
        )

    def add_text(
        self,
        kind: str,
        title: str,
        text: str,
        *,
        before: Sequence[str] = (),
        after: Sequence[str] = (),
        ciks: Sequence[int] = (),
        **where: Any,
    ) -> Item:
        """A source made of words: a report's section, or a filing's passage. `before` holds the
        passages just before it, for a table's unit; `after` those it opens, part of the source."""
        id_ = self._next()
        room, plain, tagged = PASSAGE_CHARS, [], []
        count = 0
        for piece in map(blanked, (text, *after)):
            if kind == "passage":
                piece = shorten(piece, max(room, 200))
                room -= len(piece)
            shown, values = tag(piece, id_, before=before, first=count + 1, prose=kind == "report")
            self.values.update({v.key: v for v in values})
            count += len(values)
            plain.append(piece)
            tagged.append(shown)
            before = [piece, *before]
        return self._add(
            Item(id_, kind, title, "\n".join(plain), "\n".join(tagged), tuple(ciks), **where)
        )

    def add_block(
        self,
        kind: str,
        title: str,
        data: dict[str, Any],
        sources: Sequence[Item] = (),
        *,
        words: str = "",
    ) -> Block:
        ids = tuple(s.id for s in sources)
        block = Block(f"B{len(self.blocks) + 1}", kind, title, data, ids, words)
        self.blocks.append(block)
        return block
