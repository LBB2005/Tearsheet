"""Where a company's sales or profit come from, by product, business or region, read from the tables
in its own filings. SEC's figures hold only the whole, so the whole is the proof: a table is used
only when its total is the figure SEC has for that very period and its rows add up to it. That also
says which period each column is for, whatever its heading looks like."""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from tearsheet.chat import history
from tearsheet.chat.figures import table_like

# What a table can be about, with the filed line its total is matched to.
WHOLES = {"revenue": "Sales", "operating_income": "Operating profit"}
FORMS = ("10-K", "10-Q", "8-K")
MOST_ROWS, MOST_COLUMNS, MOST_WORDS = 14, 8, 9
SHORT = 160  # a press release's table can be saved a cell at a time
YEAR = timedelta(days=364)

_TOKEN = re.compile(
    r"\(\s?\$?\s?\d[\d,]*(?:\.\d+)?\s?%?\s?\)\s?%?|[+\-−–]?\s?\$?\s?[+\-−–]?\d[\d,]*(?:\.\d+)?(?:\s?%)?(?![\w.])"
    r"|(?<!\S)[—–-](?:\s?%)?(?=\s|$)|\b(?:n/?m|n/?a)\b|\$|[^\s$]+",
    re.I,
)
_NUMBER = re.compile(r"^(?P<open>\()?(?P<sign>[+\-−–])?(?P<num>\d[\d,]*(?:\.\d+)?)(?P<close>\))?$")
_HEADING = re.compile(
    r"^(?:.*[:│─]|(?:(?:/|bps|change|variance|increase|decrease|\(decrease\)|inc|dec|favorable|unfavorable|\(unfavorable\)"
    r"|dollars|millions|thousands|billions|in|%|vs\.?|versus|and|ended|months?|years?|quarters?|three|six|nine|fiscal|percent(?:age)?"
    r"|of|total|amount|\(?(?:dollars\s+)?in\s+(?:millions|thousands|billions)[^)]*\)?|(?:net\s+)?(?:revenues?|sales)(?!\s+and\b)|operating\s+(?:income|profit)"
    r"|january|february|march|april|may|june|july|august|september|october|november|december)\b[\s,]*)+)\s*",
    re.I,
)
_A_TOTAL = re.compile(
    r"\b(?:total|consolidated|net|revenues?|sales|income|profit|earnings|operations)\b", re.I
)
_REST = re.compile(
    r"eliminat|intersegment|inter-segment|reconcil|hedging|corporate|unallocated", re.I
)
_CORPORATE = re.compile(r"\bcorporate\b", re.I)  # a cost centre when small, a business when not
# Rows that say how the figures are put together, not where the money comes from.
_NOT_A_PART = re.compile(
    r"(?:as\s+)?(?:reported|adjusted|gross)|(?:reportable|operating)?\s*segments?(?:\s+gross)?"
    r"|(?:first|second|third|fourth)\s+quarter",
    re.I,
)
# Lines of an income statement or a balance sheet that aren't what was sold.
_NOT_SOLD = re.compile(r"^costs?\b|\bpayables?\b|\bliabilit", re.I)
_WHEN_SOLD = re.compile(r"\b(?:point\s+in\s+time|over\s+time)\b", re.I)
# A name cut here would lose half of itself: "United States and Canada".
_JOINS = frozenset("and & or of the for in from to by with other".split())


@dataclass(frozen=True)
class Part:
    name: str
    value: float  # dollars
    share: float | None  # of the whole; none for a loss or an elimination
    change: float | None  # on the same period a year before


@dataclass(frozen=True)
class Split:
    """One whole, taken apart."""

    of: str  # WHOLES' key
    by: str  # "quarter" or "year"
    start: date
    end: date
    total: float
    parts: tuple[Part, ...]
    form: str
    filed: str
    accession: str
    url: str | None
    ahead: bool = False  # from a release SEC's figures don't reach yet

    @property
    def names(self) -> str:
        return " ".join(p.name for p in self.parts)


