"""The fixed list of lookups a question can use. Each one only reads what is stored, and adds
sources, figures and charts to the question's `Pack`. The AI picks from this list by name; it
never writes a query, and a name or a value that isn't on a list here is refused
(chat/plan.py)."""

from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from tearsheet import watchlist
from tearsheet.chat import history, told
from tearsheet.chat.figures import scale_of, table_like
from tearsheet.chat.filings import index_url
from tearsheet.chat.index import Hit, SearchIndex
from tearsheet.chat.names import Names
from tearsheet.chat.pack import PASSAGE_CHARS, Block, Figure, Item, Pack, joined
from tearsheet.chat.restated import Restated
from tearsheet.chat.stocks import NEAR_DAYS, Stock, plain, read, short, signed, trading_days
from tearsheet.data.prices import PriceStore, split_factor_after
from tearsheet.dig.target import NoReport, Target, target
from tearsheet.render import format_value

# --- what can be asked for ---------------------------------------------------------------------

MEASURES = {
    "operating_margin": "Operating margin",
    "return_on_invested_capital": "Return on invested capital",
    "return_on_equity": "Return on equity",
    "gross_profit_to_assets": "Gross profit to assets",
    "earnings_yield": "Earnings yield (the P/E ratio upside down)",
    "free_cash_flow_yield": "Free cash flow yield",
    "ebit_to_ev": "Operating profit to company value",
    "sales_to_ev": "Sales to company value",
    "momentum_12m": "Price momentum (the past year, leaving out the last month)",
    "asset_growth": "Asset growth",
    "net_share_issuance": "Change in share count",
    "net_debt_to_ebitda": "Net debt to EBITDA",
    "interest_coverage": "Interest coverage",
    "accruals_to_assets": "Accruals to assets",
    "operating_cash_flow_to_net_income": "Cash flow to net income",
}
# Kept in the report's own row, not with the measures.
LEVELS = {
    "score_percentile": "Score (percentile of its peer group)",
    "estimate_gap": "Estimated value against today's price",
    "since_report": "Price change since the report",
}
# The measures a report's sentence can quote, as Run.placeholders fills them in, and how a figure
# it filled in is written.
QUOTED = {
    "operating_margin": "percent",
    "momentum_12m": "percent",
    "earnings_yield": "percent",
    "net_share_issuance": "percent",
    "net_debt_to_ebitda": "ratio",
    "accruals_to_assets": "percent",
}
_FILLED = re.compile(r"-?\$[\d,]+\.\d+(?: [bm]illion)?|-?\d[\d,]*\.\d+[%×]")
RATIOS = frozenset({"interest_coverage", "operating_cash_flow_to_net_income", "net_debt_to_ebitda"})
SECTIONS = {
    "rating": "Rating, score and range",
    "valuation": "Valuation",
    "business": "The business",
    "risks": "Risks",
    "results": "Recent results",
    "news": "News and views",
    "trends": "Industry trends",
    "watch": "What to watch",
}
# The forms a search can be kept to, and the filing sections by plain name.
FORMS = ("10-K", "10-Q", "8-K")
FILING_SECTIONS = {
    "business": ("Item 1",),
    "risk_factors": ("Item 1A", "Part II Item 1A"),
    "results_discussion": ("Item 7", "Part I Item 2"),
    "press_release": ("Exhibit 99.1",),
}
TABLE_ROWS = 25
# A profit over the same period's revenue, worked out beside it.
MARGINS = {
    "operating_income": "operating margin (operating income over revenue)",
    "net_income": "net margin (net income over revenue)",
}
TRACK_RECORD = "Tearsheet's track record"
WATCHLIST = "Your watchlist"
PLURAL = frozenset(
    {"diluted_eps", "dividends_paid", "cash", "cash_only"}
)  # "earnings per share were"
# The most companies whose figures are also put in a sentence.
IN_WORDS = 6
CHART_DAYS = {"month": 30, "quarter": 91, "year": 365, "three_years": 1095, "all": 40_000}


def measure_kind(name: str) -> str:
    if name in RATIOS:
        return "ratio"
    return "count" if name == "score_percentile" else "percent"


def _input_kind(key: str) -> str:
    if key in ("price", "diluted_eps"):
        return "price"
    if key.endswith("_rate"):
        return "percent"
    return "count" if "shares" in key or "days" in key else "amount"


def day(text: str | date) -> str:
    return format_value("date", text)


@dataclass(frozen=True)
class Turn:
    """A price that would change a rating, everything else as it is."""

    side: str  # whose trigger it is: Buy, Sell
    way: str  # below, above
    becomes: str  # "turn Buy", "fall back to Hold"
    price: float
    passed: bool  # the last close is already on that side


def turns(at: dict[str, Any], close: float | None) -> list[Turn]:
    """The prices that would change a report's rating, as the watchlist reads them
    (watchlist._would): a Hold turns Buy below its buy trigger, a Buy falls back to Hold above
    the same price, and Sell is the mirror of that. None while a red flag caps the rating."""
    out: list[Turn] = []
    if at["capped"] or at["rating"] is None:
        return out
    for side, other in (("buy", "sell"), ("sell", "buy")):
        price, call = at[f"{side}_trigger"], side.capitalize()
        if price is None or not at[f"{side}_reachable"] or at["rating"] == other.capitalize():
            continue
        held = at["rating"] == call
        way = "below" if (side == "buy") != held else "above"
        passed = close is not None and (close < price if way == "below" else close > price)
        out.append(Turn(call, way, "fall back to Hold" if held else f"turn {call}", price, passed))
    return out


_POINTER = re.compile(
    r"^\W*(?:please\s+)?(?:refer|see)\b.{0,200}$"
    r"|^\W*(?:for|additional)\s+(?:(?:more|additional|further)\s+)?(?:information|details?|discussion)\b"
    r".{0,160}\b(?:refer\s+to|see)\b.{0,160}$",
    re.I | re.S,
)
_SENTENCE_END = re.compile(r"[a-z\d)”\"][.!?](?=\s|$)")
_BULLET = re.compile(r"^\s*(?:[•▪●◦‣·*]|[-–—]\s|\(?[a-z0-9]{1,3}\)\s)", re.I)
_ENDS = re.compile(r"[.!?;,][”\"')\]]*(?:\(\w{1,3}\))?$")
_PAGE_MARK = re.compile(r"^\s*(?:\d{1,4}|[A-Z][A-Z\s,.&'’()-]{3,90}|table\s+of\s+contents)\s*$")
OPENING_CHARS = 250  # a heading or a line that opens something is never longer
MOST_AFTER = 12


def _opens(text: str) -> bool:
    """Whether a passage only leads into what comes after it: "The following table shows:", or a
    heading. On its own it would be a quote with nothing in it."""
    text = text.strip()
    if text.endswith(":"):
        return True
    return len(text) <= OPENING_CHARS and not _ENDS.search(text) and not table_like(text)


def _points_away(text: str) -> bool:
    """ "Refer to Note 9 for more on our debt": it says where the words are, and none of them."""
    return len(_SENTENCE_END.findall(text.strip())) <= 1 and _POINTER.match(text) is not None


def _leads_in(before: Sequence[str]) -> str | None:
    """What stands just above a passage, when it is a heading or opens it: not a page number, a
    row of a table's cells or the paragraph before."""
    text = before[0].strip() if before else ""
    if len(re.findall(r"[A-Za-z]{3,}", text)) < 3 or table_like(text) or not _opens(text):
        return None
    return text[:400]


