"""Runs a plan's lookups and collects what they found. No AI, and nothing is written. It runs on a
thread of its own with a read-only connection, so a big search never holds the engine up."""

from __future__ import annotations

import logging
import re
import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from functools import partial
from pathlib import Path

from tearsheet.chat import compare, history, house, parts
from tearsheet.chat.index import SearchIndex
from tearsheet.chat.lookups import LEVELS, SECTIONS, Lookups
from tearsheet.chat.names import Names
from tearsheet.chat.pack import Item, Line, Pack, joined
from tearsheet.chat.plan import ASKS_FOR_PE, MAX_COMPANIES, Plan
from tearsheet.chat.stocks import Stock, whose

NOT_COVERED = "{} of the companies Tearsheet covers, which are those in the S&P 500."
# What to ask when only something not covered was named.
INSTEAD = [
    "What are the best stocks to buy?",
    "Which companies in the S&P 500 are cheap and have low debt?",
]
log = logging.getLogger(__name__)

# How many filing passages are read, and at most how many from one company.
PASSAGES = {"fast": (12, 4), "depth": (40, 8)}
# Companies set side by side in full; a ranking or a search can cover more.
SIDE_BY_SIDE = 6
FEW = 3  # companies read closely
MOST_EACH = 16
# The most tables and charts the backup answer shows of what was asked for.
MOST_ASKED = 6


# A report's parts read for "why each one".
WHY = {
    "fast": ("business", "results", "risks"),
    "depth": ("business", "results", "risks", "valuation", "trends", "news"),
}


@dataclass
class House:
    """An answer whose frame code writes: the AI adds one point for each company between
    `before` and `after`, and `why` holds code's own for any it can't."""

    before: list[Line] = field(default_factory=list)
    stocks: list[Stock] = field(default_factory=list)
    items: list[Item] = field(default_factory=list)
    why: dict[int, Line] = field(default_factory=dict)
    after: list[Line] = field(default_factory=list)
    follow: list[str] = field(default_factory=list)
    # The report's own sentence for and against each company, for a reason that gives one side.
    sides: dict[int, dict[str, Line]] = field(default_factory=dict)

    def other_side(self, cik: int, text: str) -> Line | None:
        """The side a reason leaves out, in the report's words."""
        sides = self.sides.get(cik, {})
        for stance in ("negative", "positive"):
            if stance in sides and not house.gives(stance, text):
                if _same(sides[stance], text):
                    return None  # the same thing in other words
                return sides[stance]
        return None


@dataclass
class Gathered:
    pack: Pack
    house: House | None = None
    # For an answer the AI writes: code's own, shown when none of the AI's can be.
    plain: list[Line] = field(default_factory=list)
    # The tables and charts looked up for this question.
    asked: set[str] = field(default_factory=set)
    follow: list[str] = field(default_factory=list)


# Words two sentences about a company share whatever they say.
_SAID_BY_ALL = frozenset(
    "about against also company earnings from growth have higher income into lower margin more most"
    " operating over period profit quarter reported results revenue sales scores strong than that"
    " their them they this which with year years".split()
)


def _same(side: Line, text: str) -> bool:
    """Whether a report's sentence says what a reason has said already: three words in a row, or
    three of the words that are particular to it."""

    def telling(said: str) -> set[str]:
        return {w for w in re.findall(r"[a-z]+", said.casefold()) if len(w) >= 4} - _SAID_BY_ALL

    named = telling(side.label or "")
    return bool(_threes(side.text) & _threes(text)) or (
        len((telling(side.text) & telling(text)) - named) >= 3
    )


def _threes(text: str) -> set[tuple[str, ...]]:
    """Every three words in a row that say what a sentence is about ("medical care ratio")."""
    words = [w.casefold() for w in re.findall(r"[A-Za-z]+", text)]
    runs = zip(words, words[1:], words[2:], strict=False)
    return {r for r in runs if all(len(w) >= 4 for w in r)}


