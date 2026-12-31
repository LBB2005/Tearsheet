"""Companies side by side: the source the AI reads about each one, and the tables and charts the
reader sees. Every number comes from one `Stock` (stocks.py), so they always agree."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from tearsheet.chat.lookups import Lookups, day
from tearsheet.chat.pack import Block, Figure, Item, Line, joined
from tearsheet.chat.stocks import PARTS, Stock, plain, signed
from tearsheet.render import format_value

SCORE_NOTE = "Score is out of a hundred, against similar companies."
DEBT_NOTE = (
    "The low debt score is against similar companies too, so a high one doesn't mean no debt. Net"
    " debt to EBITDA is the debt itself, less cash, against yearly earnings before interest, tax and"
    " write-downs."
)
MOVED_NOTE = (
    "Parts are worked out again with Tearsheet's newer rules, so they can differ from the report."
)
# Companies in one table, and the most one chart can show without its lines running together.
MOST_ROWS = 10
MOST_LINES = 5


def score_words(stock: Stock) -> str:
    return "not available" if stock.score is None else str(stock.score)


def rating_words(stock: Stock) -> str:
    return stock.rating or ("no rating" if stock.report_id else "no report")


def pe_cell(stock: Stock) -> str:
    return "made a loss" if stock.loss else f"{stock.pe_number()}×" if stock.pe else "not available"


def closing(stocks: Sequence[Stock]) -> str:
    """The day or days the prices are from."""
    days = sorted({s.price_day for s in stocks if s.price_day is not None})
    if not days:
        return "No prices are saved for these."
    if len(days) == 1:
        return f"Closing prices on {day(days[0])}."
    late = [s for s in stocks if s.price_day is not None and s.price_day != days[-1]]
    return f"Closing prices on {day(days[-1])}, except " + ", ".join(
        f"{s.name} ({day(s.price_day)})" for s in late if s.price_day
    ) + "."  # fmt: skip


def title(look: Lookups, stock: Stock) -> str:
    return f"{look.label(stock.cik)}: key figures"


def source(look: Lookups, stock: Stock) -> Item:
    """What is saved on one company, a labelled line each."""
    look._in_play(stock.cik)
    lines: list[Any] = []
    if stock.rating is not None:
        lines.append(
            f"Rated {stock.rating} by Tearsheet's rules in the report of {day(stock.made or '')}."
            " The rating is against similar companies over the next 12 months."
        )
    elif stock.report_id is not None:
        lines.append(f"The report of {day(stock.made or '')} gave no rating.")
    else:
        lines.append("There is no Tearsheet report yet, so there is no rating, score or range.")
    if stock.capped and stock.uncapped:
        lines.append(
            f"Its numbers alone would give a {stock.uncapped}, but a red flag holds it at Hold."
        )
    for label, why in stock.flags:
        lines.append(f"Red flag: {label}. {why}. A red flag blocks a Buy.")
    if stock.risk_changed:
        lines.append(
            (
                "Its yearly filing's risk section against the year before",
                [
                    Figure("changed", "text", stock.risk_changed[0]),
                    Figure("red-flag line", "text", stock.risk_changed[1]),
                ],
            )
        )
    if stock.score is not None:
        lines.append(
            Figure("Score against similar companies, higher is better", "count", stock.score)
        )
    if stock.parts:
        lines.append(
            (
                "What is behind the score, higher is better",
                [Figure(PARTS[k].lower(), "count", v) for k, v in stock.parts.items()],
            )
        )
    if stock.price is not None and stock.price_day is not None:
        lines.append(
            (f"Last close, {day(stock.price_day)}", [Figure("price", "price", stock.price)])
        )
    if stock.day_change is not None:
        lines.append(("Over the last trading day", [Figure("change", "percent", stock.day_change)]))
    if stock.year_change is not None:
        lines.append(("Over the past year", [Figure("change", "percent", stock.year_change)]))
    if stock.margin is not None:
        lines.append(
            Figure("Operating margin (the share of sales kept as operating profit)", "percent",
                   stock.margin)
        )  # fmt: skip
    if stock.loss:
        lines.append("It made a loss over its last twelve months, so it has no P/E.")
    elif stock.pe is not None:
        lines.append(
            Figure("Price against its yearly profit per share (P/E)", "text",
                   f"{stock.pe_number()} times")
        )  # fmt: skip
        if stock.eps_year and stock.eps_filed:
            lines.append(
                (
                    f"That profit per share is for the year ended {day(stock.eps_year)}, from the"
                    f" yearly filing of {day(stock.eps_filed)}",
                    [Figure("diluted earnings per share", "price", stock.eps)],
                )
            )
    if stock.has_range:
        assert stock.to_middle is not None
        way = "below" if stock.to_middle < 0 else "above"
        lines.append(
            (
                "Tearsheet's 12-month price range",
                [
                    Figure("low", "price", stock.low),
                    Figure("middle", "price", stock.middle),
                    Figure("high", "price", stock.high),
                ],
            )
        )
        lines.append(
            Figure(f"The middle of that range is {way} today's price by", "text",
                   plain(stock.to_middle))
        )  # fmt: skip
    elif stock.range_fault:
        lines.append(f"Its price range is left out: {stock.range_fault}.")
    lines += _turning_points(stock)
    item = look.pack.add_figures(
        title(look, stock),
        lines,
        ciks=[stock.cik],
        report_id=stock.report_id,
        date=stock.price_day.isoformat() if stock.price_day else stock.made,
    )
    if stock.blocked_below is not None:
        # For the reader and code's own sentence only: the AI could repeat it without the flag.
        item.text += f"\nWith no red flag it would be a Buy below {format_value('price', stock.blocked_below)}."
    return item


def _turning_points(s: Stock) -> list[Any]:
    """The prices that would change the rating. None does while a red flag stands."""
    if s.rating is None:
        return []
    out: list[Any] = []
    if s.flags:
        return ["While the red flag stands, no price would change the rating from Hold."]
    if s.buy_below is not None and s.rating != "Sell":
        text = (
            "The price above which it falls back to a Hold, with everything else as it is"
            if s.rating == "Buy"
            else "The price below which it turns a Buy, with everything else as it is"
        )
        out.append((text, [Figure("price", "price", s.buy_below)]))
    if s.sell_above is not None and s.rating != "Buy":
        text = (
            "The price below which it moves up to a Hold, with everything else as it is"
            if s.rating == "Sell"
            else "The price above which it turns a Sell, with everything else as it is"
        )
        out.append((text, [Figure("price", "price", s.sell_above)]))
    return out or ["No price alone would change the rating."]


def _middle(stock: Stock) -> str:
    return "left out" if stock.range_fault else signed(stock.to_middle)


def dividends(look: Lookups, stocks: Sequence[Stock]) -> tuple[Block, Line] | None:
    """What each company pays its shareholders, and what that is worth at today's price."""
    rows, items, yields = [], [], []
    for s in stocks:
        paid = look.dividend(s)
        if paid is None:
            rows.append([s.name] + ["not available"] * 4)
            continue
        figures = [
            Figure("dividend for each share", "price", paid.each),
            Figure("that dividend against today's price", "percent", paid.rate),
            Figure("dividends paid in all", "amount", paid.total),
            Figure("share of the year's profit paid out as dividends", "percent", paid.of_profit),
        ]
        rows.append(
            [s.name, *(f.written() if f.value is not None else "not available" for f in figures)]
        )
        items.append(
            look.pack.add_figures(
                f"{look.label(s.cik)}: dividend",
                [
                    (f"The year ended {day(paid.year)}, as filed with SEC", figures),
                    "A past dividend is no promise of the next one.",
                ],
                ciks=[s.cik],
                date=paid.year.isoformat(),
            )
        )
        if paid.rate is not None:
            yields.append((paid.rate, s.name))
    if not items:
        return None
    block = look.pack.add_block(
        "table",
        "Dividends",
        {
            "columns": ["Stock", "Per share", "Yearly yield", "Paid in all", "Share of profit"],
            "rows": rows,
            "tickers": [s.ticker for s in stocks],
            "note": "Each company's last full fiscal year, as filed with SEC. Yield is that year's"
            " dividend against today's price. A past dividend is no promise of the next one.",
        },
        items,
    )
    text = "**The last full year's dividends are below.**"
    if len(yields) == len(stocks) == 1:
        text = (
            f"**{yields[0][1]}'s dividend comes to {plain(yields[0][0])} a year at today's price.**"
        )
    elif len(yields) == len(stocks):
        (most, first), *others = sorted(yields, key=lambda y: -y[0])
        rest = joined([f"{plain(rate)} at {name}" for rate, name in others])
        text = (
            f"**{first} pays the bigger dividend for its price: {plain(most)} a year, against {rest}.**"
            if len(others) == 1 and plain(most) != plain(others[0][0])
            else f"**{first} pays the most for its price: {plain(most)} a year, against {rest}.**"
            if plain(most) != plain(others[0][0])
            else f"**The dividends are about level for the price: {plain(most)} a year at {first}, and"
            f" {rest}.**"
        )
    return block, Line("fact", text, [i.id for i in items])


