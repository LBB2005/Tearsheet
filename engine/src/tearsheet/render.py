"""Filling in numbers and rendering the report (design items 31 and 32).

The AI writes numbers only as placeholders: {{metric:…}}, {{value:…}}, {{price:…}},
{{date:…}}, {{consensus:…}} and {{quote:…}}. A sentence with a placeholder not on its call's
list is removed ("unknown placeholder"). The numeric guard runs before placeholders are
filled. The HTML is the only report renderer; all AI and source text goes in as escaped plain
text, and the page carries its own content-security policy.
"""

from __future__ import annotations

import base64
import hashlib
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

from jinja2 import Environment, PackageLoader, select_autoescape

from tearsheet.data.analyst import shown_line
from tearsheet.wording import (
    ADVICE_LINE,
    ADVICE_SHORT,
    HEADING_FIGURES,
    HEADING_JOIN,
    HEADING_SINCE,
    HEADING_UPDATED,
    HEADING_WRITTEN,
)

PLACEHOLDER = re.compile(r"\{\{([a-z_]+:[A-Za-z0-9_.\-]+)\}\}")
CSP = "default-src 'none'; style-src 'unsafe-inline'; img-src data:"
# The one script a page in the app runs (never a file). It does four small things:
# - takes the numbers column's width from the app, which Liam sets by dragging the line between the
#   two columns (app report/numbersWidth.ts), so the column moves with the drag and the page never
#   loads again. Only a message from the app window itself, and only a number, is taken;
# - takes the view from the app's Summary / Full report switch and ⌘1 / ⌘2 in the same way, only
#   "summary" or "full", and goes to it by the page's own link, so nothing loads again
#   (app report/frameView.ts);
# - says which view the page is on, "summary" or "full" and nothing else, as it loads and when a
#   link in it moves to the other, so the app's switch stays true;
# - underlines the tab of the section on show as the Full report scrolls, and keeps it in sight.
# The page's policy allows this script by its hash and nothing else (no other inline script, no
# file, no event handler); the app window's policy names the same hash (app index.html, checked in
# app report/numbersWidth.test.ts).
FRAME_SCRIPT = (
    "(function(){var d=document;"
    'addEventListener("message",function(e){if(e.source!==parent||!e.data)return;'
    "var w=e.data.tearsheetNumbersWidth,v=e.data.tearsheetShowView;"
    'if(typeof w==="number"&&w>=0&&10000>=w)'
    'd.documentElement.style.setProperty("--nums-w",Math.round(w)+"px");'
    'if(v==="summary"||v==="full"){location.hash=v;'
    'var b=d.querySelector(".tscroll");if(b)b.scrollTop=0;say()}});'
    'function say(){var t=d.getElementById(location.hash.slice(1)),v=t&&t.closest(".view");'
    'parent.postMessage({tearsheetReportView:v?v.id:d.body.dataset.view},"*")}'
    'function mark(){var box=d.querySelector(".tscroll"),row=d.querySelector(".pills");'
    "if(!box||!row||!row.offsetWidth)return;"
    "var top=box.getBoundingClientRect().top+70,on=null,"
    "end=box.scrollTop>0&&box.scrollTop+box.clientHeight+2>=box.scrollHeight;"
    'd.querySelectorAll(".rsec").forEach(function(s){'
    "if(!on||end||top>=s.getBoundingClientRect().top)on=s});"
    'row.querySelectorAll("a").forEach(function(a){'
    'var is=on&&a.hash==="#"+on.id;if(is===a.hasAttribute("aria-current"))return;'
    'if(!is)return a.removeAttribute("aria-current");a.setAttribute("aria-current","true");'
    "var r=row.getBoundingClientRect(),b=a.getBoundingClientRect();"
    "if(r.left>b.left)row.scrollLeft-=r.left-b.left;"
    "else if(b.right>r.right)row.scrollLeft+=b.right-r.right})}"
    'addEventListener("hashchange",function(){say();mark()});addEventListener("resize",mark);'
    'addEventListener("DOMContentLoaded",function(){say();mark();'
    'var box=d.querySelector(".tscroll");'
    'if(box)box.addEventListener("scroll",mark,{passive:true})})})()'
)
FRAME_SCRIPT_HASH = (
    "sha256-" + base64.b64encode(hashlib.sha256(FRAME_SCRIPT.encode()).digest()).decode()
)
# The app also writes its two fonts into the page as data: addresses (appearance/report.ts).
APP_CSP = f"{CSP}; font-src data:; script-src '{FRAME_SCRIPT_HASH}'"
# The numbers column beside the text, in the app's two-column layout: the usual width, and the
# least either column keeps as the line between them is dragged or the window narrows. The text
# column gives way first, down to NUMBERS_TEXT_MIN, then the numbers column, down to NUMBERS_MIN.
# The app keeps the same numbers (report/numbersWidth.ts, checked there).
NUMBERS_WIDTH = 420
NUMBERS_MIN = 300
NUMBERS_TEXT_MIN = 380
# The app's layout that follows the frame (column "auto"): both columns from this frame width,
# and below it the one column `side` names. The app reads the same number (report/view.ts).
TWO_COLUMNS_MIN = 860
# The key tiles show in one column only when the frame is (nearly) the whole page: a window from
# its 820 px minimum up to TWO_COLUMNS_MIN with the chart closed. Beside an open chart the frame
# is about 340-730 px, and the Key numbers already sit under the chart there.
KEY_TILES_MIN = 800