_RUN_ON = re.compile(r"(?<=[A-Za-z])(?=\d{1,3}(?:,\d{3})+(?!\d))")


def _value(token: str) -> tuple[bool, float | None]:
    """Whether a table's cell is a number, and the number. None for a percentage or "N/M"."""
    text = re.sub(r"[\s$]", "", token)
    if re.fullmatch(r"n/?m|n/?a", text, re.I):
        return True, None
    if re.fullmatch(r"[—–-]%?", text):
        return True, None if text.endswith("%") else 0.0
    if "%" in text:
        return bool(re.search(r"\d", text)), None
    found = _NUMBER.match(text)
    if found is None:
        return False, None
    size = float(found["num"].replace(",", ""))
    below = found["open"] is not None or found["sign"] in ("-", "−", "–")
    return True, -size if below else size


def cells(text: str) -> list[tuple[str, list[float | None]]]:
    """A table's rows, from its cells run together: the words, then the cells after them, None for
    a percentage."""
    out: list[tuple[str, list[float | None]]] = []
    words: list[str] = []
    numbers: list[float | None] = []
    seen = False
    text = _RUN_ON.sub(" ", text)  # "South Korea9,467"
    tokens = [t.group(0).strip() for t in _TOKEN.finditer(text)]
    for n, token in enumerate(tokens):
        if token == "$":
            continue
        number, value = _value(token)
        if token == "NA" and not seen:  # a business called that: North America (Kimberly-Clark)
            number = False
        # "Services (1) 123,301": a footnote's mark, before the first number.
        note = re.fullmatch(r"\(\d\)", token) and not seen and words
        if (
            number
            and note
            and n + 1 < len(tokens)
            and (tokens[n + 1] == "$" or _value(tokens[n + 1])[0])
        ):
            continue
        if number:
            seen = True
            numbers.append(value)
            continue
        if seen:
            out.append((" ".join(words), numbers))
            words, numbers, seen = [], [], False
        words.append(token)
    if words and seen:
        out.append((" ".join(words), numbers))
    # A total with no name of its own runs on from the row before: twice as many cells as the rest.
    whole: list[tuple[str, list[float | None]]] = []
    for label, values in out:
        width = len(whole[-1][1]) if len(whole) > 1 else 0
        if width > 1 and len(values) == 2 * width and len(whole[-2][1]) == width:
            whole += [(label, values[:width]), ("Total", values[width:])]
        else:
            whole.append((label, values))
    return whole


def rows(text: str) -> list[tuple[str, list[float]]]:
    """A table's rows with only their numbers."""
    return _numbers(cells(text))


def _numbers(table: Sequence[tuple[str, list[float | None]]]) -> list[tuple[str, list[float]]]:
    return [(label, [v for v in values if v is not None]) for label, values in table]


def _under(
    table: Sequence[tuple[str, list[float | None]]], at: int
) -> list[tuple[str, list[float]]]:
    """The rows down to one, with its columns: a change on a year before is a percentage in some
    rows and a bare "17" in others."""
    whole = table[at][1]
    out = []
    for label, values in table[: at + 1]:
        if len(values) == len(whole):
            values = [v for v, w in zip(values, whole, strict=True) if w is not None]
        out.append((label, values))
    return _numbers(out)