COLUMNS = {
    "rating": ("Rating", rating_words),
    "score": ("Score", score_words),
    "price": ("Price", lambda s: format_value("price", s.price)),
    "year": ("Past year", lambda s: signed(s.year_change)),
    "margin": ("Profit margin", lambda s: Figure("", "percent", s.margin).written()),
    "pe": ("P/E", pe_cell),
    "middle": ("Middle of range vs price", _middle),
}


def table(
    look: Lookups,
    stocks: Sequence[Stock],
    items: Sequence[Item],
    columns: Sequence[str],
    *,
    parts: Sequence[str] = (),
) -> Block:
    heads = [COLUMNS[c][0] for c in columns] + [PARTS[p] for p in parts]
    rows = [
        [s.name, *(COLUMNS[c][1](s) for c in columns)]
        + [str(s.parts[p]) if p in s.parts else "not available" for p in parts]
        for s in stocks
    ]
    notes = [SCORE_NOTE] if "score" in columns else []
    if "balance sheet" in parts:
        # The part is against similar companies, so the debt itself stands beside it.
        owed, found = look.debt_load(stocks)
        items = [*items, *found]
        heads.append("Net debt to EBITDA")
        rows = [[*row, cell] for row, cell in zip(rows, owed, strict=True)]
        notes.append(DEBT_NOTE)
    if parts and any(s.parts_moved for s in stocks):
        notes.append(MOVED_NOTE)
    if "pe" in columns and (yearly := [s.name for s in stocks if s.pe and s.eps_year]):
        notes.append(f"P/E on the last full year's profit for {joined(yearly)}.")
    notes.append(closing(stocks))
    return look.pack.add_block(
        "table",
        "Side by side" if len(stocks) > 1 else f"{stocks[0].name}: key figures",
        {
            "columns": ["Stock", *heads],
            "rows": rows,
            "tickers": [s.ticker for s in stocks],
            "note": " ".join(notes),
        },
        items,
    )