@dataclass(frozen=True)
class PlaceholderValue:
    key: str  # "metric:operating_margin"
    kind: str  # percent, ratio, price, amount, count, date, text
    value: Any


def format_value(kind: str, value: Any) -> str:
    if value is None:
        return "not available"
    if kind == "percent":
        return f"{value * 100:.1f}%"
    if kind == "ratio":
        return f"{value:.1f}×"
    if kind == "price":
        return f"${value:,.2f}"
    if kind == "amount":
        sign = "-" if value < 0 else ""
        size = abs(value)
        if size >= 1e9:
            return f"{sign}${size / 1e9:,.1f} billion"
        if size >= 1e6:
            return f"{sign}${size / 1e6:,.1f} million"
        return f"{sign}${size:,.0f}"
    if kind == "count":
        return f"{round(value):,}"
    if kind == "date":
        day = value if isinstance(value, date) else date.fromisoformat(str(value))
        return f"{day.day} {day:%b %Y}"
    return str(value)


def fill(text: str, allowed: dict[str, PlaceholderValue]) -> tuple[str | None, str | None]:
    keys = PLACEHOLDER.findall(text)
    if any(k not in allowed for k in keys):
        return None, "unknown placeholder"
    return PLACEHOLDER.sub(
        lambda m: format_value(allowed[m.group(1)].kind, allowed[m.group(1)].value), text
    ), None


_ENV = Environment(
    loader=PackageLoader("tearsheet", "templates"),
    autoescape=select_autoescape(default=True, default_for_string=True),
)
# The report's "not advice" line (wording.py). The short form sits under the rating; the long form
# opens a report file and closes the report in the app (docs/launch/launch-readiness.md, M5).
_ENV.globals.update(ADVICE_SHORT=ADVICE_SHORT, ADVICE_LINE=ADVICE_LINE)
# Section 1's old consensus line, shortened for reports saved before 0.1.0-beta (data/analyst.py).
_ENV.filters["shown_line"] = shown_line

# The keys of report_numbers.numbers_for. A key that is missing, or numbers that are None, renders
# as "not stored for this report".
NUMBER_KEYS = (
    "rating",
    "score",
    "range",
    "price",
    "estimate",
    "triggers",
    "factors",
    "methods",
    "returns_12m",
    "peer_ratings",
    "economy",
    "metrics",
    "weekly",
    "claims",
    "red_flags",
)
# How each key metric is written; the rest are percentages.
METRIC_KINDS = {"interest_coverage": "ratio", "operating_cash_flow_to_net_income": "ratio"}
# The four red-flag checks (flags.py), in the order the meter shows them.
RED_FLAG_LABELS = {
    "restatement": "Restatement",
    "material_weakness": "Material weakness",
    "going_concern": "Going concern",
    "risk_factor_change": "Risk-factor change",
}


def _safe_url(url: str | None) -> str | None:
    return url if url and url.startswith("https://") else None


def _anchor(mode: str, frag: str) -> str:
    """A link to a part of the same page. Inside the app's srcdoc frame a bare "#frag" resolves
    against the app's own address, so app mode names the srcdoc document."""
    return f"about:srcdoc#{frag}" if mode == "app" else f"#{frag}"


# The views the app can open bigger. app/src/main/views.test.ts checks this against VIEWS in
# navigation.ts, so the two lists can't drift apart.
OPEN_VIEWS = (
    "price",
    "factors",
    "metrics",
    "methods",
    "returns",
    "flags",
    "economy",
    "rings",
    "analysts",
)
_TABLE_VIEW = re.compile(r"table-[a-z_]{1,32}")
# A saved report's id, as the download links carry it (app main/navigation.ts checks the same).
_REPORT_ID = re.compile(r"[A-Za-z0-9._-]{1,80}")
_OPEN_ITEM = re.compile(r"[A-Za-z0-9_.\-]{1,64}")