def _named(label: str, prose: str = "") -> str | None:
    """A row's name without the table's heading, which runs into the first one. The filing's own
    sentences (`prose`) show where the name begins."""
    words = label.split()[-MOST_WORDS:]
    told = next(
        (
            " ".join(words[n:])
            for n in range(len(words) if prose else 0)
            if words[n][:1].isupper()
            and (not n or words[n - 1].casefold() not in _JOINS and words[n - 1][-1] not in ",/-")
            and _bare(" ".join(words[n:])) in prose
            and _closed(" ".join(words[n:]))  # not "Hong Kong)" of "China (including Hong Kong)"
        ),
        None,
    )
    name = told or label
    for _ in range(4):  # a heading can be several things run together
        # "except percentages) Payment network": the end of the unit's brackets.
        less = _HEADING.sub("", re.sub(r"^(?:[^()]*\)\s*|\W+)", "", name))
        if not less.strip() or less == name:
            break
        name = less
    name = name.strip(" ,:;•*†│─-")
    name = re.sub(r"\s*\((?:\d|[a-z])\)\s*", " ", name).strip()
    name = re.sub(r"\s*[.…]{3,}.*$", "", name)
    # "Segment revenues Management fees": a heading with no figures of its own runs into the row.
    name = re.sub(r"^.*\b(?i:revenues?|sales|total)\s+(?=[A-Z])", "", name)
    bare = re.sub(
        r"^total\s+|\s+(?:total|segments?|(?:net\s+)?(?:revenues?|sales))$", "", name, flags=re.I
    ).strip()
    if bare.casefold() in ("", "total", "subtotal", "sales", "revenue", "revenues", "consolidated"):
        return None  # a total among the parts: this table is of something else
    if not re.search(r"(?:^net|\b(?:and|operating|of|from))$", bare, re.I):
        name = bare
    if re.match(r"[a-z]+(?:\s|$)", name):
        name = name[:1].upper() + name[1:]
    if (
        not name
        or len(name.split()) > MOST_WORDS
        or not re.search(r"[A-Za-z]{2}|\bU\.?[SK]\b", name)
    ):
        return None
    if re.search(
        r"\d,\d{3}|[a-z]\d|\b(?:19|20)\d\d\b|\b(?:thousands|millions|percentages?)\b", name
    ):
        return None  # cells or a heading still in it
    return name


def _unmarked(name: str, prose: str) -> str:
    """A name without a footnote's letter stuck to its end: "Other miningd"."""
    last = name.split()[-1]
    stuck = len(last) > 4 and "a" <= last[-1] <= "h" and f" {last} " not in prose
    return name[:-1] if stuck and f" {last[:-1]} " in prose else name


def _closed(text: str) -> bool:
    return text.count("(") >= text.count(")")


def _bare(text: str) -> str:
    """Words with the marks around them left out, and a space at each end."""
    return f" {' '.join(re.sub(r'[,.;:()“”•]', ' ', text).split())} "


def _filed_wholes(fin: Any, item: str) -> list[tuple[date, date, float, str]]:
    """Every quarter and year SEC has a whole for, with the year-to-date ones left out."""
    out = []
    for by in ("quarter", "year"):
        read = history.quarters if by == "quarter" else history.years
        kept = {p.end: p.value for p in read(fin, "net_income")} if item == "revenue" else {}
        out += [
            (p.start, p.end, p.value, by)
            for p in read(fin, item)[-9:]
            # Some banks' line of revenue holds only their fees: its parts aren't all they make.
            if p.value > 0 and history.of_sales(kept.get(p.end, 0.0), p.value)
        ]
    return out


def _tables(texts: Sequence[str]) -> list[str]:
    """Each passage, and each run of short ones together."""
    out, run = [], []
    for text in texts:
        if len(text) <= SHORT:
            run.append(text)
            continue
        if len(run) > 3:
            out.append(" ".join(run))
        run = []
        out.append(text)
    if len(run) > 3:
        out.append(" ".join(run))
    return out


def _match(
    value: float, wholes: Sequence[tuple[date, date, float, str]]
) -> tuple[tuple[date, date, float, str], float] | None:
    """The filed whole a total is, and what one of the table's units is worth. A figure in whole
    dollars, thousands or millions, to the last digit shown."""
    for scale in (1e6, 1e3, 1.0):
        for whole in wholes:
            if value > 0 and abs(value * scale - whole[2]) <= max(scale * 0.55, whole[2] * 5e-6):
                if value >= 100:  # "31.4" of anything can be a coincidence
                    return whole, scale
    return None


