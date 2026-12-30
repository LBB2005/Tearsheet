"""The parts of an answer that code writes itself: the straight answer to a buying question, what
would change a rating, what to be careful about, and a plain sentence wherever the AI's own
failed its checks. The rating is always the rules', said as such; none of this is a view of its
own, and nothing here says how much to put in or what is right for the person asking."""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import date

from tearsheet.chat.advice import asked_side
from tearsheet.chat.compare import Screen, pe_cell
from tearsheet.chat.lookups import TRACK_RECORD, Lookups, day
from tearsheet.chat.pack import Item, Line, joined
from tearsheet.chat.stocks import PARTS, Stock, plain
from tearsheet.render import format_value

OLD_DAYS = 45
# The top of a range this many times its bottom leaves the price nearly free to go anywhere.
WIDE = 5.0
SMALL_LINE = "General research, not personalised investment advice."
HOW_MUCH = "Tearsheet never says how much to put in."
WHY, CHANGE, CAREFUL = "Why each one", "What would change the answer", "Before you act on this"
_HOW_MUCH = re.compile(r"\bhow\s+(?:much|many)\b(?!.*\b(?:up|down|worth|debt|cash|risk)\b)", re.I)
_TODAY = re.compile(r"\b(?:today|right\s+now|this\s+morning|movers?)\b", re.I)
_WORDS = "no one two three four five six seven eight nine".split()


def number(n: int) -> str:
    return _WORDS[n] if 0 <= n < len(_WORDS) else f"{n:,}"


def _money(value: float | None) -> str:
    return format_value("price", value)


def _ids(items: Sequence[Item]) -> list[str]:
    return [i.id for i in items]


# --- the straight answer --------------------------------------------------------------------------


def screen_lead(screen: Screen, items: Sequence[Item]) -> Line:
    picks, among = screen.picks, f"Of the {screen.rated} {screen.among} with a rating"
    if not picks:
        return Line(
            "note",
            f"**No {screen.among.split(' in ')[0]} here have a rating yet.** Tearsheet needs a report"
            " on a company before it can place it.",
            style="lead",
        )
    first, rest = picks[0], [s.name for s in picks[1:]]
    then = (
        f" Then come {joined(rest)}."
        if len(rest) > 1
        else f" Then comes {rest[0]}."
        if rest
        else ""
    )
    if screen.parts:
        by = joined([PARTS[p].lower() for p in screen.parts])
        top = "the best average on" if len(screen.parts) > 1 else "the best score for"
        text = f"**{first.name} comes out on top.** {among}, it has {top} {by}.{then}"
        buys = [s.name for s in picks if s.rating == "Buy"]
        text += (
            f" Tearsheet's rules rate {joined(buys)} a Buy."
            if buys
            else " Tearsheet's rules rate none of these a Buy."
        )
        return Line("fact", text, _ids(items), style="lead")
    best = "lowest" if screen.side == "Sell" else "highest"
    if first.rating != screen.side:
        text = (
            f"**None, on Tearsheet's rules today.** {among}, none is a {screen.side}. The {best}"
            f" score{'s belong' if rest else ' belongs'} to {joined([s.name for s in picks])}."
        )
        return Line("fact", text, _ids(items), style="lead")
    if screen.chosen == 1:
        text = f"**Only {first.name}, on Tearsheet's rules today.** {among}, it is the one {screen.side}."
        return Line("fact", text, _ids(items), style="lead")
    top = [s for s in picks if s.score == first.score]
    if len(top) > 1:
        after = [s.name for s in picks[len(top) :]]
        text = (
            f"**{joined([s.name for s in top])} {'come out on top' if best == 'highest' else 'score lowest'}.**"
            f" {among}, Tearsheet's rules rate {number(screen.chosen)} a {screen.side}, and these"
            f" share the {best} score of them."
            + (f" Then {'comes' if len(after) == 1 else 'come'} {joined(after)}." if after else "")
        )
        return Line("fact", text, _ids(items), style="lead")
    text = (
        f"**{first.name} {'comes out on top' if best == 'highest' else 'scores lowest'}.** {among},"
        f" Tearsheet's rules rate {number(screen.chosen)} a {screen.side}, and {first.name} scores"
        f" {best} of them.{then}"
    )
    return Line("fact", text, _ids(items), style="lead")


def _held(stock: Stock) -> str:
    if stock.capped and stock.uncapped:
        return f"its numbers alone would earn a {stock.uncapped}, but a red flag holds it at Hold"
    return ""


