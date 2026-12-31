"""Tags on the figures in a filing's text, so the AI can point at a number and code writes it.

A tag follows its figure: `revenues were $112.7 billion{{fig:S3.1}}`. The AI writes only the
tag. A table's bare numbers are tagged only when their unit ("in millions") is found in the
passage or just before it; without the unit "$254,098" would be read a million times too small,
so it stays untagged and can't be used.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from tearsheet.render import PlaceholderValue

_MONTH = (
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?"
    r"|Sept?(?:ember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
)
_DATE = rf"\b(?:{_MONTH}\.?\s+\d{{1,2}},\s+\d{{4}}|\d{{1,2}}\s+{_MONTH}\s+\d{{4}})\b"
_A_DAY = re.compile(rf"\b{_MONTH}\.?\s+$")
_SIZE = r"(?:trillion|billion|million|thousand)"
_NUMBER = (
    rf"(?<![\w.])(?!\({_DATE})(?P<open>\()?(?P<minus>[-−–])?(?:(?P<cur>\$)\s?)?(?P<open2>\()?"
    r"(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+)(?P<close>\))?"
    rf"(?P<unit>\s?%|\s?×|\s(?:percent(?:age\ points?)?|per\ cent|basis\ points|bps|cents?|{_SIZE}|times)\b"
    r"|\s?(?:bn|mn|tn|[BMKT])\b)?(?!\.\d|[\w,]*\d|-?[A-Za-z])"
)
# "$3.2B", "$7.5 mn": only after a dollar sign, where the letter can't mean anything else.
_SHORT_UNITS = {
    "tn": "trillion", "T": "trillion", "bn": "billion", "B": "billion",
    "mn": "million", "M": "million", "K": "thousand",
}  # fmt: skip
# "between $1.2 and $1.5 billion": the first number's unit is said once, after the last.
_UNIT_LATER = re.compile(
    r"^(?:\s*(?:,\s*(?:and|or)|,|and|or|to|through|[-–—])\s*\$?\s?[\d.,]*\d)+"
    rf"\s?(?:%|percent|basis\ points|{_SIZE}|(?:bn|mn|tn|[BMKT])\b)"
)
# Things that are counted or measured, so never in the table's millions of dollars. Shares too:
# their own scale is seldom the money's.
_COUNTED = re.compile(
    r"\b(?:lots|tractors|trucks|trailers|trips|loads|carloads|shipments|passengers|admissions|discharges"
    r"|patients?|visits|procedures|engines|motorcycles|vessels|ships|rigs|wells|seats|flights|departures|guests"
    r"|nights|drivers|physicians|students|enrollments?|licenses|franchisees|clinics|containers|tickets"
    r"|prescriptions|policies|transactions\s+processed|(?:store|club|unit|restaurant|fleet)\s+counts?|counts"
    r"|subscriptions\s+in|kilowatt|sq\.?\s+ft|board\s+feet|employees|headcount|people|associates|colleagues|stores|restaurants|locations|branches"
    r"|customers|members|subscribers|accounts|units|barrels|vehicles|aircraft|patents|warehouses"
    r"|properties|communities|hotels|rooms|beds|homes|sites|clubs|theat(?:er|re)s|dealers|days"
    r"|hours|miles|meters|gallons|tons|tonnes|ounces|pounds|contracts|shares?|number|count|volumes?"
    r"|bps|basis\s+points|[kmgt]wh?|m?boe|[mb]cfe?|mmbtu|(?:mega|giga|kilo)watts?(?:[\s-]hours?)?|square\s+(?:feet|foot|footage)|acres)\b",
    re.I,
)
# Another country's money keeps its sign: "€650 million", "C$5 billion". "US$" is a plain "$".
_FOREIGN = re.compile(
    r"(?P<sign>[€£¥₹₩]|(?<![A-Za-z])(?:US|[A-Z]{1,2})\$|\b(?:EUR|GBP|JPY|CAD|AUD|CHF|RMB|CNY|INR|KRW"
    r"|HKD|SEK|MXN|BRL|USD))\s?$"
)
_FOREIGN_AFTER = re.compile(
    r"^\s*(?:Canadian|Australian|euros?|pounds|sterling|yen|yuan|renminbi|francs?|rupees|won|pesos|reais|krone?r?|kronor"
    r"|EUR|GBP|JPY|CAD|AUD|CHF|RMB|CNY)\b",
    re.I,
)
_EACH = re.compile(r"^\s*(?:per|a|an|each|every)\s+\w", re.I)
_FIGURE = re.compile(rf"(?P<date>{_DATE})|{_NUMBER}")
_SCALE = re.compile(r"\bin\s+(thousands|millions|billions)\b", re.I)
_DOLLARS = re.compile(
    r"(?:\$|dollars?|USD)\s*(?:amounts?\s*)?in\s+(?:thousands|millions|billions)", re.I
)
TABLE_NUMBERS = 6
TABLE_SHARE = 0.3


def table_like(text: str) -> bool:
    """Whether a passage is a table's cells run together rather than prose."""
    words = text.split()
    numbers = sum(1 for w in words if any(c.isdigit() for c in w))
    return numbers >= 2 and (
        numbers / max(1, len(words)) > TABLE_SHARE
        or (numbers >= TABLE_NUMBERS and not re.search(r"[a-z)]\.\s|[a-z)]\.$", text))
    )