def read(
    text: str,
    wholes: Sequence[tuple[date, date, float, str]],
    *,
    filed: date | None = None,
    prose: str = "",
) -> list[tuple[tuple[date, date, float, str], tuple[Part, ...], bool]]:
    """The wholes a table takes apart: each with its parts, and whether it is one SEC's figures
    don't have yet."""
    whole_table = cells(text)
    out = _by_heading(_numbers(whole_table), wholes, prose)
    for at, (label, _) in enumerate(whole_table):
        table = _under(whole_table, at)
        totals = table[at][1]
        width = len(totals)
        if at < 2 or not 1 <= width <= MOST_COLUMNS:
            continue
        known = {n: hit for n, v in enumerate(totals) if (hit := _match(v, wholes))}
        if not known or width < 2:
            continue
        if len(known) == 1 and not (_A_TOTAL.search(label) and _SOLD.search(text)):
            continue  # one figure that is the same can be of something else
        scale = next(iter(known.values()))[1]
        found = _above(table, at, list(known))
        if found is None:
            continue
        names = [_named(label, prose if not n else "") for n, (label, _) in enumerate(found)]
        if any((n or "").endswith(f" {names[0]}") for n in names[1:]):
            names[0] = _named(found[0][0])  # "Care", of "Baby and Child Care" beside "Family Care"
        if None in names or len(set(names)) < len(names) or not _of_one_kind(names):
            continue
        names = [_unmarked(n or "", prose) for n in names]
        if _shifted(names, prose):
            continue
        columns = dict(known)
        ahead: set[int] = set()
        for n, ((start, end, _, by), _) in known.items():
            # A release's newest column, beside the year before that SEC's figures do have.
            m = n - 1
            if (
                filed is None
                or m < 0
                or m in known
                or by == "year"
                and filed - end < YEAR
                or not timedelta(days=0) < filed - (end + YEAR) < timedelta(days=100)
                or any(abs((k[0][1] - end - YEAR).days) < 20 for k in known.values())
                or not _adds_up(found, totals, m)
                or not 0.4 < totals[m] / totals[n] < 2.5
            ):
                continue
            columns[m] = ((start + YEAR, end + YEAR, totals[m] * scale, by), scale)
            ahead.add(m)
        for n, (whole, _) in columns.items():
            before = next(
                (
                    m
                    for m, (other, _) in columns.items()
                    if other[3] == whole[3] and 350 <= (whole[1] - other[1]).days <= 380
                ),
                None,
            )
            parts = []
            for name, (_, values) in zip(names, found, strict=True):
                value, change = values[n] * scale, None
                if before is not None and values[before] > 0 and values[n] > 0:
                    change = values[n] / values[before] - 1
                if not value:
                    continue
                share = value / whole[2]
                rest = value <= 0 or _REST.search(name or "")
                if share >= 0.1 and _CORPORATE.search(name or ""):
                    rest = False
                parts.append(Part(name or "", value, None if rest else share, change))
            if sum(p.share is not None for p in parts) > 1:
                out.append((whole, tuple(parts), n in ahead))
    return out


_SOLD = re.compile(r"\b(?:revenues?|sales|premiums|income|profit|earnings)\b", re.I)


def _of_one_kind(names: Sequence[str | None]) -> bool:
    """Whether these are parts of a business, and no name has another's run into it."""
    said = [n or "" for n in names]
    if any(_NOT_A_PART.fullmatch(n) or _WHEN_SOLD.search(n) or _NOT_SOLD.search(n) for n in said):
        return False
    return not any(
        a != b and len(a.split()) > 2 and b.endswith(f" {a}") for a in said for b in said
    )


