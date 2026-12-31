"""A second look. When the answer says something isn't there, code searches the saved filings once
more for that very thing before the reader is told so: what the first lookups were asked for is
not always what the answer turns out to need. Only code searches here; the AI then writes the line
again from what was found, or keeps it (ask.py)."""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from datetime import datetime
from functools import partial
from pathlib import Path

from tearsheet.chat import history, parts
from tearsheet.chat import plan as planning
from tearsheet.chat.gather import read_only
from tearsheet.chat.index import Hit, SearchIndex
from tearsheet.chat.lookups import Lookups
from tearsheet.chat.names import Names
from tearsheet.chat.pack import Item, Line, Pack

# "The parts read here don't say why", "…aren't in the parts read here", "no reason is saved".
_NOT_THERE = re.compile(
    r"\b(?:parts?|sources?|filings?|passages?)\b[^.]{0,60}?\b(?:do(?:es)?n['’]t|do(?:es)?\s+not)\s+"
    r"(?:say|give|show|split|break|name|explain|disclose|tell|include|cover|list|set)\b"
    r"|\b(?:is|are)(?:n['’]t|\s+not)\b[^.]{0,30}?\bin\s+(?:the|these)\s+(?:parts|filings|sources|passages)\b"
    r"|\bno\s+reason\b[^.]{0,60}?\bsaved\b",
    re.I,
)
_SENTENCE = re.compile(r"(?<=[.?!])\s+")
# Words that say nothing about what to search for.
_PLAIN = frozenset(
    "a about all also an and any are aren as at be been being big both but by can did do does don down"
    " each either for found from give given had has have here how in into is isn it its large last"
    " like made make many more most much no not of on only one or other our out over part parts read"
    " reason report reports said saved say says searched see should show so some source sources"
    " filing filings passage passages than that the their them then there these they this those to"
    " up was way we were what when where which while who why will with within would year years you"
    " your company companies don't doesn't aren't isn't pushed changed change much"
    # Words of a figure or a passing remark, not of its cause.
    " percentage points quarter ended before after fell rose grew down higher lower every through"
    " reached billion million total rates growth came together shown particularly recent names"
    " earlier combined compared against both either hasn't hasnt".split()
)
# Other words filings use for the same thing: British and American spelling, and terms of art.
_ALSO: tuple[tuple[str, tuple[str, ...]], ...] = (
    (r"\blicen[cs]e\w*", ("license", "licence", "concession")),
    (r"\b(?:end\s+date|run(?:s|ning)?\s+out|expir\w+|renew\w*)", ("expire on", "expiration")),
    (r"\btax\s+(?:charge|bill|expense)\b", ("valuation allowance", "provision for income taxes")),
    (r"\b(?:share\s+counts?|number\s+of\s+shares)\b", ("shares outstanding", "repurchased shares")),
    (r"\b(?:lay-?offs?|job\s+cuts?)\b", ("workforce reduction", "severance")),
    (r"\b(?:split|broken?\s+(?:out|down))\b", ("by geographic area", "by region")),
    (r"\b(?:bought|buying|acquisitions?|takeovers?)\b", ("acquisitions", "acquired")),
    (r"\bcharges?\b", ("impairment", "discontinued operations", "restructuring")),
)
MOST_NEW = 14  # sources sent back to the writer: enough to answer from, quick to read
MOST_COMPANIES = 2
EACH = 6  # passages from the free search, for each company


def says_not_there(line: Line) -> bool:
    """Whether a line the AI wrote tells the reader something isn't there."""
    if not line.ai or line.struck:
        return False
    return line.kind == "missing" or (line.kind == "fact" and bool(_NOT_THERE.search(line.text)))


def _about(line: Line) -> str:
    """What the line says isn't there: the sentence that says so, and the one before it, which
    names what a bare "why" is about."""
    text = line.text.replace("**", "")
    if line.kind == "missing":
        return text.partition(": ")[2] or text
    sentences = _SENTENCE.split(text)
    kept = [
        s
        for i, s in enumerate(sentences)
        if _NOT_THERE.search(s) or (i + 1 < len(sentences) and _NOT_THERE.search(sentences[i + 1]))
    ]
    return " ".join(kept).strip() or text


