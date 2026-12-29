"""Total debt from the lines a company files (design item 22).

There is no one tag for total debt. Companies file it as a long-term line and a current one, as
one total, or note by note under names of their own, and some file one line under two tags. This
picks lines dated at one balance sheet and adds each only once.

Finance leases are debt; operating leases are counted on their own. About half the companies that
have finance leases already keep them inside a debt line, so they are added only when they are not
(`finance_leases`).

It was checked against the balance sheets printed in the companies' own reports, and the finance
leases against the line each company's report says they are in.
"""

from __future__ import annotations

Line = tuple[str, float]  # a tag and its value

# The long-term line, without the part due within a year.
LONG_TERM = ("LongTermDebtNoncurrent", "LongTermDebtAndCapitalLeaseObligations")
CONVERTIBLE = ("ConvertibleLongTermNotesPayable", "ConvertibleDebtNoncurrent")
# Long-term lines by the kind of debt, for a company that files no single long-term line.
LONG_TERM_KINDS = (
    "SeniorLongTermNotes",
    "LongTermNotesPayable",
    "LongTermNotesAndLoans",
    "UnsecuredLongTermDebt",
    "OtherLongTermDebtNoncurrent",
    "LongTermLoansPayable",
    "LongTermLineOfCredit",
    *CONVERTIBLE,
)
# Everything due within a year.
CURRENT = "DebtCurrent"
# The part of long-term debt due within a year.
CURRENT_PART = (
    "LongTermDebtCurrent",
    "LongTermDebtAndCapitalLeaseObligationsCurrent",
    "OtherLongTermDebtCurrent",
    "NotesPayableCurrent",
    "NotesAndLoansPayableCurrent",
    "ConvertibleDebtCurrent",
    "ConvertibleNotesPayableCurrent",
    "SecuredDebtCurrent",
    "UnsecuredDebtCurrent",
    "SeniorNotesCurrent",
)
COMMERCIAL_PAPER = "CommercialPaper"
SHORT_TERM = (
    "ShortTermBorrowings",
    COMMERCIAL_PAPER,
    "ShortTermBankLoansAndNotesPayable",
    "OtherShortTermBorrowings",
    "LinesOfCreditCurrent",
    "LoansPayableCurrent",
)
# All the debt in one figure.
WHOLE = ("DebtLongtermAndShorttermCombinedAmount", "DebtAndCapitalLeaseObligations")
# Long-term debt with its current part.
LONG_TERM_TOTAL = (
    "LongTermDebt",
    "LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities",
)
# Debt by kind, current part and all: how real estate companies and homebuilders file it.
NOTES_PAYABLE = "NotesPayable"
KINDS = (
    "SeniorNotes",
    "UnsecuredDebt",
    "SecuredDebt",
    NOTES_PAYABLE,
    "LoansPayable",
    "OtherNotesPayable",
    "LineOfCredit",
    "ConvertibleNotesPayable",
    "ConvertibleDebt",
    "OtherBorrowings",
)
INSIDE_NOTES_PAYABLE = (
    "SeniorNotes",
    "OtherNotesPayable",
    "ConvertibleNotesPayable",
    "ConvertibleDebt",
)
DEBT_TAGS = (
    *LONG_TERM,
    *LONG_TERM_KINDS,
    CURRENT,
    *CURRENT_PART,
    *SHORT_TERM,
    *WHOLE,
    *LONG_TERM_TOTAL,
    *KINDS,
)
ALL_LONG_TERM = (*LONG_TERM, *LONG_TERM_KINDS)
LEASES = "FinanceLeaseLiability"
LEASES_LONG_TERM = "FinanceLeaseLiabilityNoncurrent"
LEASES_CURRENT = "FinanceLeaseLiabilityCurrent"
LEASE_TAGS = (LEASES, LEASES_LONG_TERM, LEASES_CURRENT)


def total(lines: list[Line]) -> float:
    return sum(value for _, value in lines)


def _same(a: float, b: float, within: float = 0.01) -> bool:
    return abs(a - b) <= within * max(abs(a), abs(b))


def _filed(at: dict[str, float], tags: tuple[str, ...]) -> list[Line]:
    return [(t, at[t]) for t in tags if t in at]


def _largest(lines: list[Line]) -> list[Line]:
    """The largest of several tags for the same debt, which holds the others."""
    return [max(lines, key=lambda line: line[1])] if lines else []