def year_chart(look: Lookups, stocks: Sequence[Stock], items: Sequence[Item]) -> Block | None:
    """Each price's change over the past year; the line's end is the table's figure."""
    drawn = [(s, i) for s, i in zip(stocks, items, strict=True) if s.path][:MOST_LINES]
    if not drawn:
        return None
    return look.pack.add_block(
        "line",
        "Price change over the past year",
        {
            "series": [
                {
                    "name": s.name,
                    "ticker": s.ticker,
                    "points": [[d.isoformat(), round(c / s.path[0][1] - 1, 6)] for d, c in s.path],
                }
                for s, _ in drawn
            ],
            "unit": "percent",
            "note": (
                ""
                if len(drawn) == len(stocks)
                else f"{len(drawn)} of the {len(stocks)} are drawn. "
            )
            + "Dividends left out. Prices from Massive, for your own use.",
        },
        [i for _, i in drawn],
    )


def ranges(look: Lookups, stocks: Sequence[Stock], items: Sequence[Item]) -> Block | None:
    drawn = [(s, i) for s, i in zip(stocks, items, strict=True) if s.has_range]
    if not drawn:
        return None
    return look.pack.add_block(
        "ranges",
        "Tearsheet’s 12-month range for each price"
        if len(drawn) > 1
        else "Tearsheet’s 12-month range for the price",
        {
            "ranges": [
                {
                    "ticker": s.ticker,
                    "name": s.name,
                    "price": s.price,
                    "low": s.low,
                    "middle": s.middle,
                    "high": s.high,
                }
                for s, _ in drawn
            ],
            "note": "The dot is the middle of the range. Right of the line is above today’s price,"
            " left is below.",
        },
        [i for _, i in drawn],
    )