def open_link(view: str, item: object = None) -> str | None:
    """A tearsheet://open link that asks the app to show a chart or table bigger. A view the app
    doesn't know gives None, so a template slip shows up as a missing link rather than a dead
    one. An item that doesn't look like a stored code is dropped, and the view still opens."""
    try:
        if view not in OPEN_VIEWS and not _TABLE_VIEW.fullmatch(view):
            return None
        link = f"tearsheet://open/{view}"
        if item is not None and _OPEN_ITEM.fullmatch(str(item)):
            link += f"/{item}"
        return link
    except Exception:
        return None


def _metric_text(name: str, value: float | None) -> str:
    return format_value(METRIC_KINDS.get(name, "percent"), value)


_AGE_WHY = re.compile(r"\d+ days? old")
_ON_DATE = re.compile(r" on \d{1,2} [A-Z][a-z]{2}(?: \d{4})?")


def _lower_first(text: str) -> str:
    return text[:1].lower() + text[1:]


def _local_day(value: Any) -> date | None:
    """The day of an ISO date or datetime on the Mac's clock, as the PDF footer reads it. A
    bare date, or a time with no zone, is already that day."""
    try:
        moment = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    return (moment.astimezone() if moment.tzinfo else moment).date()


# How a report's `run_at` is written (pipeline.save): "27 Nov 2026 06:02 UTC".
_RUN_AT = "%d %b %Y %H:%M UTC"


def version_year(report: dict[str, Any]) -> int | None:
    """The year of the version a page shows (its run date, on the Mac's calendar), for dating
    its sections' lines. `run_at` reads "27 Nov 2026 06:02 UTC"; an ISO date or time is read
    too."""
    run_at = str(report.get("run_at") or "")
    try:
        moment = datetime.strptime(run_at, _RUN_AT).replace(tzinfo=UTC)
    except ValueError:
        day = _local_day(run_at)
        return day.year if day else None
    return moment.astimezone().year


def origin_line(
    origin: dict[str, Any] | None, *, sentences: list[dict[str, Any]], year: int | None = None
) -> str | None:
    """The date line under a section heading of an updated version, from the section's `origin`
    (section_refresh), or None for a section of a full report. Dates read "5 Nov", with the year
    added when it isn't `year`, the year of the version shown. A section carried late (found out
    of date after the refresh was confirmed, and left as it was) says when it was written, then
    why it is late: "Written 5 Nov · a new 10-Q came out on 27 Nov, after this refresh was
    confirmed"."""
    if not origin:
        return None
    why = str(origin.get("why") or "")
    status = origin.get("status")

    def day(value: Any) -> str | None:
        d = _local_day(value)
        if d is None:
            return None
        return f"{d.day} {d:%b}" + (f" {d.year}" if year is not None and d.year != year else "")

    written = day(origin.get("written_at"))
    if status not in ("rewritten", "carried", "late") or written is None:
        return why or None
    parts = []
    if status == "rewritten":
        parts.append(HEADING_UPDATED.format(day=written))
        if why and not _AGE_WHY.fullmatch(why) and not why.startswith("No new"):
            parts.append(_lower_first(_ON_DATE.sub("", why)))
        return HEADING_JOIN.join(parts)
    parts.append(HEADING_WRITTEN.format(day=written))
    if status == "late":
        if why:
            parts.append(_lower_first(why))
    elif why.startswith("No new"):
        parts.append(HEADING_SINCE.format(why=_lower_first(why)))
    elif why and not _AGE_WHY.fullmatch(why):
        parts.append(_lower_first(why))
    if any(re.search(r"\d", str(s.get("text") or "")) for s in sentences):
        as_of = day(origin.get("figures_as_of")) or written
        parts.append(HEADING_FIGURES.format(day=as_of))
    return HEADING_JOIN.join(parts)


def _source_labels(report: dict[str, Any]) -> Callable[[dict[str, Any]], str | None]:
    """A short name for each cited source: the filing's form and item ("10-K, Item 1A"), or the
    article's publisher and date. None when neither is known."""
    forms = {
        f.get("accession"): f.get("form")
        for f in report.get("filings") or []
        if isinstance(f, dict) and f.get("form")
    }
    articles = {
        link.get("url"): ", ".join(
            str(x) for x in (link.get("publisher"), link.get("published")) if x
        )
        for section in report.get("sections") or []
        if isinstance(section, dict)
        for link in section.get("links") or []
        if isinstance(link, dict) and link.get("url") and link.get("publisher")
    }

    def label(citation: dict[str, Any]) -> str | None:
        accession, _, rest = str(citation.get("id") or "").partition("#")
        if accession in forms:
            item = re.sub(r"^Part [IV]+ ", "", rest.split("#", 1)[0].replace("_", " ")).strip()
            return f"{forms[accession]}, {item}" if item else forms[accession]
        return articles.get(citation.get("url")) or None

    return label