def named_lead(
    stocks: Sequence[Stock], items: Sequence[Item], question: str, *, buying: bool = False
) -> Line:
    """`buying` is a question of whether to buy, sell or pick one, not just about the companies."""
    side = asked_side(question)
    rated = [s for s in stocks if s.rating is not None]
    ids = _ids(items)
    if not rated:
        who = joined([s.name for s in stocks])
        missing = "gave no rating" if all(s.report_id for s in stocks) else "has no rating yet"
        text = f"**Tearsheet {missing} for {who}.** " + (
            "Its rules need a finished report first, and you can have one written. Here is what"
            " is saved."
            if missing == "has no rating yet"
            else "Here is what its report and saved figures say."
        )
        text = text.replace("Tearsheet has no rating yet for", "Tearsheet has no rating yet on")
    elif len(stocks) == 1:
        text = _one(rated[0], side, valued=not side and bool(_VALUED.search(question)))
    else:
        text = _several(stocks, rated, side or "Buy") if side or buying else _stand(stocks, rated)
    if _HOW_MUCH.search(question):
        text += f" {HOW_MUCH}"
    return Line("fact" if ids else "note", text, ids, style="lead")


# "Is it overvalued?", "is it cheap?": asked of the price, so the answer starts with the price.
_VALUED = re.compile(
    r"\b(?:over|under|fairly |mis)[- ]?(?:valued|priced)\b|\b(?:cheap|expensive|pric[ei]y)\b", re.I
)
NEAR = 0.1  # a price this close to the middle of the range is neither


def _one(s: Stock, side: str, *, valued: bool = False) -> str:
    if valued and s.to_middle is not None:
        looks = "above" if s.to_middle < -NEAR else "below" if s.to_middle > NEAR else "close to"
        head = f"**{s.name}'s price is {looks} Tearsheet's estimate.**"
        head += f" Its rules rate it a {s.rating}."
    elif side and s.rating == side:
        head = f"**Tearsheet's rules say {side}.**"
    elif side:
        head = f"**Not on Tearsheet's rules today: {s.name} is a {s.rating}.**"
    else:
        head = f"**Tearsheet's rules rate {s.name} a {s.rating}.**"
    said = []
    if held := _held(s):
        said.append(f"{held[0].upper()}{held[1:]}.")
    if s.score is not None:
        middle = ""
        if s.to_middle is not None:
            middle = f", and the middle of its 12-month range is {_from_price(s.to_middle)} today's price"
        who = s.name if side and s.rating == side else "It"
        said.append(f"{who} scores {s.score} out of a hundred against similar companies{middle}.")
    if s.flags and not s.capped:
        said.append("It also has a red flag, which blocks a Buy.")
    return " ".join([head, *said])


def _from_price(change: float) -> str:
    size = plain(change)
    return "right at" if size == "0.0%" else f"{size} {'above' if change > 0 else 'below'}"


def _stand(stocks: Sequence[Stock], rated: Sequence[Stock]) -> str:
    """Each company's rating, for a question that isn't about buying."""
    calls = [
        f"{joined([s.name for s in rated if s.rating == call])} a {call}"
        for call in ("Buy", "Hold", "Sell")
        if any(s.rating == call for s in rated)
    ]
    text = f"**Tearsheet's rules rate {joined(calls)}.**"
    without = [s.name for s in stocks if s.rating is None]
    if without:
        text += f" {joined(without)} {'has' if len(without) == 1 else 'have'} no rating yet."
    return text


def _several(stocks: Sequence[Stock], rated: Sequence[Stock], side: str) -> str:
    yes = [s for s in rated if s.rating == side]
    count = len(stocks)
    if not yes:
        none = "neither is" if count == 2 else f"none of the {number(count)} is"
        head = f"**Not on Tearsheet's rules today: {none} a {side}.**"
    elif len(yes) == count:
        both = "both are" if count == 2 else f"all {number(count)} are"
        head = f"**On Tearsheet's rules today, {both} a {side}.**"
    else:
        verb = "is" if len(yes) == 1 else "are each"
        only = "Only " if len(yes) == 1 else ""
        head = (
            f"**{only}{joined([s.name for s in yes])} {verb} a {side} on Tearsheet's rules today.**"
        )
    said = [head]
    near = [s for s in rated if s.capped and s.uncapped == side]
    told: set[int] = {s.cik for s in yes}
    if near and not yes:
        best = max(near, key=lambda s: s.score or 0) if side == "Buy" else min(
            near, key=lambda s: s.score or 0
        )  # fmt: skip
        said.append(f"{best.name} comes closest: {_held(best)}.")
        told.add(best.cik)
    others = []
    for call in ("Buy", "Hold", "Sell"):
        mine = [s.name for s in rated if s.rating == call and s.cik not in told]
        if mine:
            others.append(f"{joined(mine)} {'is a' if len(mine) == 1 else 'are each a'} {call}")
    if others:
        said.append(f"{joined(others)}.")
    without = [s.name for s in stocks if s.rating is None]
    if without:
        said.append(f"{joined(without)} {'has' if len(without) == 1 else 'have'} no rating yet.")
    return " ".join(said)