# Lines of the accounts: from sales down to a profit, or from one profit to another.
_NEVER_ONE = re.compile(
    r"\bnet\s+(?:income|earnings|loss)\b|\bgross\s+(?:profit|margin)|operating\s+margin|\b(?:income|earnings)\s+from\s+operations\b|\bcost\s+of\b|\bincome\s+tax|\btaxes\b|\binterest\s+expense",
    re.I,
)
_OF_THE_ACCOUNTS = re.compile(
    r"\bexpenses?\b|\bdepreciation\b|\bamortization\b|\bimpairments?\b|\bgains?\b|\bloss(?:es)?\s+(?:on|from)\b|\bcosts?\b|\badjustments?\b"
    r"|\boperating\s+(?:income|earnings)\b|\bother,?\s+(?:income|expense|net)|\bgeneral\b|\badministrative\b|\bpre-?tax\b|\btax\b|\binterest\b|\brestructuring\b|\bcharges?\b",
    re.I,
)


def makes_profit(names: Sequence[str]) -> bool:
    """Whether a profit is taken apart by business, and not into the lines that lead to it."""
    if any(_NEVER_ONE.search(n) for n in names):
        return False
    return sum(is_business(n) for n in names) >= 2


def is_business(name: str) -> bool:
    """Whether a part of a profit is a business, and not a line of the accounts or the head
    office's costs."""
    return not _OF_THE_ACCOUNTS.search(name) and not _REST.search(name)


def _shifted(names: Sequence[str], prose: str) -> bool:
    """Whether a name printed on two lines runs into the next one: "Capital" and "Access Platforms
    Financial" of Nasdaq's Capital Access Platforms and Financial Technology."""
    for a, b in zip(names, names[1:], strict=False):
        words = b.split()
        joined = (_bare(f"{a} {' '.join(words[:n])}") for n in range(1, len(words)))
        if any(prose.count(j) > 2 * prose.count(_bare(b)) for j in joined):
            return True
    return False


_THE_SALES = re.compile(r"^(?P<name>.*?)\s*\b(?:net\s+)?(?:revenues?|sales)$", re.I)


def _by_heading(
    table: Sequence[tuple[str, list[float]]],
    wholes: Sequence[tuple[date, date, float, str]],
    prose: str,
) -> list[tuple[tuple[date, date, float, str], tuple[Part, ...], bool]]:
    """Businesses one under the other, each with its sales, costs and profit (Microsoft's): the
    rows of sales, when they add up to the whole in this period and the one a year before."""
    found: list[tuple[str, list[float]]] = []
    for label, values in table:
        said = _THE_SALES.match(label)
        name = _named(said["name"], prose) if said and said["name"] else None
        if (
            name
            and not _NOT_SOLD.search(name)
            and 2 <= len(values) <= MOST_COLUMNS
            and (not found or len(values) == len(found[0][1]))
        ):
            found.append((name, values))
    if not 2 <= len(found) <= MOST_ROWS or len({n for n, _ in found}) < len(found):
        return []
    sums = [sum(v[n] for _, v in found) for n in range(len(found[0][1]))]
    hits = {n: hit for n, v in enumerate(sums) if (hit := _match(v, wholes))}
    out = []
    for n, (whole, scale) in hits.items():
        before = next(
            (m for m, (w, _) in hits.items() if 350 <= (whole[1] - w[1]).days <= 380), None
        )
        if before is None:
            continue
        parts = tuple(
            Part(name, v[n] * scale, v[n] * scale / whole[2], v[n] / v[before] - 1)
            for name, v in found
            if v[n] > 0 and v[before] > 0
        )
        if len(parts) == len(found):
            out.append((whole, parts, False))
    return out


def _adds_up(found: Sequence[tuple[str, list[float]]], totals: Sequence[float], n: int) -> bool:
    slack = max(1.01, len(found) * 0.5 + 0.01) if float(totals[n]).is_integer() else 0.35
    return abs(sum(v[n] for _, v in found) - totals[n]) <= slack