def render_html(
    report: dict[str, Any],
    *,
    mode: str,
    view: str = "summary",
    column: str = "both",
    narrow: bool = False,
    side: str = "text",
    motion: bool = True,
    numbers: dict[str, Any] | None = None,
    analysts: dict[str, Any] | None = None,
    report_id: str | None = None,
) -> str:
    """`mode` is "app" (with flag and re-read links) or "file" (terminal mode: claim IDs shown,
    no tearsheet: links). `view` is the text view shown first ("summary" or "full"); `column` is
    "both", or "numbers" or "text" alone for beside the chart, or "auto": both columns, laid out
    by the frame's own width, so the app can open, close and resize the chart without loading
    the report again. From TWO_COLUMNS_MIN px both show; below it, the one `side` names.
    With "auto" the row of five key-number tiles is always in the page, above the text, and the
    page's own CSS shows it only in one column that is (nearly) the whole page, from
    KEY_TILES_MIN to TWO_COLUMNS_MIN, so the window crossing 1,100 px never needs the report
    loaded again. `narrow` adds the tiles to the text column
    alone ("text"); it no longer changes "auto". `motion` False leaves out the entrance motion, for a frame loaded
    after the report was already on show. A file is read without the app, so it always shows
    both columns, stacked, with the Full view open.

    `analysts` is analystdb's panel (data/analystdb.py), asked for as the report opened: its
    figures, or the quiet line when analystdb couldn't answer. None leaves it out, and the page
    is then exactly as before. While the figures show, section 1's stored line saying the
    consensus is not available is left off the page; the stored report keeps it. A file never
    shows the panel."""
    if mode not in ("app", "file"):
        raise ValueError(mode)
    if view not in ("summary", "full"):
        raise ValueError(view)
    if column not in ("both", "numbers", "text", "auto"):
        raise ValueError(column)
    if side not in ("text", "numbers"):
        raise ValueError(side)
    # readouts.py imports format_value from this module, so it is imported here, when a page is
    # drawn, rather than at the top, where the two modules would import each other in a loop.
    from tearsheet import readouts
    from tearsheet.data.analyst import NOT_AVAILABLE_SHOWN

    if mode == "file":
        view, column, side = "full", "both", "text"
    given = numbers or {}
    # analystdb is Liam's own local service: where it doesn't answer, there is no panel at all
    # (launch-readiness S3). Only "has none for this company" keeps the panel's quiet line.
    if mode != "app" or (analysts and analysts.get("state") == "down"):
        analysts = None
    # "link" is Massive's: a line that opens the side view, and no figures.
    shows_analysts = bool(analysts) and analysts.get("state") in ("ok", "link")
    key_tiles = column == "auto" or (bool(narrow) and column == "text")
    return _ENV.get_template("report.html.j2").render(
        r=readouts.shown_tables(report),
        n={key: given.get(key) for key in NUMBER_KEYS},
        analysts=analysts or None,
        hide_line=NOT_AVAILABLE_SHOWN if shows_analysts else None,
        mode=mode,
        view=view,
        column=column,
        side=side,
        motion=motion,
        two_min=TWO_COLUMNS_MIN,
        keys_min=KEY_TILES_MIN,
        key_tiles=key_tiles,
        csp=APP_CSP if mode == "app" else CSP,
        frame_script=FRAME_SCRIPT if mode == "app" else None,
        nums_width=NUMBERS_WIDTH,
        nums_min=NUMBERS_MIN,
        nums_text_min=NUMBERS_TEXT_MIN,
        safe_url=_safe_url,
        anchor=lambda frag: _anchor(mode, frag),
        fmt=format_value,
        metric_text=_metric_text,
        source_label=_source_labels(report),
        origin_of=lambda s: origin_line(
            s.get("origin"), sentences=s.get("sentences") or [], year=version_year(report)
        ),
        red_flag_labels=RED_FLAG_LABELS,
        ro=readouts,
        open_link=open_link,
        report_id=report_id if mode == "app" and _REPORT_ID.fullmatch(report_id or "") else None,
    )