def _terms(about: str, names: Names) -> list[str]:
    for start, end, _ in reversed(names.spans(about)):
        about = f"{about[:start]} . {about[end:]}"
    out = [word for said, words in _ALSO if re.search(said, about, re.I) for word in words]
    single: list[str] = []
    # Two words that stood together are looked for together, before either by itself.
    for run in re.split(r"[^A-Za-z'’ -]+", about):
        words = [w.strip("-'’") for w in run.split()]
        for a, b in zip(words, [*words[1:], ""], strict=False):
            if a.casefold() in _PLAIN or len(a) < 3:
                continue
            if b and b.casefold() not in _PLAIN and len(b) >= 3:
                out.append(f"{a} {b}")
            elif len(a) >= 5:
                single.append(a)
    return list(dict.fromkeys([*out, *single]))


def _fairly(groups: Sequence[Sequence], most: int) -> list:
    """The first of each kind of search, then the second of each, so none crowds out another."""
    out: list = []
    for at in range(max((len(g) for g in groups), default=0)):
        for group in groups:
            if at < len(group) and len(out) < most and group[at] not in out:
                out.append(group[at])
    return out


def _held(look: Lookups, cik: int, item: str) -> bool:
    """Whether the figures are among the sources already."""
    start = f"{look.label(cik)}: {history.ITEMS[item].lower()} by "
    return any(i.title.startswith(start) for i in look.pack.items)


def look_again(
    db_path: Path,
    raw_dir: Path,
    pack: Pack,
    question: str,
    ciks: Sequence[int],
    lines: Sequence[Line],
    *,
    now: datetime,
    index_path: Path | None = None,
) -> list[Item]:
    """The sources found for what `lines` say isn't there, leaving out any those lines cite."""
    conn = read_only(db_path)
    index: SearchIndex | None = None
    look: Lookups | None = None
    # What the second look doesn't find is no news to the reader.
    missing, searched = list(pack.missing), list(pack.searched)
    try:
        names = Names(conn)
        look = Lookups(conn, raw_dir, names, pack, now=now)
        look.question = question
        index = look.index = SearchIndex(db_path, index_path)
        index.catch_up()
        look._shown_passages.update(i.passage_id for i in pack.items if i.passage_id)
        found: list[list[Item]] = []  # what each search added, or found again

        def took(run: Callable[[], object]) -> None:
            start = len(pack.items)
            out = run()
            # A passage gathered before and not used is as good as a new one.
            hits = [h.id for h in out if isinstance(h, Hit)] if isinstance(out, list) else []
            held = {i.passage_id: i for i in pack.items[:start] if i.passage_id}
            again_ = [held[h] for h in hits if h in held]
            found.append([*again_, *pack.items[start:]])

        for line in lines:
            about = _about(line)
            # Those the sentence with the gap names come before those only named beside it.
            gap = " ".join(x for x in _SENTENCE.split(about) if _NOT_THERE.search(x))
            said = [*names.mentioned(gap), *names.mentioned(f"{line.label or ''} {about}")]
            named = [c for c in dict.fromkeys(said) if not ciks or c in ciks]
            who = named or list(ciks) or names.mentioned(question)
            items = planning.figures_in(about)
            terms = _terms(about, names)
            years = sorted({int(y) for y in re.findall(r"\b20[12]\d\b", about)})
            for cik in who[:MOST_COMPANIES]:
                for item in items:
                    if not _held(look, cik, item):
                        by = "quarter" if re.search(r"\bquarter", about, re.I) else "year"
                        took(partial(look.filed_history, cik, [item], by=by))
                if parts.about_places(about):
                    took(partial(look.taken_apart, cik, about))
                for by in ("quarter", "year") if items else ():
                    took(partial(look.reasons, cik, items, by=by))
                if not terms:
                    continue
                search = partial(
                    look.search_filings, terms, ciks=[cik], limit=EACH, per_company=EACH
                )
                if years:  # the filings that tell of the year in question
                    since, until = f"{years[0]}-07-01", f"{years[-1] + 1}-06-30"
                    took(partial(search, since=since, until=until))
                took(search)
        used = {s for line in lines for s in line.sources}
        kinds = [[i for i in group if i.id not in used] for group in found]
        return _fairly([list({i.id: i for i in g}.values()) for g in kinds], MOST_NEW)
    finally:
        pack.missing[:], pack.searched[:] = missing, searched
        if index is not None:
            index.close()
        if look is not None:
            look.close()
        conn.close()