# --- why, when the AI's own sentence can't be shown ---------------------------------------------


def why(look: Lookups, stock: Stock, item: Item) -> Line:
    """One company in plain sentences: its figures, then the report's own words on each side."""
    said, ids = [], [item.id]
    figures = []
    if stock.margin is not None:
        figures.append(
            f"keeps {format_value('percent', stock.margin)} of its sales as operating profit"
            if stock.margin >= 0
            else "loses money on its operations"
        )
    if stock.pe is not None:
        figures.append(f"costs {stock.pe_number()} times its yearly profit")
    elif stock.loss:
        figures.append("made a loss over its last twelve months")
    if figures:
        said.append(f"It {' and '.join(figures)}.")
    if stock.year_change is not None:
        way = "are down" if stock.year_change < 0 else "are up"
        said.append(f"The shares {way} {plain(stock.year_change)} over the past year.")
    sides = picked(look, stock)
    for stance, start in (("positive", "The report's case for it: "), ("negative", "The risk: ")):
        if sides[stance]:
            section, text = sides[stance][0]
            source = _section(look, stock, section)
            if source is not None and source.id not in ids:
                ids.append(source.id)
            said.append(f"{start}{text}")
    if not said:
        said.append("Little is saved on this company beyond what the table shows.")
    label = stock.name if stock.rating is None else f"{stock.name}: {stock.rating}"
    return Line("fact", " ".join(said), ids, style="point", label=label)


def _section(look: Lookups, stock: Stock, section: str) -> Item | None:
    for item in look.pack.items:
        if item.report_id == stock.report_id and item.section == section:
            return item
    before = len(look.pack.items)
    look.report_section(stock.cik, section)
    return look.pack.items[-1] if len(look.pack.items) > before else None


# Not trends, which is often about other companies, nor news, which needs its story around it.
_FOR = ("results", "business", "valuation")
_AGAINST = ("risks", "results", "business", "valuation")


def picked(look: Lookups, stock: Stock) -> dict[str, list[tuple[str, str]]]:
    """The report's checked sentences for and against, each with its section, the ones about how
    the business is doing first."""
    out: dict[str, list[tuple[str, str]]] = {"positive": [], "negative": []}
    if stock.report_id is None:
        return out
    texts = {
        str(s.get("id")): str(s.get("text"))
        for section in look.sentences(stock.cik, stock.report_id).values()
        for s in section
    }
    for stance, order in (("positive", _FOR), ("negative", _AGAINST)):
        rows = [
            (r["section"], texts[r["sentence_id"]])
            for r in look.conn.execute(
                "SELECT section, sentence_id FROM claims WHERE report_id = ? AND stance = ?"
                " AND removed = 0 ORDER BY sentence_id",
                (stock.report_id, stance),
            )
            if r["sentence_id"] in texts and r["section"] in order
        ]
        out[stance] = sorted(rows, key=lambda r: order.index(r[0]))
    return out


# --- what would change it -------------------------------------------------------------------------


def changes(stocks: Sequence[Stock], items: Sequence[Item]) -> list[Line]:
    out = []
    for stock, item in zip(stocks, items, strict=True):
        if stock.rating is None:
            continue
        out.append(Line("fact", _up(change(stock)), [item.id], style="point", label=stock.name))
    return [Line("head", CHANGE), *out] if out else []


def price_to_earnings(stocks: Sequence[Stock], items: Sequence[Item]) -> Line:
    """Each company's P/E ratio in words, those without one said."""
    have = [f"{s.name} {pe_cell(s)}" for s in stocks if s.pe and not s.loss]
    said = [f"**P/E ratio: {joined(have)}.**"] if have else []
    if lost := [s.name for s in stocks if s.loss]:
        said.append(f"{joined(lost)} made a loss, so there is none.")
    if none := [s.name for s in stocks if not s.pe and not s.loss]:
        said.append(f"No P/E ratio is saved for {joined(none)}.")
    return Line("fact", " ".join(said), _ids(items), style="lead")


