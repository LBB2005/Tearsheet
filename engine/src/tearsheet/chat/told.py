"""What a company files only in words, or that SEC's own figures don't hold yet: its yearly profit
per share when it has several classes of share (Visa), the size of notes it has just sold, and a
quarter whose report is out while SEC's figures stop at an earlier one (Prologis). Each
is read by code from the filing's text, and kept only when it fits what else was filed."""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from tearsheet.chat import history, parts
from tearsheet.normalize import Financials

# How far the number of shares a profit per share gives may be from the number filed, or from the
# one the year before gives.
SHARES_OFF = 0.15
# A yearly filing comes out within this many days of the year's end, and says nothing of today's
# price once the next one is long due.
FILED_WITHIN, TOO_OLD = 150, 460

_EACH = re.compile(
    r"\bdiluted\b[^$\d]{0,90}?\$?\s?(\d+\.\d\d)\b(?:[^\d$]{0,6}\$?\s?(\d+\.\d\d)\b)?", re.I
)
_NOT_FILED = re.compile(r"non-gaap|adjusted|special\s+items?|\bcore\b|excluding|discontinued", re.I)


@dataclass(frozen=True)
class PerShare:
    """A full year's diluted profit for one share."""

    value: float  # in the shares of the day asked for
    year: date
    filed: date
    accession: str


def yearly_per_share(
    conn: sqlite3.Connection,
    fin: Financials,
    numbers: Sequence[int],
    *,
    on: date,
    factor: Callable[[date], float],
) -> PerShare | None:
    """The profit per share the newest yearly filing gives in its text. `numbers` are the
    company's SEC numbers, `factor` the new shares there are for each one of an earlier day."""
    net = history.years(fin, "net_income")
    if not net or net[-1].value <= 0 or (on - net[-1].end).days > TOO_OLD:
        return None
    last, before = net[-1], net[-2] if len(net) > 1 else None
    row = conn.execute(
        "SELECT accession, filed FROM filing_companies WHERE form = '10-K' AND filed > ?"
        f" AND filed <= ? AND cik IN ({', '.join('?' * len(numbers))}) ORDER BY filed LIMIT 1",
        (
            last.end.isoformat(),
            (last.end + timedelta(days=FILED_WITHIN)).isoformat(),
            *numbers,
        ),
    ).fetchone()
    if row is None:
        return None
    filed = date.fromisoformat(row[1])
    grown = factor(filed)
    shares = fin.shares("shares_outstanding", price_date=on)
    for (text,) in conn.execute(
        "SELECT text FROM paragraphs WHERE source_id = ? AND marked = 0 AND text LIKE '%diluted%'"
        " ORDER BY rowid",
        (row[0],),
    ):
        for m in _EACH.finditer(text):
            if _NOT_FILED.search(text[max(0, m.start() - 30) : m.start(1)]):
                continue
            each = float(m.group(1))
            if each > 0 and _fits(last, before, each, m.group(2), grown, shares):
                return PerShare(each / grown, last.end, filed, row[0])
    return None


def _fits(last, before, each: float, prior: str | None, grown: float, shares) -> bool:
    """Whether the profit over it gives a number of shares that agrees with every other sign of
    how many there are, of which there has to be one."""
    count, signs = last.value / each, []
    if shares is not None and shares.value > 0:
        signs.append(shares.value / grown)
    if before is not None and before.value > 0 and prior and float(prior) > 0:
        signs.append(before.value / float(prior))
    return bool(signs) and all(abs(count / s - 1) <= SHARES_OFF for s in signs)


_NOTES = re.compile(
    r"([$€£])\s?([\d,.]*\d)(\s(?:million|billion))?\s+(?:in\s+)?(?:aggregate\s+)?principal\s+amount\s+of\s+"
    r"(?:(?:the\s+Company|the\s+Issuer|its|our|\w+)(?:[’']s)?\s+(?:new\s+)?)?"
    r"((?:\d[\d.]*%|floating\s+rate)[^$€£;]{0,60}?notes\s+due\s+(?:\w+\s+\d{1,2},\s+)?20\d\d)",
    re.I,
)
# What the words before an amount have to say, and what they must not.
_SOLD = re.compile(r"\b(?:issu\w+|sales?|sold|sell|offering|underwriting)\b", re.I)
_OLD = re.compile(
    r"\b(?:redeem\w*|redemption|tender\w*|exchange|repurchase\w*|repay\w*|outstanding)\b", re.I
)


@dataclass(frozen=True)
class Note:
    name: str  # "4.850% Notes due 2028"
    currency: str
    amount: float


@dataclass(frozen=True)
class NewNotes:
    filed: date
    accession: str
    url: str | None
    notes: tuple[Note, ...]

    @property
    def total(self) -> float | None:
        """All of them together, when they are in one currency."""
        same = len({n.currency for n in self.notes}) == 1
        return sum(n.amount for n in self.notes) if same else None