def about_profit(question: str) -> bool:
    """Whether a question about a part of a business is about what it makes, not what it sells."""
    return (
        re.search(
            r"\b(?:(?:los(?:e|es|ing|t)|mak(?:e|es|ing)|made|burn(?:s|ing)?)\s+(?:\w+\s+)?(?:money|cash)"
            r"|loss(?:es)?|profits?|profitable|income|earnings)\b",
            question,
            re.I,
        )
        is not None
    )


def newest_results(look: Lookups, cik: int) -> list[Line]:
    """A company's sales and profit in the newest quarter filed, in code's own words."""
    before = len(look.pack.blocks)
    look.filed_history(cik, ["revenue", "net_income"], by="quarter")
    return [
        Line("fact", b.words.replace("**", ""), list(b.source_ids), style="point", label=label)
        for label, b in zip(("Sales", "Profit"), look.pack.blocks[before:], strict=False)
        if b.words
    ]


def newest_quarter(look: Lookups, cik: int) -> list[Line]:
    """`newest_results` under a heading that is true of them: SEC's figures can stop at an earlier
    quarter than the newest report filed."""
    said = newest_results(look, cik)
    since = look.report_since(cik) if said else None
    if since is None:
        return [Line("head", "The newest quarter filed"), *said] if said else []
    note = (
        f"A newer report was filed on {since}, and SEC's figures don't have all of its totals yet."
        " Each figure here says which quarter it is for."
    )
    return [Line("head", "The latest quarterly figures here"), *said, Line("note", note)]