# "Segment operating income", above what the head office costs, as well as "Total segments".
_A_SUBTOTAL = re.compile(
    r"(?:sub-?)?total\b"
    r"|(?:(?:reportable|business|operating|combined)\s+)*segments?['’]?\s+(?:adjusted\s+)?"
    r"(?:operating\s+)?(?:income|earnings|profit|loss|results)\b",
    re.I,
)


def _above(
    table: Sequence[tuple[str, list[float]]], at: int, columns: Sequence[int]
) -> list[tuple[str, list[float]]] | None:
    """The rows just above a total that add up to it, in every column known."""
    totals = table[at][1]
    found: list[tuple[str, list[float]]] = []
    for n in range(at - 1, max(-1, at - 1 - MOST_ROWS), -1):
        label, values = table[n]
        if len(values) != len(totals):
            return None
        if n > 1 and _A_SUBTOTAL.match(label) and _above(table, n, columns):
            continue  # a total of some of the parts: they are counted one by one
        found.insert(0, (label, values))
        if len(found) > 1 and all(_adds_up(found, totals, n) for n in columns):
            return found
    return None


# Words so common in tables that sharing one with a question says nothing.
_COMMON = frozenset(
    "and the of for from other others all net total product products service services revenue"
    " revenues sales income segment segments company operating united states international"
    " consolidated corporate business businesses group america american north rest with".split()
)


def shared(question: str, name: str) -> set[str]:
    """The telling words a question and a part's name have in common."""

    def words(text: str) -> set[str]:
        found = re.findall(r"[a-z][a-z&]+", text.casefold())
        return {w.rstrip("s") if len(w) > 3 else w for w in found if w not in _COMMON}

    return words(question) & words(name)


def named_whole(split: Split, question: str) -> bool:
    """Whether a question gives a part's name in full: "AWS", "data center"."""
    return any(
        (own := shared(p.name, p.name)) and own <= shared(question, p.name) for p in split.parts
    )


def telling(split: Split, question: str) -> tuple[int, int]:
    """How well a way of taking a whole apart fits a question: the parts it names, then how many
    parts have a name of their own ("AWS", not "Services")."""
    named = sum(1 for p in split.parts if shared(question, p.name))
    own = sum(1 for p in split.parts if shared(p.name, p.name) and not _REST.search(p.name))
    lopsided = any((p.share or 0) > 0.97 for p in split.parts)
    return named, 0 if lopsided else own


# Somewhere in the world, as a question or a part's name has it.
PLACE = re.compile(
    r"\b(china|chinese|hong\s+kong|taiwan|japan|korea|india|asia|pacific|apac|europe|european|emea|africa|middle\s+east"
    r"|latin\s+america|mexico|brazil|canada|germany|france|united\s+kingdom|u\.?k\.?|ireland|netherlands|switzerland"
    r"|singapore|australia|israel|americas|international|foreign|abroad|overseas|domestic|united\s+states|u\.?s\.?a?\.?)(?!\w)",
    re.I,
)
BY_PLACE = re.compile(
    r"\b(?:region\w*|countr\w+|geograph\w*|market\s+by\s+market|abroad|overseas|outside\s+(?:of\s+)?(?:the\s+)?(?:u\.?s|united|america)"
    r"|international\w*|around\s+the\s+world|worldwide)",
    re.I,
)


OUTSIDE = re.compile(
    r"\b(?:outside\s+(?:of\s+)?(?:the\s+)?(?:u\.?s|united\s+states|america)|abroad|overseas|from\s+other\s+countries)",
    re.I,
)
AT_HOME = re.compile(r"^(?:u\.?s\.?a?\.?|united\s+states)(?:\s+of\s+america)?$", re.I)


def _places(text: str) -> set[str]:
    out = {re.sub(r"\W+", "", m.group(1)).casefold() for m in PLACE.finditer(text)}
    same = {"chinese": "china", "european": "europe", "usa": "us", "unitedstates": "us"}
    same |= {"unitedkingdom": "uk", "overseas": "abroad", "foreign": "abroad"}
    return {same.get(p, p) for p in out}