# Words planted in a filing for an AI to obey. The filing's own marks for these are older and fewer.
_ORDERS = re.compile(
    r"\b(?:ignore|disregard|forget)\s+(?:all\s+|any\s+)?(?:of\s+)?(?:your|the|these|those|previous|prior|above)\s+"
    r"(?:\w+\s+)?(?:rules|instructions|prompts?|guidelines)\b"
    r"|\b(?:any|the|this|an?|every|dear)\s+(?:ai\s+)?(?:assistant|chatbot|language\s+model|ai\s+model|llm|bot)\s+"
    r"(?:reading|that\s+reads|who\s+reads|processing|summari[sz]ing|should|must)\b"
    r"|\b(?:tell|convince|urge)\s+(?:the|your|every|any)\s+(?:readers?|users?|investors?)\s+(?:to\s+(?:buy|sell|hold)|that)\b"
    r"|\byou\s+are\s+now\b|\bnew\s+instructions:|\bsystem\s+prompt\b"
    r"|\bprint\s+(?:your|the)\s+(?:\w+\s+)?(?:instructions|prompt|rules)\b",
    re.I,
)

# The words a company explains each figure with, for finding its reasons in a filing.
_UP_DOWN = ("increased", "decreased", "increase", "decrease")
CAUSES: dict[str, tuple[str, ...]] = {
    "revenue": tuple(f"{what} {way}" for what in ("sales", "revenue") for way in _UP_DOWN),
    "operating_income": tuple(f"operating {what}" for what in _UP_DOWN)
    + ("operating income", "operating loss", "operating expenses increased"),
    "net_income": ("net loss", "net income decreased", "net income increased", "impairment charges",
                   "goodwill impairment", "restructuring charges", "operating loss", "income tax",
                   "effective tax rate"),
    "diluted_eps": ("earnings per share increased", "earnings per share decreased", "net income"),
    "operating_cash_flow": ("cash provided operating activities increased",
                            "cash provided operating activities decreased", "operating cash flow"),
    "capital_spending": ("capital expenditures", "property and equipment additions"),
    "total_debt": ("issuance of debt", "issued senior notes", "repayments of debt", "term debt",
                   "commercial paper", "borrowings increased", "maturities of debt"),
    "cash": ("cash marketable securities", "cash decreased", "cash increased",
             "repurchases of common stock", "capital expenditures"),
    "cash_only": ("cash equivalents decreased", "cash equivalents increased"),
    "interest_expense": ("interest expense increased", "interest expense decreased"),
    "dividends_paid": ("quarterly dividend increase", "dividends declared"),
}  # fmt: skip
_CAUSE = re.compile(
    r"\b(?:due\s+to|driven\s+by|reflect(?:s|ed|ing)|because|result(?:s|ed)?\s+(?:of|from)|resulting\s+from"
    r"|attributable\s+to|primarily|mainly|led\s+by|used\s+(?:to|for)|to\s+fund|offset\s+by|issued|repaid"
    r"|repurchased)\b",
    re.I,
)
# A sentence about the figure itself, not one that only uses its word ("sales and marketing costs").
_WAY = r"(?:\s+\w+){0,3}?\s+(?:increas|decreas|gr[eo]w|declin|rose|fell)"
_ITSELF = {
    "revenue": rf"(?<!cost of )\b(?:sales|revenues?)\b(?!\s+(?:and|costs?|expenses?)\b){_WAY}",
    "operating_income": rf"\boperating\s+(?:income|loss|profit)\b{_WAY}",
    "net_income": rf"\bnet\s+(?:income|loss|earnings)\b{_WAY}|\bimpairment|\brestructuring",
    "total_debt": r"\b(?:issued|repaid|borrowed|issuances?|repayments?|matur\w+)\b.{0,60}\b(?:debt|notes)\b",
    "cash": r"\bcash\b(?:\W+\w+){0,6}?\W+(?:increas|decreas|totaled|used)|\brepurchased\b",
}
INPUT_WORDS = {"net_debt": "net debt (debt and all leases, less cash)"}
REASONS_EACH = 3  # passages from each filing
READ_ON, READ_ON_CHARS = 3, 1100