def read_only(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def watched(conn: sqlite3.Connection) -> list[int]:
    from tearsheet.watchlist import _WATCHED

    return [int(r[0]) for r in conn.execute(_WATCHED)]


def scope_of(plan: Plan, names: Names, conn: sqlite3.Connection) -> tuple[list[int] | None, str]:
    """The companies a ranking or a search covers, with how to say it. None is every company."""
    if plan.ciks:
        return list(plan.ciks), f"the {len(plan.ciks)} companies asked about"
    if plan.scope == "watchlist":
        return watched(conn), "your watchlist"
    if plan.scope == "sector" and plan.sector:
        members = names.holdings.sector_members(plan.sector)
        return [c.cik for c in members], f"S&P 500 {plan.sector} companies"
    return None, "the S&P 500"


def _screened(plan: Plan, names: Names, conn: sqlite3.Connection) -> tuple[list[int], str]:
    if plan.scope == "watchlist":
        return watched(conn), "companies on your watchlist"
    if plan.own and (mine := watched(conn)):
        return mine, "companies on your watchlist"
    if plan.sector:
        members = names.holdings.sector_members(plan.sector)
        return [c.cik for c in members], f"{plan.sector} companies in the S&P 500"
    return [c.cik for c in names.holdings.companies()], "companies in the S&P 500"


def _show(block: compare.Block | None) -> list[Line]:
    return [] if block is None else [Line("show", block.title, list(block.source_ids), block.id)]


def frame(look: Lookups, plan: Plan, question: str, conn: sqlite3.Connection, mode: str) -> House:
    """The whole of an answer but the reasons: the straight answer, the tables and charts, what
    would change it and what to be careful about."""
    out = House()
    screen: compare.Screen | None = None
    if plan.ciks:
        out.stocks = [look.stock(c) for c in plan.ciks[:SIDE_BY_SIDE]]
    else:
        ciks, among = _screened(plan, look.names, conn)
        if plan.want:
            met = look.sifted(ciks, plan.want, among)
            ciks = met.ciks
            among = f"{among} that {met.meets}"
            if not ciks:
                block = look.pack.blocks[-1]
                if plan.want.untested:
                    out.before.append(Line("note", house.left_out(plan.want.untested)))
                out.before += [
                    Line("fact", block.words, list(block.source_ids), style="lead"),
                    *_show(block),
                ]
                return out
        side = "" if plan.parts else plan.side
        screen = compare.screen(
            look,
            ciks,
            among,
            side=side,
            parts=plan.parts,
            count=plan.count,
            only=plan.only,
            hardly_any_debt=plan.hardly_any_debt,
        )
        out.stocks = screen.picks
        look.pack.searched.append(
            f"Looked through {screen.covered:,} {among}; {screen.rated:,} have a rating."
        )
    out.items = items = [compare.source(look, s) for s in out.stocks]
    if screen is not None:
        first = house.screen_lead(screen, items)
        first = house.opened(first, question, [], own=plan.own)
        if plan.want.untested:
            said_first = house.left_out(plan.want.untested)
            first.text = f"**{said_first}** {first.text.replace('**', '')}"
        out.before.append(first)
        if plan.guessed:
            out.before.append(Line("note", f"No company was named, so this looks at all {among}."))
    else:
        first = house.named_lead(out.stocks, items, question, buying=True)
        out.before.append(house.opened(first, question, out.stocks))
        if plan.dividend and (pays := compare.dividends(look, out.stocks)) is not None:
            block, said = pays
            out.before += [said, *_show(block)]
        out.before += house.averaging(question) + house.all_in_one(question)
        out.before += [Line("note", said) for said in look.pack.missing]
        if len(plan.ciks) > SIDE_BY_SIDE:
            out.before.append(
                Line("note", f"Only the first {SIDE_BY_SIDE} companies are set out here.")
            )
    answered = plan.ciks and house.their_own(question)  # the first lines say it already
    if house.about_me(question) and not plan.own and not answered:
        out.before.append(Line("note", house.NOT_KNOWN))
    if not out.stocks:
        return out
    if screen is None:
        columns = ["rating", "score", "price", "year", "margin", "pe"]
    elif screen.parts:
        columns = ["rating", "score", "price", "pe"]
    elif all(s.rating == screen.side for s in out.stocks):
        columns = ["score", "price", "year", "pe", "middle"]
    else:
        columns = ["rating", "score", "price", "year", "pe"]
    out.before += _show(
        compare.table(look, out.stocks, items, columns, parts=screen.parts if screen else ())
    )
    if plan.want and {t.name for t in plan.want.tests} - {"pe", "year_change"}:
        out.before += _show(look.pack.blocks[0])  # what each met
    year = compare.year_chart(look, out.stocks, items)
    if screen is None:
        out.before += _show(compare.ranges(look, out.stocks, items))
        out.after += _show(compare.score_parts(look, out.stocks, items)) + _show(year)
        if len(plan.ciks) == 1 and (newest := newest_quarter(look, plan.ciks[0])):
            out.after += newest
        out.after += house.changes(out.stocks, items)
    else:
        out.before += _show(year)
    # For the AI to read: what each report says about the business, its results and its risks.
    for s in out.stocks:
        if s.report_id is not None:
            for section in WHY[mode]:
                look.report_section(s.cik, section)
    for s, item in zip(out.stocks, items, strict=True):
        out.why[s.cik] = house.why(look, s, item)
        out.sides[s.cik] = house.sides(look, s)
    held = [compare.source(look, s) for s in (screen.held if screen else [])]
    shown = screen is None or "middle" in columns
    out.after += house.careful(look, out.stocks, items, screen, held, ranges=shown)
    if screen is not None and (moved := house.movers(look, screen, question)) is not None:
        out.after.append(moved)
    out.follow = house.follow_ups(look, out.stocks, screen)
    return out


def gather(
    db_path: Path,
    raw_dir: Path,
    plan: Plan,
    question: str,
    *,
    now: datetime,
    mode: str = "fast",
    index_path: Path | None = None,
    asked: Sequence[str] = (),
) -> Gathered:
    """`asked` holds the questions before it in the chat, which aren't suggested again."""
    conn = read_only(db_path)
    index: SearchIndex | None = None
    look: Lookups | None = None
    try:
        names, pack = Names(conn), Pack()
        look = Lookups(conn, raw_dir, names, pack, now=now)
        look.question = question
        for text in plan.unknown:
            if several := names.could_be(text):
                pack.miss(
                    f"“{text}” could be more than one company here, such as {joined(several[:3])}."
                    " Ask again with the full name."
                )
                continue
            pack.miss(NOT_COVERED.format(f"“{text}” isn’t one"))
        if plan.kind == "advice":
            made = frame(look, plan, question, conn, mode)
            return Gathered(pack, made, follow=_new(look, made.follow, [question, *asked]))
        if plan.kind != "data":
            return Gathered(pack)
        if {"search_filings", "history", "segments"} & set(plan.lookups):
            index = look.index = SearchIndex(db_path, index_path)
            index.catch_up()
        scope, among = scope_of(plan, names, conn)
        if plan.want.untested and not plan.ciks:
            pack.miss(house.left_out(plan.want.untested))
        if (
            len(plan.ciks) in (1, 2)
            and "segments" not in plan.lookups
            and _HOW_BIG.search(question)
        ):
            _guarded(look, "segments", lambda: _part_named(look, plan, question))
        for name in plan.lookups:
            _guarded(look, name, partial(_run, look, name, plan, scope, among, mode))
        if plan.ciks and "overview" not in plan.lookups and "filter" not in plan.lookups:
            # Always at hand, so an answer about a company is never left without a figure.
            _overview(look, plan.ciks)
        return Gathered(
            pack,
            plain=_plain(look, plan, question),
            asked={b.id for b in _asked_for(look, plan)},
            follow=_new(look, _follow(look, plan), [question, *asked]),
        )
    finally:
        if index is not None:
            index.close()
        if look is not None:
            look.close()
        conn.close()


def _guarded(look: Lookups, name: str, run: Callable[[], None]) -> None:
    try:
        run()
    except Exception:  # noqa: BLE001 - the others can still answer
        log.exception("a lookup for a question failed: %s", name)
        look.pack.miss("Part of this couldn’t be looked up. The reason is in the engine log.")


# About the size of something, which a part of the business can have (AWS, the iPhone).
_HOW_BIG = re.compile(
    r"\b(?:sales|revenues?|profits?|income|grow\w*|grew|how\s+(?:much|big|fast|well|is|are|has|have|did)|doing)\b",
    re.I,
)


def _part_named(look: Lookups, plan: Plan, question: str) -> None:
    """The split of a company's sales that has a part the question names in full."""
    text = question
    for start, end, _ in sorted(look.names.spans(question), reverse=True):
        text = f"{text[:start]} {text[end:]}"
    for cik in plan.ciks:
        fin = look._facts_of(cik)
        if fin is None:
            continue
        ways = parts.splits(look.conn, look.names.with_old([cik]), fin)
        if any(parts.named_whole(w, text) for w in ways) or parts.about_places(text):
            look.taken_apart(cik, text, by="quarter" if re.search(r"\bquarter", text, re.I) else "")


def _those(among: str) -> str:
    """The companies a scope covers, for "17 of the 60 …"."""
    if among == "the S&P 500":
        return "companies in the S&P 500"
    if among == "your watchlist":
        return "companies on your watchlist"
    if among.startswith("S&P 500 "):
        return f"{among[8:]} in the S&P 500"
    return among.removeprefix("the ").lstrip("0123456789 ")


def _key_figures(look: Lookups, stocks: Sequence[Stock]) -> list[Item]:
    """The key figures every answer about a company has at hand (`_overview`)."""
    return [i for s in stocks for i in look.pack.items if i.title == compare.title(look, s)]


def _asked_for(look: Lookups, plan: Plan) -> list[compare.Block]:
    """The tables and charts looked up for this question, not the key figures every one gets."""
    stocks = [look.stock(c) for c in plan.ciks[:SIDE_BY_SIDE]]
    whose = {i.id for i in _key_figures(look, stocks)}
    return [
        b
        for b in look.pack.blocks
        if b.kind != "passage" and not (b.source_ids and set(b.source_ids) <= whose)
    ]


def _with_words(blocks: Sequence[compare.Block]) -> list[Line]:
    """Each table or chart after its figures in words, the first of which is the answer."""
    out: list[Line] = []
    for block in blocks:
        if block.words:
            style = None if any(x.style == "lead" for x in out) else "lead"
            out.append(Line("fact", block.words, list(block.source_ids), style=style))
        out += _show(block)
    return out


def _plain(look: Lookups, plan: Plan, question: str) -> list[Line]:
    """What is saved, set out by code: first what the question asked for, then the pages found,
    then the companies' key figures and reasons."""
    if not plan.ciks:
        return _with_words(look.pack.blocks[:3])
    stocks = [look.stock(c) for c in plan.ciks[:SIDE_BY_SIDE]]
    items = _key_figures(look, stocks)
    whose = {i.id for i in items}
    shown = [b for b in look.pack.blocks if set(b.source_ids) and set(b.source_ids) <= whose]
    first = _with_words(_asked_for(look, plan)[:MOST_ASKED])
    if "method" in plan.lookups:
        first = [house.named_lead(stocks, items, question), *first]
        for line in first[1:]:
            line.style = None if line.style == "lead" else line.style
    if "rating_rules" in plan.lookups:
        first += house.changes(stocks, items)
        first += [line for b in shown if b.kind == "ranges" for line in _show(b)]
    if "track_record" in plan.lookups:
        first += house.track_record(look.pack.items)
    passages = [b for b in look.pack.blocks if b.kind == "passage"][:3]
    if passages:
        first += [Line("head", "What the filings say"), *(x for b in passages for x in _show(b))]
    if first:
        first.append(Line("head", "Where things stand"))
    if not first and ASKS_FOR_PE.search(question):
        first = [house.price_to_earnings(stocks, items), *_show(shown[0] if shown else None)]
        shown = shown[1:]
        first.append(Line("head", "Where things stand"))
    lead = house.named_lead(stocks, items, question)
    if any(x.style == "lead" for x in first):
        lead.style = None
    return [
        *first,
        lead,
        *(line for b in shown[:2] for line in _show(b)),
        *(house.why(look, s, i) for s, i in zip(stocks, items, strict=True)),
    ]


def _new(look: Lookups, follow: Sequence[str], asked: Sequence[str]) -> list[str]:
    """The suggestions that aren't a question already asked, however it named the company:
    "the biggest risks for Micron" is "the biggest risks for Micron Technology"."""

    def words(text: str) -> set[str]:
        for start, end, cik in reversed(look.names.spans(text)):
            text = f"{text[:start]}{cik}{text[end:]}"
        return set(re.findall(r"\w+", text.casefold()))

    before = [words(a) for a in asked]
    return [f for f in follow if not any(words(f) <= b for b in before)]


def _follow(look: Lookups, plan: Plan) -> list[str]:
    if not plan.ciks:
        meant = [look.names.close(text) for text in plan.unknown]
        return [f"Should I buy {name}?" for name in meant if name] + (
            list(INSTEAD) if plan.unknown else []
        )
    return house.follow_ups(look, [look.stock(c) for c in plan.ciks[:SIDE_BY_SIDE]], None)


def _run(
    look: Lookups, name: str, plan: Plan, scope: Sequence[int] | None, among: str, mode: str
) -> None:
    ciks = plan.ciks or (list(scope or []) if plan.scope == "watchlist" else [])
    few = ciks[:SIDE_BY_SIDE]
    if name == "overview":
        _overview(look, few)
    elif name == "reports":
        look.reports(few)
    elif name == "report_section":
        for cik in few:
            for section in [s for s in SECTIONS if s in plan.sections]:
                look.report_section(cik, section)
    elif name == "changes":
        for cik in few:
            look.changes(cik)
    elif name == "metrics" and ciks:
        # For one or two measures of a few companies, also what they were worked out from: "which
        # has less debt?" wants the dollars as well as the ratio.
        close_up = plan.inputs or (0 < len(plan.measures) <= 3 and len(ciks) <= SIDE_BY_SIDE)
        look.metrics(ciks[:MAX_COMPANIES], plan.measures or None, inputs=close_up)
    elif name == "rank" and plan.measures:
        covered = list(scope) if scope is not None else _index_members(look, plan.measures[0])
        look.rank(
            plan.measures[0],
            covered,
            highest=plan.highest,
            count=plan.count,
            among=among,
            both=plan.both,
        )
    elif name == "filter":
        who = list(scope) if scope is not None else _index_members(look, "")
        look.sifted(who, plan.want, _those(among))
    elif name == "method":
        look.method()
    elif name == "segments":
        profit = about_profit(plan.question)
        for cik in few[:FEW]:
            quarter = re.search(r"\bquarter", plan.question, re.I)
            if not look.taken_apart(
                cik, plan.question, by="quarter" if quarter else "", profit=profit
            ):
                # The amount may still be there in words.
                if parts.about_places(plan.question) and "search_filings" not in plan.lookups:
                    words = [m.group(0) for m in parts.PLACE.finditer(plan.question)][:3]
                    look.search_filings(
                        [*(f"revenue {w}" for w in words), "revenue by geographic region"],
                        ciks=[cik],
                        limit=4,
                    )
                if not profit or parts.about_places(plan.question):
                    look.pack.miss(
                        f"No split of {whose(look.label(cik))} sales that adds up to its filed"
                        " total was found in its newest filings."
                    )
    elif name == "history":
        if len(few) > 1:
            for item in plan.items[:3]:
                # "Who is growing faster and who has more debt": the growth is of the sales.
                grew = plan.grew and (item not in history.BALANCES or len(plan.items) == 1)
                look.together(few, item, by=plan.by, since=plan.start, grew=grew)
        for cik in few:
            look.filed_history(cik, plan.items, by=plan.by, since=plan.start, last=plan.last)
        for cik in few if len(few) <= FEW else ():
            look.reasons(cik, plan.items, by=plan.by)
    elif name == "prices" and few:
        look.prices(few, plan.span)
    elif name == "rating_rules":
        for cik in few:
            look.rating_rules(cik)
    elif name == "watchlist":
        look.watchlist()
    elif name == "track_record":
        look.track_record(few)
    elif name == "search_filings":
        limit, each = PASSAGES[mode]
        wide = scope is None or len(scope) > FEW
        if not wide and scope:  # one company is read deeper than each of three
            each = max(each, min(MOST_EACH, limit // len(scope)))
        look.search_filings(
            plan.terms,
            ciks=scope,
            forms=plan.forms,
            sections=plan.filing_parts,
            since=plan.since,
            until=plan.until,
            limit=limit,
            per_company=(2 if mode == "fast" else 4) if wide else each,
        )
    if len(ciks) > SIDE_BY_SIDE and name not in ("metrics", "rank", "search_filings", "watchlist"):
        look.pack.miss(
            f"Only the first {SIDE_BY_SIDE} of {len(ciks)} companies were looked at for this."
        )


def _overview(look: Lookups, ciks: Sequence[int]) -> None:
    """The companies' key figures side by side, with every chart they allow."""
    stocks = [look.stock(c) for c in ciks[:SIDE_BY_SIDE]]
    if not stocks:
        return
    items = [compare.source(look, s) for s in stocks]
    columns = ["rating", "score", "price", "year", "margin", "pe"]
    compare.table(look, stocks, items, columns)
    compare.year_chart(look, stocks, items)
    compare.ranges(look, stocks, items)
    compare.score_parts(look, stocks, items)


def _index_members(look: Lookups, measure: str) -> list[int]:
    members = [c.cik for c in look.names.holdings.companies()]
    if measure not in LEVELS:
        return members
    # A report's own figures: only companies with one have them.
    return members