def scale_of(text: str, before: Sequence[str] = ()) -> tuple[str | None, bool]:
    """The one unit a table's numbers are in, and whether they are dollars. None when no unit
    is given, or more than one is ("in millions, except shares, in thousands")."""
    for candidate in (text, *before):
        found = {m.group(1).lower() for m in _SCALE.finditer(candidate)}
        if len(found) > 1:
            return None, False
        if found:
            return found.pop().rstrip("s"), bool(_DOLLARS.search(candidate))
    return None, False


# A row of money in a table whose unit doesn't say dollars but whose first row has a "$".
_MONEY = re.compile(
    r"\b(?:revenues?|sales|costs?|incomes?|loss(?:es)?|expenses?|debt|cash|tax(?:es)?|profits?|margin|assets"
    r"|liabilit(?:y|ies)|equity|borrowings?|notes|leases?|charges?|depreciation|amortization|receivables?"
    r"|payables?|inventor(?:y|ies)|investments?|proceeds|dividends|repurchases|goodwill|interest|spending"
    r"|expenditures?|payments?|commitments?|obligations?|fees|premiums?|deposits|loans|earnings|securities)\b",
    re.I,
)


def _label_of(lead: str) -> str | None:
    """A table row's label: the last words before its numbers. None when the number before this
    one has a "$" of its own."""
    words = lead[-400:].split()
    while words and not re.search(r"[A-Za-z]{2}", words[-1]):
        if "$" in words.pop():
            return None
    label: list[str] = []
    while words and len(label) < 12 and not re.search(r"\d", words[-1]):
        label.append(words.pop())
    # "13,922,820 shares Total 29,177": "shares" belongs to the number before it.
    if words and len(label) > 1 and label[-1] in ("share", "shares") and label[-2][:1].isupper():
        label.pop()
    return " ".join(reversed(label))


def _counted(lead: str, after: str) -> bool:
    """Whether a table's row is a count of things: its label is the last words before its
    numbers, however many of them come first ("Employees 49,610 47,530")."""
    unit = _COUNTED.match(after.lstrip())
    # "14,203 Employees 49,610": there the word names the next row.
    if unit and not (
        unit.group(0)[0].isupper() and re.match(r"\s+\d", after.lstrip()[unit.end() :])
    ):
        return True
    row = _label_of(lead)
    if row is None:
        return False
    # A share count's own rows: "Weighted average shares: Basic 14,948 Diluted 15,005".
    return bool(_COUNTED.search(row) or re.search(r"\b(?:basic|diluted)\W*$", row, re.I))