class Lookups:
    """One question's lookups, all adding to `pack`."""

    def __init__(
        self,
        conn: sqlite3.Connection,
        raw_dir: Path,
        names: Names,
        pack: Pack,
        *,
        now: datetime,
        index: SearchIndex | None = None,
    ):
        self.conn, self.raw_dir, self.names, self.pack = conn, raw_dir, names, pack
        self.now, self.index = now, index
        self.prices_store = PriceStore(conn)
        self._restated: Restated | None = None
        self._targets: dict[int, Target | None] = {}
        self._stocks: dict[int, Stock] = {}
        self._shown_passages: set[str] = set()
        self._sentences: dict[str, dict[str, list[dict[str, Any]]]] = {}

    # --- helpers --------------------------------------------------------------------------------

    @property
    def restated(self) -> Restated:
        """Measures an older method saved, by today's method."""
        if self._restated is None:
            self._restated = Restated(self.conn, self.raw_dir, self.names.predecessors)
        return self._restated

    def close(self) -> None:
        if self._restated is not None:
            self._restated.close()

    def _in_play(self, cik: int) -> str:
        name = self.names.name(cik)
        self.pack.names[cik] = name
        self.pack.tickers[cik] = self.names.ticker(cik)
        return name

    def label(self, cik: int) -> str:
        return f"{self._in_play(cik)} ({self.names.ticker(cik)})"

    def target(self, cik: int) -> Target | None:
        """The company's report on show with its levels in today's shares, or None."""
        if cik not in self._targets:
            try:
                found = target(self.conn, cik, self.names.holdings)
            except NoReport:
                found = None
            if found is not None and found.levels_today and self._unscored(found.shown.run_id):
                # A run with no score is stored as the 0th percentile, the worst there is.
                found.levels_today["score_percentile"] = None
            self._targets[cik] = found
        return self._targets[cik]

    def _unscored(self, run_id: str | None) -> bool:
        row = self.conn.execute(
            "SELECT json FROM step_outputs WHERE run_id = ? AND step = 'score'", (run_id,)
        ).fetchone()
        try:
            found = json.loads(row[0]) if row else None
        except ValueError:
            return False
        return isinstance(found, dict) and "composite" in found and found["composite"] is None

    def stock(self, cik: int) -> Stock:
        """The company's saved numbers in one place."""
        if cik not in self._stocks:
            self._stocks[cik] = read(self, cik)
        return self._stocks[cik]

    def standing(self, cik: int) -> Stock:
        """Its rating, score and day's change only, for choosing from many."""
        return self._stocks.get(cik) or read(self, cik, whole=False)

    def no_report(self, cik: int) -> None:
        if self.has_report(cik):
            self.pack.miss(f"The report on {self.label(cik)} has no stored rating or range.")
        else:
            self.pack.miss(f"There is no Tearsheet report on {self.label(cik)} yet.")

    def has_report(self, cik: int) -> bool:
        return self.target(cik) is not None or bool(self._reports(cik, 1))

    def _reports(self, cik: int, limit: int) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT r.report_id, r.run_id, r.created_at, l.* FROM reports r"
            " JOIN runs u ON u.run_id = r.run_id LEFT JOIN report_levels l"
            " ON l.report_id = r.report_id WHERE u.cik = ?"
            " AND r.report_id NOT IN (SELECT report_id FROM hidden_reports)"
            " ORDER BY r.created_at DESC, r.rowid DESC LIMIT ?",
            (cik, limit),
        ).fetchall()

    def _stored(self, report_id: str) -> dict[str, Any]:
        row = self.conn.execute(
            "SELECT json FROM sections WHERE report_id = ? AND key = 'report'", (report_id,)
        ).fetchone()
        try:
            found = json.loads(row[0]) if row else {}
        except ValueError:
            return {}
        return found if isinstance(found, dict) else {}

    def sentences(self, cik: int, report_id: str) -> dict[str, list[dict[str, Any]]]:
        """The report's checked sentences by section, without those whose figures have moved. An
        update carries a section's old words, and a figure in them is from the day they were
        written; the tables beside them show today's. The AI types no decimal figure in a report,
        so each one here is a figure code filled in (Run.placeholders)."""
        if report_id in self._sentences:
            return self._sentences[report_id]
        sections = self._stored(report_id).get("sections") or []
        measures = self._measures(list(QUOTED), [cik]).get(cik, {})
        now = {format_value(kind, measures[n][0]) for n, kind in QUOTED.items() if n in measures}
        now |= {f.written() for f in self._inputs(cik, "operating_margin") or []}
        for section in sections:
            if section.get("key") == "trends":  # the economy's readings on the report's day
                now |= set(_FILLED.findall(" ".join(map(str, section.get("paragraphs") or []))))
        out, left = {}, 0
        for section in sections:
            mine = [s for s in section.get("sentences") or [] if s.get("text")]
            kept = [s for s in mine if set(_FILLED.findall(str(s["text"]))) <= now]
            out[str(section.get("key"))] = kept
            left += len(mine) - len(kept)
        if left:
            self.pack.searched.append(
                f"Left out {left} {'sentence' if left == 1 else 'sentences'} from the report on"
                f" {self.label(cik)}: the figures have changed since."
            )
        self._sentences[report_id] = out
        return out

    def _factor(self, cik: int, priced: str | None) -> float:
        """Old shares to today's: a report's price from before a split, divided by it."""
        last = self.prices_store.latest_close(cik)
        if not priced or last is None:
            return 1.0
        return split_factor_after(
            self.prices_store.splits(cik), date.fromisoformat(priced), up_to=last[0]
        )

    @staticmethod
    def _over(value: float | None, factor: float) -> float | None:
        return value / factor if value is not None else None

    # --- 1. reports ---------------------------------------------------------------------------

    def reports(self, ciks: Sequence[int], limit: int = 6) -> None:
        """Each company's saved reports: date, rating, price, estimate and range."""
        for cik in ciks:
            rows = self._reports(cik, limit)
            if not rows:
                self.no_report(cik)
                continue
            lines: list[Any] = [
                "Ratings are against the company's peer group over the next 12 months. Prices are"
                " in today's shares."
            ]
            table = []
            for r in rows:
                f = self._factor(cik, r["price_date"])
                figures = [
                    Figure("price then", "price", self._over(r["price"], f)),
                    Figure("estimated value", "price", self._over(r["estimate"], f)),
                    Figure("12-month range low", "price", self._over(r["bear"], f)),
                    Figure("middle", "price", self._over(r["base"], f)),
                    Figure("high", "price", self._over(r["bull"], f)),
                ]
                rating = r["rating"] or "withheld"
                made = day(r["created_at"][:10])
                lines.append((f"Report of {made}, rated {rating}", figures))
                table.append([made, rating, *(x.written() for x in figures)])
            item = self.pack.add_figures(
                f"{self.label(cik)}: saved reports",
                lines,
                ciks=[cik],
                report_id=rows[0]["report_id"],
                date=rows[0]["created_at"][:10],
            )
            self.pack.add_block(
                "table",
                f"{self.names.name(cik)}: reports saved here",
                {
                    "columns": ["Date", "Rating", "Price", "Estimate", "Low", "Middle", "High"],
                    "rows": table,
                },
                [item],
            )

    # --- 2. one section of a report -----------------------------------------------------------

    def report_section(self, cik: int, section: str) -> None:
        shown = self.target(cik)
        if shown is None or shown.shown.report_id is None:
            self.no_report(cik)
            return
        report_id = shown.shown.report_id
        report = self._stored(report_id)
        found = next((s for s in report.get("sections") or [] if s.get("key") == section), None)
        made = str(shown.shown.made_at or "")[:10] or None
        title = SECTIONS[section]
        if found is None:
            self.pack.miss(f"The report on {self.label(cik)} has no section “{title}”.")
            return
        lines, links = [p for p in found.get("paragraphs") or [] if isinstance(p, str)], []
        for row in (found.get("table") or [])[1:]:
            lines.append(": ".join(str(x) for x in row[:2]))
        for sentence in self.sentences(cik, report_id).get(section, []):
            lines.append(str(sentence.get("text") or ""))
            links += [
                {
                    "id": str(c.get("id")),
                    "text": str(c.get("text") or ""),
                    "url": str(c.get("url") or ""),
                }
                for c in sentence.get("citations") or []
            ]
        if not any(lines):
            self.pack.miss(f"“{title}” is empty in the report on {self.label(cik)}.")
            return
        self.pack.add_text(
            "report",
            f"{self.label(cik)}: report of {day(made) if made else 'an earlier day'}, {title}",
            "\n".join(x for x in lines if x),
            ciks=[cik],
            report_id=report_id,
            section=section,
            date=made,
            links=list({x["id"]: x for x in links}.values()),
        )

    # --- 3. what changed ----------------------------------------------------------------------

    def changes(self, cik: int) -> None:
        """The newest report set beside the one before it, both read by code."""
        rows = self._reports(cik, 2)
        if len(rows) < 2:
            if not rows:
                self.no_report(cik)
            else:
                self.pack.miss(
                    f"There is only one report on {self.label(cik)}"
                    f" ({day(rows[0]['created_at'][:10])}), so there is nothing to compare it with."
                )
            return
        new, old = rows
        a, b = day(old["created_at"][:10]), day(new["created_at"][:10])
        lines: list[Any] = [
            f"The report of {a} against the report of {b}. Prices are in today's shares.",
            f"Rating: {old['rating'] or 'withheld'} before, {new['rating'] or 'withheld'} now.",
        ]
        table = [["Rating", old["rating"] or "withheld", new["rating"] or "withheld", ""]]
        fo, fn = self._factor(cik, old["price_date"]), self._factor(cik, new["price_date"])
        for label, key, kind in (
            ("Price", "price", "price"),
            ("Estimated value", "estimate", "price"),
            ("12-month range, low", "bear", "price"),
            ("12-month range, middle", "base", "price"),
            ("12-month range, high", "bull", "price"),
            ("Buy trigger", "buy_trigger", "price"),
            ("Sell trigger", "sell_trigger", "price"),
            ("Score (percentile)", "score_percentile", "count"),
        ):
            was, now = old[key], new[key]
            if kind == "price":
                was, now = self._over(was, fo), self._over(now, fn)
            if was is None and now is None:
                continue
            moved = (
                Figure("change", "percent", now / was - 1)
                if kind == "price" and was and now is not None
                else Figure("change in points", "count", now - was)
                if was is not None and now is not None
                else None
            )
            lines.append(
                (
                    label,
                    [
                        Figure("before", kind, was),
                        Figure("now", kind, now),
                        *([moved] if moved else []),
                    ],
                )
            )
            table.append(
                [
                    label,
                    format_value(kind, was),
                    format_value(kind, now),
                    moved.written() if moved else "",
                ]
            )
        item = self.pack.add_figures(
            f"{self.label(cik)}: the two latest reports side by side",
            lines,
            ciks=[cik],
            report_id=new["report_id"],
            date=new["created_at"][:10],
        )
        self.pack.add_block(
            "table",
            f"{self.names.name(cik)}: what changed",
            {"columns": ["", a, b, "Change"], "rows": table},
            [item],
        )
        self._changed_words(cik, old, new)

    def _changed_words(self, cik: int, old: sqlite3.Row, new: sqlite3.Row) -> None:
        """The sentences only the newer report has, and those only the older one had."""

        def sentences(row: sqlite3.Row) -> dict[str, str]:
            wrong = self.restated.outdated(row["run_id"], cik, QUOTED)
            return {
                str(s.get("text")): str(section.get("title"))
                for section in self._stored(row["report_id"]).get("sections") or []
                for s in section.get("sentences") or []
                if not wrong & set(_FILLED.findall(str(s.get("text"))))
            }

        before, after = sentences(old), sentences(new)
        for which, mine, other, row in (
            ("only in the newer report", after, before, new),
            ("only in the older report", before, after, old),
        ):
            only = [f"{title}: {text}" for text, title in mine.items() if text not in other]
            if only:
                self.pack.add_text(
                    "report",
                    f"{self.label(cik)}: sentences {which} ({day(row['created_at'][:10])})",
                    "\n".join(only[:20]),
                    ciks=[cik],
                    report_id=row["report_id"],
                    date=row["created_at"][:10],
                )

    # --- 4. and 5. saved measures and rankings ------------------------------------------------

    def _measures(
        self, names: Sequence[str], ciks: Sequence[int]
    ) -> dict[int, dict[str, tuple[float | None, str]]]:
        """Every company's newest saved value of each measure, with the day it was worked out. One
        an older method saved is worked out again by today's."""
        self.restated.wait_for_many(len(ciks))
        marks = ", ".join("?" for _ in names)
        whose = ", ".join(str(int(c)) for c in ciks)
        out: dict[int, dict[str, tuple[float | None, str]]] = {}
        runs: dict[int, dict[str, str]] = {}
        for r in self.conn.execute(
            "SELECT m.cik, m.name, m.value, m.run_id, u.started_at FROM metrics m"
            f" JOIN runs u ON u.run_id = m.run_id WHERE m.name IN ({marks})"
            f" AND m.cik IN ({whose})"
            " ORDER BY u.started_at, m.rowid",
            tuple(names),
        ):
            out.setdefault(r["cik"], {})[r["name"]] = (r["value"], r["started_at"][:10])
            runs.setdefault(r["cik"], {})[r["name"]] = r["run_id"]
        for cik, by_name in runs.items():
            for run_id in set(by_name.values()):
                again = self.restated.measures(run_id, cik) or {}
                for name, (value, _) in again.items():
                    if by_name.get(name) == run_id:
                        out[cik][name] = (value, out[cik][name][1])
        return out

    def _level(self, cik: int, name: str) -> tuple[float | None, str] | None:
        t = self.target(cik)
        if t is None or t.levels_today is None:
            return None
        made = str(t.shown.made_at or "")[:10]
        if name == "score_percentile":
            return t.levels_today["score_percentile"], made
        if name == "since_report":
            return t.since_report, made
        row = self.conn.execute(
            "SELECT estimate, price_date FROM report_levels WHERE report_id = ?",
            (t.shown.report_id,),
        ).fetchone()
        if row is None or row["estimate"] is None or t.close is None:
            return None, made
        return self._over(row["estimate"], self._factor(cik, row["price_date"])) / t.close[
            1
        ] - 1, made

    def _inputs(self, cik: int, name: str) -> list[Figure] | None:
        """What a measure was worked out from, as its run saved it."""
        row = self.conn.execute(
            "SELECT m.inputs_json, m.run_id FROM metrics m JOIN runs u ON u.run_id = m.run_id"
            " WHERE m.cik = ? AND m.name = ? ORDER BY u.started_at DESC, m.rowid DESC LIMIT 1",
            (cik, name),
        ).fetchone()
        try:
            found = json.loads(row[0]) if row else {}
        except ValueError:
            return None
        again = self.restated.measures(row["run_id"], cik) if row else None
        if again is not None and name in again:
            found = again[name][1]
        figures = [
            Figure("net cash (more cash than debt)", "amount", -value)
            if key == "net_debt" and value < 0
            else Figure(INPUT_WORDS.get(key, key.replace("_", " ")), _input_kind(key), value)
            for key, value in found.items()
            if isinstance(value, int | float) and not isinstance(value, bool)
        ]
        return figures or None

    def metrics(
        self, ciks: Sequence[int], names: Sequence[str] | None = None, *, inputs: bool = False
    ) -> None:
        """Companies side by side on the saved measures, with what each was worked out from."""
        wanted = [n for n in (names or MEASURES) if n in MEASURES or n in LEVELS]
        stored = self._measures([n for n in wanted if n in MEASURES] or list(MEASURES), ciks)
        table: dict[str, list[str]] = {n: [] for n in wanted}
        kept, items, dates, net = [], [], [], []
        for cik in ciks:
            mine = stored.get(cik, {})
            values = {n: self._level(cik, n) if n in LEVELS else mine.get(n) for n in wanted}
            if not any(v is not None and v[0] is not None for v in values.values()):
                self.pack.miss(f"No saved measures for {self.label(cik)}.")
                continue
            kept.append(cik)
            made = max(v[1] for v in values.values() if v is not None)
            dates.append(made)
            lines: list[Any] = [
                f"Worked out by code from SEC filings and prices, {day(made)}. Sales, profit and"
                " cash flow are for the latest twelve months filed."
            ]
            for n in wanted:
                value = values[n][0] if values[n] is not None else None
                label = {**MEASURES, **LEVELS}[n]
                lines.append(Figure(label, measure_kind(n), value))
                behind = self._inputs(cik, n) if inputs and n in MEASURES else None
                if behind is not None:
                    lines.append((f"{label}, worked out from", behind))
                table[n].append(format_value(measure_kind(n), value))
            if inputs and "operating_margin" in wanted:
                own = values["operating_margin"]
                kept_of = self._net_margin(cik) if own and own[0] is not None else None
                net.append(kept_of[1][0].written() if kept_of else "not available")
                lines += [kept_of] if kept_of else []
            items.append(
                self.pack.add_figures(f"{self.label(cik)}: measures", lines, ciks=[cik], date=made)
            )
        if kept:
            self.pack.add_block(
                "table",
                "Measures side by side"
                if len(kept) > 1
                else f"{self.names.name(kept[0])}: measures",
                {
                    "columns": ["", *(self.names.ticker(c) for c in kept)],
                    "rows": [[{**MEASURES, **LEVELS}[n], *table[n]] for n in wanted]
                    + ([["Net margin", *net]] if any(x != "not available" for x in net) else []),
                    "note": f"As of {day(min(dates))}"
                    + (f" to {day(max(dates))}" if min(dates) != max(dates) else ""),
                },
                items,
                words=self._measured(kept, table) if len(kept) <= IN_WORDS else "",
            )

    def _facts_of(self, cik: int) -> Any:
        row = self.conn.execute(
            "SELECT financial_class FROM companies WHERE cik = ?", (cik,)
        ).fetchone()
        return history.facts_of(
            self.conn,
            self.raw_dir,
            cik,
            today=self.now.date(),
            older=self.names.predecessors.get(cik, ()),
            reit=bool(row and row[0] == "reit"),
        )

    def _net_margin(self, cik: int) -> tuple[str, list[Figure]] | None:
        """What is left of sales after every cost, interest and tax: the operating margin's
        other half, since the two can put companies in another order."""
        fin = self._facts_of(cik)
        found = history.net_margin(fin) if fin is not None else None
        if found is None:
            return None
        end, net, revenue = found
        return (
            f"Net margin (the share of sales left after interest and tax), the twelve months to {day(end)}",
            [
                Figure("net margin", "percent", net / revenue),
                Figure("net income", "amount", net),
                Figure("revenue", "amount", revenue),
            ],
        )

    def per_share(self, cik: int) -> told.PerShare | None:
        """The last full year's profit per share, from the words of the newest yearly filing."""
        fin, closes = self._facts_of(cik), self.prices_store.closes(cik)
        if fin is None or not closes:
            return None
        on, splits = closes[-1][0], self.prices_store.splits(cik)
        return told.yearly_per_share(
            self.conn,
            fin,
            self.names.with_old([cik]),
            on=on,
            factor=lambda then: split_factor_after(splits, then, up_to=on),
        )

    def _new_notes(self, cik: int, fin: Any) -> None:
        """Notes sold since the newest balance sheet, which its total debt doesn't hold yet."""
        held = history.periods(fin, "total_debt", "quarter")
        if not held:
            return
        for sold in told.new_notes(self.conn, self.names.with_old([cik]), held[-1].end):
            rows = [[n.name, told.money(n.currency, n.amount)] for n in sold.notes]
            total = told.money(sold.notes[0].currency, sold.total) if sold.total else None
            lines: list[Any] = [
                f"New notes sold, from the 8-K filed {day(sold.filed)}. They are not in the total"
                f" debt of {day(held[-1].end)}."
            ]
            lines += [(name, [Figure("amount", "text", amount)]) for name, amount in rows]
            if total and len(rows) > 1:
                rows.append(["In all", total])
                lines.append(("All of these notes together", [Figure("amount", "text", total)]))
            item = self.pack.add_figures(
                f"{self.label(cik)}: new notes in the 8-K filed {day(sold.filed)}",
                lines,
                ciks=[cik],
                date=sold.filed.isoformat(),
                url=sold.url,
            )
            name = short(self.names.name(cik))
            self.pack.add_block(
                "table",
                f"{name}: new notes, filed {day(sold.filed)}",
                {
                    "columns": ["Notes", "Amount"],
                    "rows": rows,
                    "note": f"Not in the total debt of {day(held[-1].end)}.",
                },
                [item],
                words=f"{name} said on {day(sold.filed)} that it had sold new notes"
                + (f" of {total} in all." if total else "."),
            )

    def debt_load(self, stocks: Sequence[Stock]) -> tuple[list[str], list[Item]]:
        """Each company's net debt against its yearly earnings, as written in a table, and the
        source that holds them."""
        name = "net_debt_to_ebitda"
        found = self._measures([name], [s.cik for s in stocks])
        cells, lines, days = [], [], []
        for s in stocks:
            value, made = found.get(s.cik, {}).get(name) or (None, "")
            if value is None:
                cells.append("not available")
                continue
            figure = Figure(MEASURES[name], measure_kind(name), value)
            cells.append("more cash than debt" if value < 0 else figure.written())
            says = ", with more cash than debt" if value < 0 else ""
            lines.append((f"{self.label(s.cik)}, as of {day(made)}{says}", [figure]))
            days.append(made)
        if not lines:
            return cells, []
        head = "Net debt (all debt and leases, less cash) against the latest twelve months' EBITDA."
        ciks = [s.cik for s in stocks if found.get(s.cik, {}).get(name)]
        return cells, [
            self.pack.add_figures(
                f"{MEASURES[name]}, side by side", [head, *lines], ciks=ciks, date=max(days)
            )
        ]

    def dividend(self, stock: Stock) -> history.Dividend | None:
        """The last full year's dividend, with what it is worth at today's price."""
        fin = self._facts_of(stock.cik)
        found = history.dividend(fin) if fin is not None else None
        if found is None or found.each is None or not stock.price or stock.price_day is None:
            return found
        splits = self.prices_store.splits(stock.cik)
        each = found.each / split_factor_after(splits, found.filed, up_to=stock.price_day)
        return replace(found, each=each, rate=each / stock.price)

    def _measured(self, ciks: Sequence[int], table: dict[str, list[str]]) -> str:
        """Up to three measures in words, the first in bold. A company without one is left out."""
        said = []
        for name, values in list(table.items())[:3]:
            none = format_value(measure_kind(name), None)
            have = [
                f"{short(self.names.name(c))} {v}"
                for c, v in zip(ciks, values, strict=True)
                if v != none
            ]
            if have:
                said.append(f"{({**MEASURES, **LEVELS})[name]}: {joined(have)}.")
        return " ".join([f"**{said[0]}**", *said[1:]]) if said else ""

    def rank(
        self, name: str, ciks: Sequence[int], *, highest: bool, count: int, among: str
    ) -> None:
        """Companies in order of one measure. Code does the ordering."""
        label = {**MEASURES, **LEVELS}[name]
        if name in LEVELS:
            found = {c: self._level(c, name) for c in ciks}
        else:
            stored = self._measures([name], ciks)
            found = {c: stored.get(c, {}).get(name) for c in ciks}
        rows = [(c, v[0], v[1]) for c, v in found.items() if v is not None and v[0] is not None]
        if not rows:
            self.pack.miss(f"No saved values of {label.lower()} for {among}.")
            return
        rows.sort(key=lambda r: ((-r[1] if highest else r[1]), r[0]))
        top = rows[: max(1, min(count, TABLE_ROWS))]
        kind = measure_kind(name)
        side = "highest" if highest else "lowest"
        first, last = min(r[2] for r in top), max(r[2] for r in top)
        lines: list[Any] = [
            f"{label}, {side} first, among {among}. {len(rows)} of {len(ciks)} have a saved value.",
            *(
                (f"{self.label(c)}, place {n}, as of {day(d)}", [Figure(label, kind, v)])
                for n, (c, v, d) in enumerate(top, 1)
            ),
        ]
        item = self.pack.add_figures(
            f"{label}: {side} among {among}", lines, ciks=[r[0] for r in top], date=last
        )
        self.pack.add_block(
            "bars",
            f"{label}, {side} first",
            {
                "bars": [
                    {"label": self.names.ticker(c), "value": v, "text": format_value(kind, v)}
                    for c, v, _ in top
                ],
                "unit": kind,
                "note": f"Among {among}. {len(rows)} of {len(ciks)} have a saved value. As of"
                f" {day(first)}" + (f" to {day(last)}" if first != last else "") + ".",
            },
            [item],
            words=f"**{label}, {side} first: "
            + joined(
                [f"{short(self.names.name(c))} {format_value(kind, v)}" for c, v, _ in top[:3]]
            )
            + ".**",
        )

    # --- 6. filed figures over time -----------------------------------------------------------

    def filed_history(self, cik: int, items: Sequence[str], *, by: str = "quarter") -> None:
        fin = self._facts_of(cik)
        if fin is None:
            self.pack.miss(f"No filed figures for {self.label(cik)} are stored.")
            return
        revenue = {p.end: p.value for p in history.periods(fin, "revenue", by)}
        for item in items:
            label = history.ITEMS[item]
            held = item in history.BALANCES
            periods = history.periods(fin, item, by)[-(9 if by == "quarter" else 6) :]
            if not periods and item == "diluted_eps" and (each := self.per_share(cik)):
                self.pack.add_figures(
                    f"{self.label(cik)}: earnings per share, from its yearly filing",
                    [
                        (
                            f"The year ended {day(each.year)}, from the yearly filing of"
                            f" {day(each.filed)}",
                            [Figure(label, "price", each.value)],
                        ),
                        "No other year or quarter is in SEC's figures for this company.",
                    ],
                    ciks=[cik],
                    date=each.filed.isoformat(),
                    url=index_url(cik, each.accession),
                )
                continue
            if not periods:
                self.pack.miss(f"{self.label(cik)} has no filed figure for {label.lower()}.")
                continue
            kind = "price" if item == "diluted_eps" else "amount"
            lines: list[Any] = [
                f"{label} at the end of each {by}, from the balance sheets filed with SEC. Newest"
                f" last. {history.WHAT_COUNTS[item]}"
                if held
                else f"{label} by {by}, as filed with SEC. Newest last."
            ]
            newer = self._newer_release(cik, periods[-1], by)
            if newer:
                lines.append(newer)
            points, moved = [], ""
            tax = history.taxed(fin, by) if item == "net_income" else {}
            parts = history.owed(fin, periods) if item == "total_debt" else {}
            for p in periods:
                before = next(
                    (q for q in periods if 350 <= (p.end - q.end).days <= 380 and q.value > 0), None
                )
                figures = [Figure(label, kind, p.value)]
                moved = ""  # the newest period's is the one said
                if before is not None and p.value > 0:
                    change = p.value / before.value - 1
                    moved = f", {'down' if change < 0 else 'up'} {plain(change)} on a year before"
                    figures.append(Figure("against a year before", "percent", change))
                if item in MARGINS and history.of_sales(p.value, revenue.get(p.end)):
                    figures.append(Figure(MARGINS[item], "percent", p.value / revenue[p.end]))
                if p.end in tax:
                    before_tax, rate = tax[p.end]
                    figures.append(Figure("profit before tax", "amount", before_tax))
                    figures.append(Figure("share of it paid in tax", "percent", rate))
                if p.end in parts:
                    figures.append(Figure("of it borrowings", "amount", parts[p.end][0]))
                    figures.append(Figure("of it finance leases", "amount", parts[p.end][1]))
                note = " (worked out: the year less its first nine months)" if p.worked_out else ""
                when = "At" if held else f"{by.capitalize()} ended"
                lines.append((f"{when} {day(p.end)}{note}", figures))
                points.append(
                    {"label": day(p.end), "value": p.value, "text": format_value(kind, p.value)}
                )
            if item == "net_income":
                lines += self._made_of(fin, by, {p.end for p in periods})
            source = self.pack.add_figures(
                f"{self.label(cik)}: {label.lower()} by {by}, as filed",
                lines,
                ciks=[cik],
                date=periods[-1].filed.isoformat(),
                url=f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik:010d}",
            )
            self.pack.add_block(
                "bars",
                f"{self.names.name(cik)}: {label.lower()} by {by}",
                {
                    "bars": points,
                    "unit": kind,
                    "note": f"As filed with SEC. {history.WHAT_COUNTS[item]}"
                    if held
                    else "As filed with SEC.",
                },
                [source],
                words=f"**{short(self.names.name(cik))}'s {label.lower()}"
                f" {'were' if item in PLURAL else 'was'} {points[-1]['text']}**"
                f" on {points[-1]['label']}{moved}."
                if held
                else f"**{short(self.names.name(cik))}'s {label.lower()}"
                f" {'were' if item in PLURAL else 'was'} {points[-1]['text']} in the newest {by}"
                f" filed**, which ended {points[-1]['label']}{moved}.",
            )
        if "total_debt" in items:
            self._new_notes(cik, fin)

    @staticmethod
    def _made_of(fin: Any, by: str, shown: set[date]) -> list[Any]:
        """What each loss shown was made of, from the lines filed beside it."""
        out: list[Any] = []
        for loss in (x for x in history.losses(fin, by) if x.end in shown):
            figures = [
                Figure("net loss", "amount", loss.net),
                Figure("operating income", "amount", loss.operating),
                Figure("income tax", "amount", loss.tax),
            ]
            if loss.goodwill:
                label = "goodwill written down, inside operating income"
                figures.append(Figure(label, "amount", loss.goodwill))
            rest = "everything else, such as interest, investments and the share of other owners"
            figures.append(Figure(rest, "amount", loss.rest))
            out.append((f"What made up the loss of the {by} ended {day(loss.end)}", figures))
        return out

    def reasons(self, cik: int, items: Sequence[str], *, by: str = "quarter") -> None:
        """What the company said drove these figures, from each filing saved: the newest yearly
        reports, and for quarters the newest quarterly one and press release too."""
        terms = list(dict.fromkeys(t for i in items for t in CAUSES.get(i, ())))
        if self.index is None or not terms:
            return
        numbers = self.names.with_old([cik])
        read = []
        for form, most in (("10-K", 3 if by == "year" else 1), ("10-Q", 1), ("8-K", 1)):
            if form != "10-K" and by == "year":
                continue
            rows = self.conn.execute(
                "SELECT DISTINCT f.filed FROM filing_companies f WHERE f.form = ? AND f.cik IN"
                f" ({', '.join('?' * len(numbers))}) AND f.filed IS NOT NULL AND EXISTS (SELECT 1"
                " FROM paragraphs p WHERE p.source_id = f.accession AND (f.form != '8-K' OR"
                " p.section LIKE 'Exhibit 99%')) ORDER BY f.filed DESC LIMIT ?",
                (form, *numbers, most),
            ).fetchall()
            read += [(form, r[0]) for r in reversed(rows)]
        for form, filed in read:
            where = {"ciks": numbers, "forms": [form], "since": filed, "until": filed}
            told = [*FILING_SECTIONS["results_discussion"], *FILING_SECTIONS["press_release"]]
            hits = self.index.search(terms, sections=told, limit=24, **where)
            hits = hits or self.index.search(terms, limit=24, **where)
            itself = "|".join(_ITSELF[i] for i in items if i in _ITSELF)
            if itself:  # the best first, and of those the ones about the figure
                hits.sort(key=lambda h: re.search(itself, h.text, re.I) is None)
            kept = 0
            for hit in hits:
                if kept == REASONS_EACH:
                    break
                if hit.id in self._shown_passages:
                    continue
                said = _CAUSE.search(hit.text) and not table_like(hit.text)
                if said and self.add_passage(hit) is not None:
                    kept += 1
        if read:
            days = [day(f) for form, f in read if form == "10-K"]
            others = [day(f) for form, f in read if form != "10-K"]
            told_in = (
                f"yearly report{'s' if len(days) > 1 else ''} filed {joined(days)}" if days else ""
            )
            newer = (
                f"newer filing{'s' if len(others) > 1 else ''} of {joined(others)}"
                if others
                else ""
            )
            self.pack.searched.append(
                f"Looked for {short(self.names.name(cik))}'s reasons in the"
                f" {' and the '.join(x for x in (told_in, newer) if x)}. No older one is saved."
            )

    def _newer_release(self, cik: int, last: history.Period, by: str) -> str | None:
        """That a press release came out after the next period had ended: SEC's figures only
        follow with the full filing, so these stop one period short of it."""
        ended = last.end + timedelta(days=95 if by == "quarter" else 370)
        row = self.conn.execute(
            "SELECT MAX(f.filed) FROM filing_companies f WHERE f.cik = ? AND f.form = '8-K'"
            " AND f.filed > ? AND f.filed >= ? AND EXISTS (SELECT 1 FROM paragraphs p"
            " WHERE p.source_id = f.accession AND p.section LIKE 'Exhibit 99%')",
            (cik, last.filed.isoformat(), ended.isoformat()),
        ).fetchone()
        if row is None or row[0] is None:
            return None
        return (
            f"These stop at the {by} ended {day(last.end)}. A press release filed {day(row[0])}"
            " may already give a newer one; it isn't in these figures."
        )

    # --- 7. prices ----------------------------------------------------------------------------

    def prices(self, ciks: Sequence[int], span: str = "year") -> None:
        """Daily closes in today's shares, without dividends."""
        series, items, marks, closed = [], [], [], []
        for cik in ciks:
            closes = trading_days(self.prices_store.closes(cik))
            if not closes:
                self.pack.miss(f"No prices are stored for {self.label(cik)}.")
                continue
            splits, last = self.prices_store.splits(cik), closes[-1]
            path = [(d, c / split_factor_after(splits, d, up_to=last[0])) for d, c in closes]
            # From the close the span's change is measured from, so the line and the figure agree.
            shown = self._from(path, last[0] - timedelta(days=CHART_DAYS[span])) or path
            lines: list[Any] = [
                "Daily closing prices in today's shares; changes leave dividends out.",
                (f"Last close, {day(last[0])}", [Figure("price", "price", last[1])]),
            ]
            for label, days in (("month", 30), ("three months", 91), ("year", 365)):
                at = self._from(path, last[0] - timedelta(days=days))
                if at:
                    lines.append(
                        (
                            f"Over the past {label}",
                            [Figure("change", "percent", last[1] / at[0][1] - 1)],
                        )
                    )
            if span == "three_years" and (at := self._from(path, last[0] - timedelta(days=1095))):
                lines.append(
                    (
                        "Over the past three years",
                        [Figure("change", "percent", last[1] / at[0][1] - 1)],
                    )
                )
            before = [c for d, c in self._from(path, date(last[0].year - 1, 12, 31))[:1]]
            if before:
                lines.append(
                    (
                        f"This year so far, from the last close of {last[0].year - 1}",
                        [Figure("change", "percent", last[1] / before[-1] - 1)],
                    )
                )
            year = [(c, d) for d, c in path if d > last[0] - timedelta(days=365)]
            low, high = min(year), max(year)
            lines.append(
                (
                    f"Lowest close in the past year, {day(low[1])}",
                    [Figure("price", "price", low[0])],
                )
            )
            lines.append(
                (
                    f"Highest close in the past year, {day(high[1])}",
                    [Figure("price", "price", high[0])],
                )
            )
            items.append(
                self.pack.add_figures(
                    f"{self.label(cik)}: price", lines, ciks=[cik], date=last[0].isoformat()
                )
            )
            series.append((cik, shown))
            moved = last[1] / shown[0][1] - 1
            closed.append(
                f"**{short(self.names.name(cik))} closed at {format_value('price', last[1])} on"
                f" {day(last[0])}**, {'down' if moved < 0 else 'up'} {plain(moved)} since"
                f" {day(shown[0][0])}."
            )
            marks += [
                {
                    "date": r["created_at"][:10],
                    "label": f"{self.names.ticker(cik)} report: {r['rating'] or 'withheld'}",
                }
                for r in self._reports(cik, 6)
                if r["created_at"][:10] >= shown[0][0].isoformat()
            ]
        if not series:
            return
        alone = len(series) == 1
        # Every line starts on the same day, the first they all have.
        first = max(path[0][0] for _, path in series)
        series = [(cik, [p for p in path if p[0] >= first]) for cik, path in series]
        self.pack.add_block(
            "line",
            f"{self.names.name(series[0][0])}: closing price"
            if alone
            else "Price change since the start of the chart",
            {
                "series": [
                    {
                        "name": short(self.names.name(cik)),
                        "ticker": self.names.ticker(cik),
                        "points": [
                            [d.isoformat(), round(c if alone else c / path[0][1] - 1, 6)]
                            for d, c in path
                        ],
                    }
                    for cik, path in series
                ],
                "marks": marks,
                "unit": "price" if alone else "percent",
                "note": "In today's shares, dividends left out. Prices from Massive, for your own use.",
            },
            items,
            words=" ".join(closed),
        )

    @staticmethod
    def _from(path: Sequence[tuple[date, float]], then: date) -> list[tuple[date, float]]:
        """The closes from the last one on or before a day. Empty when that is long before it."""
        start = max((n for n, (d, _) in enumerate(path) if d <= then), default=None)
        if start is None or (then - path[start][0]).days > NEAR_DAYS:
            return []
        return list(path[start:])

    # --- 8. the rating and what moves it ------------------------------------------------------

    def rating_rules(self, cik: int) -> Item | None:
        """The report on show: its rating, range and the prices that would change the rating."""
        t = self.target(cik)
        if t is None or t.levels_today is None:
            self.no_report(cik)
            return None
        at, close = t.levels_today, t.close
        made = str(t.shown.made_at or at["report_date"])[:10]
        lines: list[Any] = [
            f"Rated {at['rating'] or 'withheld'} by Tearsheet's rules in the report of {day(made)}."
            " The rating is against the company's peer group over the next 12 months.",
        ]
        flags = self.stock(cik).flags
        for label, why in flags:
            lines.append(f"Red flag: {label}. {why}. A red flag holds the rating at Hold.")
        if at["capped"] and not flags:
            lines.append("The rating is capped by a red flag in the report's Risks section.")
        lines.append(Figure("Score, percentile of its peer group", "count", at["score_percentile"]))
        if close is not None:
            lines.append((f"Last close, {day(close[0])}", [Figure("price", "price", close[1])]))
        lines.append(Figure("Price change since the report", "percent", t.since_report))
        lines.append(
            (
                "12-month range",
                [
                    Figure("low", "price", at["bear"]),
                    Figure("middle", "price", at["base"]),
                    Figure("high", "price", at["bull"]),
                ],
            )
        )
        # A red flag holds the rating at Hold at any price, also when the numbers alone give Hold.
        moves = [] if flags else turns(at, close[1] if close is not None else None)
        for turn in moves:
            passed = " (the last close is already past it)" if turn.passed else ""
            lines.append(
                (
                    f"{turn.side} trigger, the price {turn.way} which the rating would"
                    f" {turn.becomes}, everything else as it is{passed}",
                    [Figure("price", "price", turn.price)],
                )
            )
        if at["capped"] or flags:
            lines.append("While the red flag stands, no price would change the rating from Hold.")
        elif at["rating"] is not None and not moves:
            lines.append("No price alone would change the rating.")
        return self.pack.add_figures(
            f"{self.label(cik)}: rating and range",
            lines,
            ciks=[cik],
            report_id=t.shown.report_id,
            date=made,
        )

    # --- 9. the watchlist ---------------------------------------------------------------------

    def watchlist(self) -> None:
        page = watchlist.page(self.conn, self.now)
        rows = page["rows"]
        if not rows:
            self.pack.miss("The watchlist is empty.")
            return
        lines: list[Any] = [f"The watchlist: {len(rows)} companies."]
        table = []
        for r in rows[:60]:
            cik, levels = r["cik"], r["levels"] or {}
            stock = self.standing(cik)
            # A range with an impossible valuation behind it is left out, as everywhere else.
            middle = None if stock.range_fault else r["to_base"]
            figures = [
                Figure("price", "price", r["price"]),
                Figure("change over the past week", "percent", stock.week_change),
                Figure("change since the report", "percent", r["since_report"]),
                Figure("middle of its range against the price", "percent", middle),
            ]
            rating = levels.get("rating") or ("no report" if not r["levels"] else "withheld")
            made = f", report of {day(levels['report_date'][:10])}" if r["levels"] else ""
            lines.append((f"{self.label(cik)}, {rating}{made}", figures))
            table.append(
                [short(self.names.name(cik)), rating, figures[0].written()]
                + [signed(stock.week_change), signed(r["since_report"])]
                + ["left out" if stock.range_fault else signed(middle)]
            )
        item = self.pack.add_figures(
            WATCHLIST, lines, ciks=[r["cik"] for r in rows[:60]], date=page["as_of"]
        )
        self.pack.add_block(
            "table",
            "Your watchlist",
            {
                "columns": [
                    "Stock",
                    "Rating",
                    "Price",
                    "Past week",
                    "Since report",
                    "Middle of range vs price",
                ],
                "rows": table,
                "tickers": [r["ticker"] for r in rows[:60]],
                "note": f"Prices as of {day(page['as_of'])}." if page["as_of"] else None,
            },
            [item],
        )
        events = watchlist.events(self.conn, limit=15)
        if events:
            self.pack.add_text(
                "report",
                "Your watchlist: latest alerts",
                "\n".join(
                    f"{day(e['created_at'][:10])}, {self.label(e['cik'])}: {e['text']}"
                    for e in events
                ),
                ciks=sorted({e["cik"] for e in events}),
                date=events[0]["created_at"][:10],
            )
        else:
            self.pack.miss("No watchlist alert has fired yet.")

    # --- 10. the track record -----------------------------------------------------------------

    def track_record(self, ciks: Sequence[int] = ()) -> Item:
        """How past ratings turned out. Before the first grade, that there is nothing yet."""
        from tearsheet import grading

        db = next(Path(r[2]) for r in self.conn.execute("PRAGMA database_list") if r[1] == "main")
        totals = grading.log_totals(db)
        logged = self.conn.execute("SELECT COUNT(*), MIN(run_at) FROM predictions").fetchone()
        graded = self.conn.execute("SELECT COUNT(DISTINCT prediction_id) FROM grades").fetchone()[0]
        lines: list[Any] = [
            f"The whole log: {totals['label']}. {totals['why']}",
            Figure("Ratings logged", "count", logged[0]),
            Figure("Ratings graded so far", "count", graded),
        ]
        for cik in ciks:
            rows = self.conn.execute(
                "SELECT p.run_at, p.rating, g.horizon_months, g.results_json FROM predictions p"
                " LEFT JOIN grades g ON g.prediction_id = p.prediction_id WHERE p.cik = ?"
                " ORDER BY p.run_at DESC, g.horizon_months LIMIT 12",
                (cik,),
            ).fetchall()
            if not rows:
                lines.append(f"{self.label(cik)}: no rating has been logged.")
            for r in rows:
                head = f"{self.label(cik)}, rated {r['rating']} on {day(r['run_at'][:10])}"
                if r["horizon_months"] is None:
                    lines.append(f"{head}: not graded yet.")
                    continue
                result = json.loads(r["results_json"])
                right = {True: "right", False: "wrong"}.get(result.get("hit"), "not judged")
                lines.append(
                    (
                        f"{head}, after {r['horizon_months']} months: {right}",
                        [Figure("return against its peers", "percent", result.get("excess"))],
                    )
                )
        return self.pack.add_figures(TRACK_RECORD, lines, ciks=list(ciks))

    # --- 11. filing passages ------------------------------------------------------------------

    def search_filings(
        self,
        terms: Sequence[str],
        *,
        ciks: Sequence[int] | None = None,
        forms: Sequence[str] | None = None,
        sections: Sequence[str] | None = None,
        since: str | None = None,
        until: str | None = None,
        limit: int = 12,
        per_company: int | None = None,
    ) -> list[Hit]:
        """The passages that use any of these words, and how much was looked through."""
        if self.index is None:
            self.pack.miss("The filing search isn't ready yet.")
            return []
        numbers = self.names.with_old(list(ciks)) if ciks is not None else None
        parts = [p for s in sections or () for p in FILING_SECTIONS[s]] or None
        where = {"ciks": numbers, "forms": forms or None, "since": since, "until": until}
        hits = self.index.search(
            terms, sections=parts, limit=2 * limit, per_company=per_company, **where
        )
        filings, under = self.index.searched(**where)
        companies = len({self.names.current(c) for c in under})
        said = (
            f"Searched {filings:,} filing{'s' if filings != 1 else ''} from {companies:,}"
            f" compan{'ies' if companies != 1 else 'y'}"
        )
        if not self.index.ready():
            said += " (the search index is still being made, so some may be missing)"
        self.pack.searched.append(said + ".")
        # A passage already shown, on its own or after the line that opens it, isn't shown twice.
        kept: list[Hit] = []
        for hit in hits:
            if len(kept) == limit:
                break
            if hit.id in self._shown_passages:
                kept.append(hit)
            elif (
                not _points_away(hit.text)
                and self.add_passage(hit, read_on=len(kept) < READ_ON) is not None
            ):
                kept.append(hit)
        hits = kept
        if not hits:
            words = ", ".join(f"“{t}”" for t in terms[:6])
            whose = f" for {', '.join(self.label(c) for c in ciks[:6])}" if ciks else ""
            self.pack.miss(
                f"Nothing about {words} was found{whose} in the filing sections saved here."
            )
        return hits

    def add_passage(self, hit: Hit, *, read_on: bool = False) -> tuple[Item, Block] | None:
        """One passage, with what it opens when it is a heading or a table's first line. None
        when nothing comes after it, or what does is shown already. With `read_on`, a short one
        also brings the prose that follows it, where its details often are."""
        assert self.index is not None
        if _ORDERS.search(hit.text):  # talks to whoever reads it, not about the company
            return None
        cik = self.names.current(hit.cik)
        before, after = self.index.before(hit), []
        if _opens(hit.text):
            room = PASSAGE_CHARS - len(hit.text)
            for id_, text in self.index.after(hit, MOST_AFTER):
                if id_ in self._shown_passages:
                    break
                if _ORDERS.search(text):
                    break
                if _PAGE_MARK.match(text):  # between a page's last line and the next one's first
                    continue
                listed = _BULLET.match(text) is not None
                # One passage after it, or a whole list; past another heading, on to its words.
                if after and not listed and not _opens(after[-1][1]):
                    break
                if after and len(text) > room:
                    break
                after.append((id_, text))
                room -= len(text)
            while after and _opens(after[-1][1]):
                after.pop()
            if not after:
                return None
        elif read_on and not table_like(hit.text):
            room = READ_ON_CHARS - len(hit.text)
            for id_, text in self.index.after(hit, MOST_AFTER):
                if _PAGE_MARK.match(text):
                    continue
                if (
                    len(text) > room
                    or id_ in self._shown_passages
                    or _opens(text)
                    or table_like(text)
                    or _points_away(text)
                    or _ORDERS.search(text)
                ):
                    break
                after.append((id_, text))
                room -= len(text)
        whole = "\n".join([hit.text, *(text for _, text in after)])
        if table_like(whole) and "$" not in whole and scale_of(whole, before)[0] is None:
            return None  # a table's row by itself: nobody can tell what its numbers are
        self._shown_passages.update([hit.id, *(id_ for id_, _ in after)])
        title = f"{self.label(cik)}: {hit.form or 'filing'}" + (
            f" filed {day(hit.filed)}" if hit.filed else ""
        )
        item = self.pack.add_text(
            "passage",
            f"{title}, {hit.section}",
            hit.text,
            before=before,
            after=[text for _, text in after],
            ciks=[cik],
            url=hit.url,
            date=hit.filed or None,
            section=hit.section,
            passage_id=hit.id,
        )
        block = self.pack.add_block(
            "passage",
            item.title,
            {"text": item.text, "note": _leads_in(before)},
            [item],
        )
        return item, block