def money(currency: str, amount: float) -> str:
    """ "$3.25 billion", to the last figure the filing gives."""
    size, unit = (1e9, "billion") if amount >= 1e9 else (1e6, "million")
    return f"{currency}{f'{amount / size:,.3f}'.rstrip('0').rstrip('.')} {unit}"


def new_notes(conn: sqlite3.Connection, numbers: Sequence[int], since: date) -> list[NewNotes]:
    """The notes a company's 8-Ks filed after a day say it has sold, oldest first. The same notes
    told of twice, when priced and when sold, are the later filing's."""
    rows = conn.execute(
        "SELECT f.accession, f.filed, f.url, p.text FROM filing_companies f JOIN paragraphs p"
        " ON p.source_id = f.accession WHERE f.form = '8-K' AND f.filed > ? AND p.marked = 0"
        f" AND f.cik IN ({', '.join('?' * len(numbers))}) AND p.text LIKE '%principal amount%'"
        " ORDER BY f.filed DESC, p.rowid",
        (since.isoformat(), *numbers),
    ).fetchall()
    out: dict[str, NewNotes] = {}
    seen: set[tuple[str, str]] = set()
    for accession, filed, url, text in rows:
        kept = []
        for m in _NOTES.finditer(text):
            currency, number, unit, name = m.groups()
            before = re.split(r"(?<=[a-z)”])\.\s", text[: m.start()])[-1]
            if _OLD.search(before) or not _SOLD.search(before):
                continue
            amount = float(number.replace(",", ""))
            # "$850,000,000 million" is a slip a filing has made: a count in full needs no unit.
            if amount < 1e6:
                amount *= {"million": 1e6, "billion": 1e9}.get((unit or "").strip().lower(), 1.0)
            name = " ".join(name.split())
            # "4.850% Senior Notes due December 9, 2029" is "4.850% Notes due 2029".
            key = (name.split()[0].lower(), name[-4:])
            if amount >= 1e6 and key not in seen:
                seen.add(key)
                kept.append(Note(name, currency, amount))
        if kept:
            had = out[accession].notes if accession in out else ()
            out[accession] = NewNotes(date.fromisoformat(filed), accession, url, (*had, *kept))
    return sorted(out.values(), key=lambda n: n.filed)


# A cash flow statement's lines for what is spent on plant and equipment, as companies that give
# it a name of their own write them (ConocoPhillips, Verizon). The first kind found is used.
_CAPEX = (
    re.compile(r"\bcapital\s+(?:expenditures|spending)\b", re.I),
    re.compile(
        r"\b(?:additions?|purchases?)\s+(?:to|of)\s+(?:\w+\s+){0,3}?(?:property|properties|plant|equipment)\b",
        re.I,
    ),
)
_OPERATING = re.compile(
    r"\bcash\s+(?:flows?\s+)?(?:provided|generated|from)\b.*\boperating\s+activities$", re.I
)
_FINANCING = re.compile(r"\bfinancing\s+activities\b", re.I)


def capital_spending(
    conn: sqlite3.Connection, numbers: Sequence[int], operating: Sequence[history.Period]
) -> list[history.Period]:
    """The years' capital spending from the cash flow statement in the newest yearly filing. Its
    line for cash from operations has to be SEC's own figure, which also says each column's year."""
    marks = ", ".join("?" * len(numbers))
    found = conn.execute(
        f"SELECT accession, filed FROM filing_companies WHERE cik IN ({marks}) AND form = '10-K'"
        " AND filed IS NOT NULL ORDER BY filed DESC LIMIT 1",
        tuple(numbers),
    ).fetchone()
    if found is None:
        return []
    wholes = [(p.start, p.end, p.value, "year") for p in operating]
    for (text,) in conn.execute(
        "SELECT text FROM paragraphs WHERE source_id = ? AND text LIKE '%operating activities%'"
        " AND text LIKE '%financing activities%' ORDER BY rowid",
        (found[0],),
    ).fetchall():
        rows = parts.rows(text)
        at = next((n for n, (label, _) in enumerate(rows) if _OPERATING.search(label)), None)
        if at is None:
            continue
        made = rows[at][1]
        years = {n: hit for n, v in enumerate(made) if (hit := parts._match(v, wholes))}
        if not years or len(years) < len(made):
            continue
        after = rows[at + 1 :]
        end = next((n for n, (x, _) in enumerate(after) if _FINANCING.search(x)), len(after))
        for words in _CAPEX:
            spent = [
                v
                for label, v in after[:end]
                if words.search(label) and len(v) == len(made) and all(x <= 0 for x in v)
            ]
            if spent:
                return sorted(
                    (
                        history.Period(
                            whole[0],
                            whole[1],
                            -sum(v[n] for v in spent) * scale,
                            date.fromisoformat(found[1]),
                            found[0],
                        )
                        for n, (whole, scale) in years.items()
                    ),
                    key=lambda p: p.end,
                )
    return []