def _written(
    match: re.Match[str], *, table: bool, scale: str | None, dollars: bool, own: bool = False
) -> str | None:
    """The figure as code will write it, or None when it can't be used safely."""
    after = match.string[match.end() :]
    if match.group("date"):
        return " ".join(match.group("date").split())
    lead = match.string[: match.start()]
    # Half of a fraction or a date in slashes: "11 3/4%", "9/30/2026". Or cells run together.
    if lead.endswith(("/", "%")) or re.match(r"/\d|\s\d+/\d", after):
        return None
    if _FOREIGN_AFTER.match(after):
        return None
    if not match.group("cur") and _A_DAY.search(lead) and not match.group("unit"):
        return None  # "the nine months ended September 30"
    num, cur, unit = match.group("num"), match.group("cur") or "", match.group("unit") or ""
    if not unit and after.lstrip().startswith("%"):
        return None
    # "$( 154 )", "(6 %)": a table's losses, with a space or a unit inside the brackets.
    if table and re.search(r"\(\s+$", lead):
        return None
    bracketed = bool(match.group("open") or match.group("open2")) and bool(match.group("close"))
    minus = "-" if match.group("minus") == "−" or bracketed else ""
    if table and (match.group("open") or match.group("open2")) and re.match(r"\s*\)", after):
        minus = "-"
    if match.group("minus") in ("-", "–") and (table or cur):
        minus = "-"
    if not cur and (foreign := _FOREIGN.search(lead)):
        sign = foreign.group("sign")
        cur = "$" if sign in ("US$", "USD") else sign + (" " if sign.isalpha() else "")
    unit = " ".join(unit.split())
    if unit in _SHORT_UNITS:
        if not cur:
            return None
        unit = _SHORT_UNITS[unit]
    if not unit and _UNIT_LATER.match(after):
        return None
    # "(4)%" is a fall of 4%; a bare "(1)" is a footnote's number.
    if bracketed and not (cur or unit or "," in num):
        return None
    if unit:
        return f"{minus}{cur}{num}{unit if unit in '%×' else ' ' + unit}"
    if not cur and "," not in num and re.fullmatch(r"(?:19|20)\d\d", num):
        return None  # a year is written as it is
    if table:
        # Without a unit, or with one that a small number (per share, a ratio) may not share.
        if scale is None or "," not in num:
            return None
        # Money tables carry a "$" on their first row. One with none is tons, trips or stores.
        if not cur and (not (dollars or "$" in lead) or _counted(lead, after)):
            return None
        if scale != "thousand" and len(num.replace(",", "")) > 7:
            return None  # tens of trillions: the unit isn't this number's
        label = _label_of(lead)
        money = dollars or label is None or _MONEY.search(label) is not None
        return f"{minus}{cur or ('$' if money else '')}{num} {scale}"
    # Words that also hold "in millions": which of their numbers that covers isn't certain.
    if scale is not None and "," in num:
        return None
    # Some filings say "in millions" once, then write "$5,907" in every sentence. Nothing in the
    # sentence tells that from a plain $5,907, so only a price or an amount per something is kept.
    if not own and cur and not re.search(r"\.\d\d$", num) and not _EACH.match(after):
        return None
    # "Passengers (thousands) 181,053": as it stands it is a thousand times too small.
    if not cur and re.search(r"\((?:in\s+)?(?:thousands|millions|billions)\)[^.;]{0,30}$", lead):
        return None
    return f"{minus}{cur}{num}"


def tag(
    text: str,
    source_id: str,
    *,
    before: Sequence[str] = (),
    first: int = 1,
    prose: bool = False,
) -> tuple[str, list[PlaceholderValue]]:
    """The passage with a tag after each figure that may be used, and the tags' values, numbered
    from `first`. `prose` says the words are our own, so never a table's cells."""
    table = not prose and table_like(text)
    scale, dollars = scale_of(text, before) if table else scale_of(text)
    out, values, at = [], [], 0
    for match in _FIGURE.finditer(text):
        written = _written(match, table=table, scale=scale, dollars=dollars, own=prose)
        if written is None or text[: match.start()].endswith("S&P "):
            continue
        key = f"fig:{source_id}.{len(values) + first}"
        end = match.end()
        out += [text[at:end], f"{{{{{key}}}}}"]
        at = end
        values.append(PlaceholderValue(key, "text", written))
    return "".join([*out, text[at:]]), values