def score_parts(look: Lookups, stocks: Sequence[Stock], items: Sequence[Item]) -> Block | None:
    drawn = [(s, i) for s, i in zip(stocks, items, strict=True) if s.parts]
    if not drawn:
        return None
    return look.pack.add_block(
        "score_parts",
        "What’s behind each score" if len(drawn) > 1 else "What’s behind the score",
        {
            "columns": ["", *PARTS.values()],
            "rows": [
                [s.name, *(str(s.parts[p]) if p in s.parts else "" for p in PARTS)]
                for s, _ in drawn
            ],
            "tickers": [s.ticker for s, _ in drawn],
            "note": "Each part is out of a hundred, against similar companies. Higher is better."
            + (f" {MOVED_NOTE}" if any(s.parts_moved for s, _ in drawn) else ""),
        },
        [i for _, i in drawn],
    )


# --- a list to choose from ---------------------------------------------------------------------


@dataclass
class Screen:
    """Companies picked from a sector, the watchlist or the whole index, by code."""

    among: str  # "Information Technology companies in the S&P 500"
    side: str  # Buy, Sell, or "" when it is by score parts
    parts: list[str] = field(default_factory=list)
    only: str = ""  # the one rating kept to, when it is by score parts
    of_only: int = 0  # how many have that rating, with those parts or without
    # How many of them owe next to nothing, when that was asked for.
    owes_little: int | None = None
    covered: int = 0
    rated: int = 0
    chosen: int = 0  # how many are rated that way
    picks: list[Stock] = field(default_factory=list)
    # Scoring above the lowest pick, held at Hold by a red flag: the best of them.
    held: list[Stock] = field(default_factory=list)
    # The day's biggest rises and falls.
    up: list[Stock] = field(default_factory=list)
    down: list[Stock] = field(default_factory=list)


# Net debt over a year's EBITDA at or under this is "hardly any debt".
LITTLE_DEBT = 1.0


def _owes_little(look: Lookups, ciks: Sequence[int]) -> dict[int, bool]:
    name = "net_debt_to_ebitda"
    found = look._measures([name], ciks) if ciks else {}
    return {
        cik: (value := by_name.get(name, (None, ""))[0]) is not None and value <= LITTLE_DEBT
        for cik, by_name in found.items()
    }


def screen(
    look: Lookups,
    ciks: Sequence[int],
    among: str,
    *,
    side: str,
    parts: Sequence[str],
    count: int,
    only: str = "",
    hardly_any_debt: bool = False,
) -> Screen:
    """`only` keeps a list put in order by score parts to the companies with that rating, and
    `hardly_any_debt` one to those whose debt itself is small."""
    out = Screen(among, side, list(parts), covered=len(ciks))
    look.restated.wait_for_many(len(ciks))
    stocks = [look.standing(c) for c in ciks]
    rated = [s for s in stocks if s.rating is not None and s.score is not None]
    out.rated = len(rated)
    count = max(1, min(count, MOST_ROWS))
    low = side == "Sell"

    def by_score(s: Stock) -> tuple[Any, ...]:
        return (s.score if low else -(s.score or 0), s.name)

    if out.parts and only:
        of_only = [s for s in rated if s.rating == only]
        if of_only:
            out.only, out.of_only, rated = only, len(of_only), of_only
        else:  # nothing has that rating, which is the answer
            out.parts, out.side = [], only
            low = only == "Sell"
    if out.parts and hardly_any_debt:
        little = _owes_little(look, [s.cik for s in rated])
        rated = [s for s in rated if little.get(s.cik)]
        out.owes_little = len(rated)
    if out.parts:
        whole = [s for s in rated if all(p in s.parts for p in out.parts)]
        whole.sort(key=lambda s: (-sum(s.parts[p] for p in out.parts), *by_score(s)))
        out.picks, out.chosen = whole[:count], len(whole)
    else:
        of_side = sorted((s for s in rated if s.rating == side), key=by_score)
        out.chosen = len(of_side)
        out.picks = of_side[:count] or sorted(rated, key=by_score)[: min(count, 5)]
        if of_side:
            last = out.picks[-1]
            out.held = [
                s
                for s in sorted(rated, key=by_score)
                if s.capped and s.uncapped == side and by_score(s) < by_score(last)
            ]
    newest = max((s.price_day for s in stocks if s.price_day), default=None)
    moved = [s for s in stocks if s.day_change is not None and s.price_day == newest]
    moved.sort(key=lambda s: (-(s.day_change or 0), s.name))
    out.up = [s for s in moved[:3] if (s.day_change or 0) > 0]
    out.down = [s for s in moved[::-1][:3] if (s.day_change or 0) < 0]
    out.picks = [look.stock(s.cik) for s in out.picks]
    out.held = [look.stock(s.cik) for s in out.held[:1]]
    return out