def track_record(items: Sequence[Item]) -> list[Line]:
    """How past ratings turned out, from the lookup's own lines."""
    item = next((i for i in items if i.title == TRACK_RECORD), None)
    if item is None:
        return []
    said = [x.rstrip(".") + "." for x in item.text.splitlines()[:6]]
    return [Line("head", TRACK_RECORD), Line("fact", " ".join(said), [item.id])]


def change(s: Stock) -> str:
    """What would move one company's rating. A red flag holds it at Hold whatever the price."""
    if s.flags:
        label = s.flags[0][0]
        clears = " Its next yearly filing could clear it." if label == "Risk-factor change" else ""
        text = f"no price would change its Hold while its red flag stands ({_flag(s)}).{clears}"
        if s.blocked_below is not None:
            text += (
                f" Below {_money(s.blocked_below)} the price would be low enough for a Buy, but the red"
                " flag would still block it."
            )
        return text
    if s.rating == "Buy":
        if s.buy_below is None:
            return "no price alone would change it. Its score would have to fall."
        if s.price is not None and s.price >= s.buy_below:
            return (
                f"the price is already above {_money(s.buy_below)}, where it falls back to a Hold"
                " with everything else as it was. A new report would say."
            )
        return (
            f"it falls back to a Hold above {_money(s.buy_below)}, with everything else as it is."
        )
    if s.rating == "Sell":
        if s.sell_above is None:
            return "no price alone would change it. Its score would have to rise."
        if s.price is not None and s.price <= s.sell_above:
            return (
                f"the price is already below {_money(s.sell_above)}, where it moves up to a Hold"
                " with everything else as it was. A new report would say."
            )
        return f"it moves up to a Hold only below {_money(s.sell_above)}, with everything else as it is."
    said = []
    for line, call, way, passed in (
        (s.buy_below, "Buy", "below", s.price is not None and s.buy_below is not None and s.price < s.buy_below),
        (s.sell_above, "Sell", "above", s.price is not None and s.sell_above is not None and s.price > s.sell_above),
    ):  # fmt: skip
        if line is None:
            continue
        said.append(
            f"the price is already {way} {_money(line)}, where it turns a {call} with everything else"
            " as it was, so a new report could say so"
            if passed
            else f"it turns a {call} {way} {_money(line)}, with everything else as it is"
        )
    if not said:
        return "no price alone would change it. Its score would have to move."
    return f"{'; '.join(said)}."


def _flag(s: Stock) -> str:
    label, why = s.flags[0]
    if label == "Risk-factor change" and s.risk_changed:
        share, line = s.risk_changed
        return f"{share} of the risk section in its yearly filing changed, over the {line} limit"
    why = re.sub(r"\bin Item 9A\b", "in its yearly filing", f"{why[0].lower()}{why[1:]}")
    return f"{label[0].lower()}{label[1:]}: {why}"


# --- what to be careful about ---------------------------------------------------------------------


def careful(
    look: Lookups,
    stocks: Sequence[Stock],
    items: Sequence[Item],
    screen: Screen | None,
    held: Sequence[Item] = (),
) -> list[Line]:
    out: list[Line] = []

    def say(text: str, *sources: Item) -> None:
        out.append(Line("fact", text, _ids(sources), style="point"))

    of = {s.cik: i for s, i in zip(stocks, items, strict=True)}
    if screen is not None:
        for s, item in zip(screen.held, held, strict=False):
            buying = screen.side == "Buy"
            better = "even higher" if buying else "even lower"
            same = "just as high" if buying else "just as low"
            tie = any(p.score == s.score for p in screen.picks)
            say(
                f"**{s.name} scores {same if tie else better}, {s.score}, but is {'only ' if buying else ''}a Hold.**"
                f" It has a red flag: {_flag(s)}. That blocks a {screen.side}.",
                item,
            )
    for s in stocks:
        if s.range_fault:
            say(f"**{s.name}'s price range is left out.** {_up(s.range_fault)}.", of[s.cik])
    wide = [s for s in stocks if s.has_range and s.low and s.high and s.high / s.low >= WIDE]
    if wide:
        s = max(wide, key=lambda s: s.high / s.low)  # type: ignore[operator]
        say(
            f"**{s.name} could go either way.** Its 12-month range runs from {_money(s.low)} to"
            f" {_money(s.high)}, which is very wide.",
            of[s.cik],
        )
    today = look.now.date()
    old = [s for s in stocks if s.made and (today - date.fromisoformat(s.made)).days > OLD_DAYS]
    if old:
        s = min(old, key=lambda s: s.made or "")
        days = (today - date.fromisoformat(s.made or "")).days
        many = f" {number(len(old))[0].upper()}{number(len(old))[1:]} of these reports are more than {OLD_DAYS} days old." if len(old) > 1 else ""  # fmt: skip
        moved = ""
        if s.since_report:
            moved = f", and its price is {'down' if s.since_report < 0 else 'up'} {plain(s.since_report)} since"
        say(
            f"**The report on {s.name} is {days} days old**{moved}. A new one would use today's"
            f" figures.{many}",
            of[s.cik],
        )
    out.append(record(look))
    return [Line("head", CAREFUL), *out]