# A company's line for the whole of each figure, as its statement of income names it.
_WHOLE_LINE = {
    "revenue": re.compile(
        r"(?:^|:\s*)(?:total\s+)?(?:consolidated\s+)?(?:net\s+|operating\s+)?(?:revenues?|sales)(?:,?\s+net)?$"
        r"|\btotal\s+(?:net\s+|operating\s+|consolidated\s+)?(?:revenues?|sales)(?:,?\s+net)?$",
        re.I,
    ),
    "net_income": re.compile(
        r"\bnet\s+(?:income|earnings|\(?loss\)?)(?:\s+\(loss\))?"
        r"(?:\s+(?:attributable|available)\s+(?:to|for)\s+[\w\s.,&'’-]{2,60})?$",
        re.I,
    ),
}
_THREE_MONTHS = re.compile(
    r"\b(?:three\s+months|quarters?|(?:1[23]|twelve|thirteen)\s+weeks)\b", re.I
)
_LONGER = re.compile(r"\b(?:six|nine|twelve)\s+months\b|\byear\s+to\s+date\b|\bytd\b", re.I)
_A_YEAR = re.compile(r"\b20\d\d\b")
_MONTHS = "January February March April May June July August September October November December"
_A_DAY = re.compile(rf"\b({_MONTHS.replace(' ', '|')})\s+(\d{{1,2}})\b", re.I)
WEEKS_OFF = 8  # days: a quarter counted in weeks ends on another date each year
QUARTERS_BEHIND = 3  # after that a yearly report has come out


def newer_quarters(
    conn: sqlite3.Connection, numbers: Sequence[int], item: str, every: Sequence[history.Period]
) -> list[history.Period]:
    """The quarters after the last one in SEC's figures, from the statements of income in the
    reports filed since. A statement gives each quarter beside the same one a year before, so a
    row is used only when that second figure is, to the last digit, what SEC has for it."""
    line = _WHOLE_LINE.get(item)
    if line is None or not every:
        return []
    marks = ", ".join("?" * len(numbers))
    rows = conn.execute(
        "SELECT f.accession, f.filed, p.text FROM filing_companies f JOIN paragraphs p"
        f" ON p.source_id = f.accession WHERE f.cik IN ({marks}) AND f.filed > ? AND p.marked = 0"
        " AND (f.form IN ('10-Q', '10-K') OR p.section LIKE 'Exhibit 99%')"
        " AND (p.text LIKE '%months%' OR p.text LIKE '%quarter%' OR p.text LIKE '%weeks%')"
        " ORDER BY CASE f.form WHEN '8-K' THEN 1 ELSE 0 END, f.filed, p.rowid",
        (*numbers, every[-1].filed.isoformat()),
    ).fetchall()
    out: dict[date, history.Period] = {}
    before = [p for p in every if every[-1].end < _year_on(p.end)][:QUARTERS_BEHIND]
    for old in before:
        near = _year_on(old.end)
        for accession, filed, text in rows:
            day = date.fromisoformat(filed)
            if not timedelta(0) < day - near <= timedelta(days=FILED_WITHIN):
                continue
            hit = _beside(text, line, old, near)
            if hit is not None:
                end, value = hit
                start = end - (old.end - old.start)
                out[end] = history.Period(start, end, value, day, accession, how=IN_WORDS)
                break
    return [out[d] for d in sorted(out)]


IN_WORDS = "read from the text of the filing, as SEC's figures don't have it yet"


def _year_on(day: date) -> date:
    return date(day.year + 1, day.month, min(day.day, 28 if day.month == 2 else day.day))


def _ends(text: str, near: date) -> date | None:
    """The day the quarter a statement is for ended: the first it names, when that is near one."""
    found = _A_DAY.search(text)
    if found is None:
        return None
    month = _MONTHS.lower().split().index(found.group(1).lower()) + 1
    try:
        end = date(near.year, month, int(found.group(2)))
    except ValueError:
        return None
    return end if abs((end - near).days) <= WEEKS_OFF else None


def _beside(
    text: str, line: re.Pattern[str], old: history.Period, near: date
) -> tuple[date, float] | None:
    """The end of the quarter a statement gives first and its figure, from the row that has `old`,
    the same quarter a year before, second."""
    top = _THREE_MONTHS.search(text)
    if top is None:
        return None
    longer, years = _LONGER.search(text), list(_A_YEAR.finditer(text, top.end()))[:2]
    if longer is not None and longer.start() < top.start():
        return None
    if [y.group(0) for y in years] != [str(near.year), str(old.end.year)]:
        return None
    end = _ends(text[top.end() : years[1].end()], near)
    if end is None:
        return None
    whole = [(old.start, old.end, abs(old.value), "quarter")]
    found = set()
    for label, values in parts.rows(text[years[1].end() :]):
        if len(values) < 2 or not line.search(label.strip(" :,.$")):
            continue
        if (hit := parts._match(abs(values[1]), whole)) and (values[1] < 0) == (old.value < 0):
            found.add(values[0] * hit[1])
    return (end, found.pop()) if len(found) == 1 else None