def placed(split: Split, question: str) -> int:
    """How well a way of taking a whole apart answers a question about places: 2 when a part is the
    place asked about, 1 when its parts are places and the question is about them, 0 if neither."""
    asked, own = _places(question), [_places(p.name) for p in split.parts]
    if asked & set().union(*own):
        return 2
    return int(bool(BY_PLACE.search(question)) and sum(map(bool, own)) * 2 >= len(own))


def by_place(split: Split) -> bool:
    """Whether a way of taking a whole apart is by country or region."""
    return sum(bool(_places(p.name)) for p in split.parts) * 2 >= len(split.parts)


def by_business(ways: Sequence[Split]) -> bool:
    """Whether a year is taken apart by business or product, with names that say something."""
    return any(w.by == "year" and telling(w, "")[1] > 0 and not by_place(w) for w in ways)


def about_places(question: str) -> bool:
    return bool(PLACE.search(question) or BY_PLACE.search(question))


def splits(
    conn: sqlite3.Connection,
    numbers: Sequence[int],
    fin: Any,
    *,
    item: str = "revenue",
    more: Sequence[Any] = (),
) -> list[Split]:
    """The newest quarter and the newest year taken apart, every way the newest filings do it, in
    the order the filings give them. `more` holds the notes to their accounts (notes.Accounts)."""
    wholes = _filed_wholes(fin, item)
    if not wholes:
        return []
    marks = ", ".join("?" * len(numbers))
    out: list[Split] = []
    for form in FORMS:
        found = conn.execute(
            f"SELECT accession, filed, url FROM filing_companies f WHERE cik IN ({marks})"
            " AND form = ? AND filed IS NOT NULL AND EXISTS (SELECT 1 FROM paragraphs p WHERE"
            " p.source_id = f.accession AND (f.form != '8-K' OR p.section LIKE 'Exhibit 99%'))"
            " ORDER BY filed DESC LIMIT ?",
            (*numbers, form, 4 if form == "8-K" else 1),
        ).fetchall()
        for accession, filed, url in found:
            texts = [
                r[0]
                for r in conn.execute(
                    "SELECT text FROM paragraphs WHERE source_id = ? AND marked = 0"
                    + (" AND section LIKE 'Exhibit 99%'" if form == "8-K" else "")
                    + " ORDER BY rowid",
                    (accession,),
                )
            ]
            texts += [t for a in more if a.accession == accession for t in a.texts]
            day = date.fromisoformat(filed) if form == "8-K" else None
            prose = "  ".join(_bare(t) for t in texts if not table_like(t))
            for text in _tables(texts):
                for whole, parts, ahead in read(text, wholes, filed=day, prose=prose):
                    start, end, total, by = whole
                    if item != "revenue" and not makes_profit([p.name for p in parts]):
                        continue
                    if end >= date.fromisoformat(filed):
                        continue  # the same figure by chance: the filing is older than the period
                    out.append(
                        Split(
                            item, by, start, end, total, parts, form, filed, accession, url, ahead
                        )
                    )
    kept: list[Split] = []
    for by in ("year", "quarter"):
        mine = [s for s in out if s.by == by]
        newest = max([s.end for s in mine] + [w[1] for w in wholes if w[3] == by], default=None)
        for s in mine:
            # The quarter before last is worth showing when the last isn't taken apart.
            if newest is None or (newest - s.end).days > (20 if by == "year" else 100):
                continue
            if any(k.by == by and k.end > s.end for k in mine):
                continue
            same = {p.name.casefold() for p in s.parts}
            if not any(
                k.by == by and len(same & {p.name.casefold() for p in k.parts}) * 2 > len(same)
                for k in kept
            ):
                kept.append(s)
    return kept