def _up(text: str) -> str:
    return f"{text[0].upper()}{text[1:]}"


def record(look: Lookups) -> Line:
    """How past ratings have turned out, which today is that nobody knows yet."""
    item = look.track_record()
    graded = look.conn.execute("SELECT COUNT(DISTINCT prediction_id) FROM grades").fetchone()[0]
    logged = look.conn.execute("SELECT COUNT(*) FROM predictions").fetchone()[0]
    text = (
        f"**These ratings are only partly tested.** {graded:,} of {logged:,} logged ratings have a"
        " grade so far."
        if graded
        else "**These ratings are unproven.** None is old enough to be graded yet."
    )
    return Line("fact", text, [item.id], style="point")


def movers(look: Lookups, screen: Screen, question: str) -> Line | None:
    """The day's biggest moves, when the question says today."""
    if not _TODAY.search(question) or not (screen.up or screen.down) or screen.parts:
        return None
    stocks = screen.up or screen.down
    way = "rises" if screen.up else "falls"
    verb = "rose" if screen.up else "fell"
    when = day(stocks[0].price_day) if stocks[0].price_day else "the last trading day"
    from tearsheet.chat.pack import Figure

    item = look.pack.add_figures(
        f"The biggest {way} on {when} among {screen.among}",
        [
            (f"{look.label(s.cik)}, {s.rating or 'no rating'}",
             [Figure("change on the day", "percent", s.day_change)])
            for s in stocks
        ],
        ciks=[s.cik for s in stocks],
        date=stocks[0].price_day.isoformat() if stocks[0].price_day else None,
    )  # fmt: skip
    said = joined(
        [
            f"{s.name} {f'{verb} ' if n == 0 else ''}{plain(s.day_change or 0)}"
            for n, s in enumerate(stocks)
        ]
    )
    calls = {s.rating for s in stocks}
    rated = ""
    if len(calls) == 1 and None not in calls and len(stocks) > 1:
        both = "Both" if len(stocks) == 2 else f"All {number(len(stocks))}"
        rated = f" {both} are rated {calls.pop()}."
    return Line(
        "fact", f"If you meant the biggest moves on the day: on {when}, {said}.{rated}", [item.id]
    )


# --- what to ask next -------------------------------------------------------------------------------


def follow_ups(look: Lookups, stocks: Sequence[Stock], screen: Screen | None) -> list[str]:
    out = []
    if screen is not None:
        if len(stocks) > 1:
            out.append(f"Compare {stocks[0].name} and {stocks[1].name} side by side")
        if screen.held:
            only = "only " if screen.side == "Buy" else ""
            out.append(f"Why is {screen.held[0].name} {only}a Hold?")
        elif stocks:
            out.append(f"What are the biggest risks for {stocks[0].name}?")
        if screen.parts != ["valuation", "balance sheet"]:
            out.append(f"Which {screen.among} are cheap and have low debt?")
        return out[:3]
    if not stocks:
        return out
    flagged = next((s for s in stocks if s.flags), None)
    first = stocks[0]
    if flagged is not None:
        out.append(f"What is behind the red flag on {flagged.name}?")
    out.append(f"What are the biggest risks for {first.name}?")
    if len(stocks) > 1:
        out.append(f"How have sales grown at {first.name} and {stocks[1].name}?")
    else:
        out.append(f"How have sales grown at {first.name}?")
    return out[:3]