def _due_within_a_year(at: dict[str, float]) -> list[Line]:
    part, short = _largest(_filed(at, CURRENT_PART)), _largest(_filed(at, SHORT_TERM))
    whole = _filed(at, (CURRENT,))
    if whole:
        # "Current debt" sometimes tags only the short-term loans in it.
        return part if part and part[0][1] > whole[0][1] else whole
    if part and short:
        if _same(part[0][1], short[0][1]):  # one line under two tags
            return part
        paper = at.get(COMMERCIAL_PAPER, 0.0)
        if paper and short[0][0] != COMMERCIAL_PAPER and _same(short[0][1], part[0][1] + paper):
            return short  # the short-term figure already holds both
    return part + short


def debt_lines(at: dict[str, float]) -> tuple[list[Line], bool]:
    """The lines that add up to total debt, from the debt tags' values at one balance sheet
    date, and whether they cover all of it (False: only debt due within a year is filed)."""
    now = _due_within_a_year(at)
    long_term, convertible = _filed(at, LONG_TERM)[:1], _filed(at, CONVERTIBLE)[:1]
    if long_term:
        # Convertible notes larger than the long-term line can't be inside it.
        if convertible and convertible[0][1] > long_term[0][1]:
            long_term = long_term + convertible
        return long_term + now, True

    # No long-term line: the fullest of the other ways the same debt is filed.
    ways: list[list[Line]] = []
    kinds: list[Line] = []
    for tag, value in _filed(at, LONG_TERM_KINDS):
        if not any(_same(value, other, 0.001) for _, other in kinds):
            kinds.append((tag, value))
    if kinds:
        ways.append(kinds + now)
    long_total = _filed(at, LONG_TERM_TOTAL)[:1]
    if long_total:
        # "LongTermDebt" normally holds its current part. With no long-term line of any kind
        # beside it, it is that line itself, and what is due within a year is on top.
        alone = long_total[0][0] == "LongTermDebt" and not kinds
        ways.append(long_total + (now if alone else _largest(_filed(at, SHORT_TERM))))
    whole = _filed(at, WHOLE)[:1]
    if whole:
        beside = convertible if convertible and convertible[0][1] > 1.01 * whole[0][1] else []
        ways.append(whole + beside)
    if ways:
        return max(ways, key=total), True

    by_kind = dict(_filed(at, KINDS))
    if not by_kind:
        return now, False
    if NOTES_PAYABLE in by_kind:
        notes = by_kind[NOTES_PAYABLE]
        inside = [t for t in INSIDE_NOTES_PAYABLE if t in by_kind]
        if sum(by_kind[t] for t in inside) <= 1.02 * notes:
            for t in inside:
                del by_kind[t]
        split = [by_kind.get("UnsecuredDebt"), by_kind.get("SecuredDebt")]
        if None not in split and _same(sum(v or 0.0 for v in split), notes, 0.05):
            del by_kind["UnsecuredDebt"], by_kind["SecuredDebt"]
    lines = list(by_kind.items())
    if CURRENT in at:
        return lines + now, True
    # Commercial paper is usually backed by the credit line and filed inside it.
    if at.get(COMMERCIAL_PAPER) and not by_kind.get("LineOfCredit"):
        lines.append((COMMERCIAL_PAPER, at[COMMERCIAL_PAPER]))
    return lines, True


def finance_leases(
    leases: dict[str, float], used: list[str], both: dict[str, float] | None
) -> Line | None:
    """The finance leases to add to the debt lines used, or None when those already hold them.

    The name of a line says so ("...AndCapitalLeaseObligations"). A long-term line can hold them
    without saying it: `both` is that line under its two names, with leases and without, at the
    last balance sheet that filed both. One value under both names means they are inside."""
    total = leases.get(LEASES)
    if total is None:
        total = leases.get(LEASES_LONG_TERM, 0.0) + leases.get(LEASES_CURRENT, 0.0)
    if total <= 0:
        return None
    inside = [t for t in used if "CapitalLeaseObligations" in t]
    if any(t != "LongTermDebtAndCapitalLeaseObligationsCurrent" for t in inside):
        return None
    if (
        used[:1] == [LONG_TERM[0]]
        and both
        and _same(both[LONG_TERM[0]], both[LONG_TERM[1]], 0.0005)
    ):
        return None
    if inside and leases.get(LEASES_LONG_TERM) is not None:
        return LEASES_LONG_TERM, leases[LEASES_LONG_TERM]  # the current part is already in
    return LEASES, total
