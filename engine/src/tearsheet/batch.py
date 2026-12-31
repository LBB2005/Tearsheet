"""Several reports from one list: the line (Liam's pick, 7 Nov 2026).

The app hands the engine a list of companies, and the engine writes them side by side, up to
config.REPORTS_IN_PARALLEL at once (one at a time until 30 Dec 2026). Each is
an ordinary full report, so its numbers, citations and checks are the same as a single report's,
and so is the prediction log's rule: a company's first rated report in 30 days is its official
prediction. `plan` says which companies will make one before anything starts.

The line holds as many companies as Liam adds, up to the whole S&P 500 (8 Nov 2026: about 500
reports, 35 hours). A list may be pasted with commas, new lines or spaces between tickers. A
company that already has a report is written again as a full report, planned as an updated
version (the server checks SEC's filing list for what is out of date), or left out.

The line is kept in the settings table, so quitting Tearsheet doesn't lose it. When the app opens
again the line is paused, and it starts only when Liam says carry on. A problem that would stop
every report after it (the plan's usage limit, a sign-out, SEC blocking, the safety check, no AI
tool) pauses the line, and Resume carries on with the stopped report and then the rest. A problem
with one company marks that one stopped, and the line moves on. The reports beside the one that
met the problem run to their own end; those the same problem stops too are `held`, and go again
when the line goes on.

The plan's usage limit is the one pause that ends by itself (Liam, 8 Nov 2026): the line waits
until the limit resets (`wait_until`, from the reset time the tool gave, or an hour when it gave
none), then resumes the stopped report and goes on. Liam's plan is also kept from running out
between reports: past 80% of its 5-hour window the line waits for that window to reset, so Liam
keeps the last 20%; past 80% of its weekly window the line asks him before it goes on, once a
week. Such a wait never survives a quit: the line comes back paused.

A line can also be set to start later (`schedule`, Liam, 15 Dec 2026): it is paused as SCHEDULED
until its time, then starts by itself. That wait is Liam's own, so it does survive a quit, unless
its time passed while Tearsheet was closed.
"""

from __future__ import annotations

import json
import re
import sqlite3
import statistics
from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import asdict, dataclass, field, fields, replace
from datetime import UTC, date, datetime, timedelta, tzinfo
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from tearsheet import wording
from tearsheet.ai.schemas import SectionKey
from tearsheet.predictions import WINDOW, slot_open
from tearsheet.resolve import HoldingsView, NotCovered, canonical_ticker, resolve

if TYPE_CHECKING:
    from tearsheet.section_refresh import Status

# The settings row the line is kept in (an internal value, not a user setting).
SETTING = "report_line"
# Problems that would stop every report after the one that met them.
PAUSE_CODES = frozenset(
    {"USAGE_LIMIT", "AUTH_EXPIRED", "SEC_BLOCKED", "LOCKDOWN_FAILED", "NO_TOOL", "AI_UNAVAILABLE"}
)
# The pause a line comes back with when Tearsheet opens again.
REOPENED = "REOPENED"
# Liam chose when the line starts (schedule): it waits until then.
SCHEDULED = "SCHEDULED"
# No internet: OFFLINE_AFTER reports in a row couldn't reach SEC, Massive or FRED at all. The
# line waits OFFLINE_WAIT, then writes those companies again and goes on, instead of failing
# every company left.
OFFLINE = "OFFLINE"
OFFLINE_AFTER = 2
OFFLINE_WAIT = timedelta(minutes=15)
# The line itself met an unexpected error (server._run_line): it waits for Carry on.
LINE_ERROR = "LINE_ERROR"
# The plan's 5-hour window is past USAGE_SHARE: the line waits for it to reset.
USAGE_HIGH = "USAGE_HIGH"
# The plan's weekly window is past USAGE_SHARE: the line asks Liam before it goes on.
USAGE_WEEK = "USAGE_WEEK"
USAGE_SHARE = 0.8
# A usage limit's wait runs a little past the reset time, so the plan has surely reset, and is
# never shorter than MIN_WAIT, so a reset time already gone can't make the line try again and
# again. A limit with no reset time is tried again after RETRY_AFTER.
RESET_MARGIN = timedelta(minutes=2)
MIN_WAIT = timedelta(minutes=5)
RETRY_AFTER = timedelta(hours=1)
# How long a carry on past the weekly 80% lasts when the tool gave no reset time.
WEEK = timedelta(days=7)
# The finished runs a typical report's time and AI calls are taken from (the latest ones).
TYPICAL_RUNS = 20
TYPICAL_MIN_RUNS = 3
# Pauses the server sets (pause()) when the safety check on a never-checked writing tool is
# stopped, or can't finish (first-run design §5). A full pass carries the line on. A failed
# check needs no code of its own: its block ends the next report with LOCKDOWN_FAILED.
SAFETY_CHECK_STOPPED = "SAFETY_CHECK_STOPPED"
SAFETY_CHECK_UNFINISHED = "SAFETY_CHECK_UNFINISHED"
SAFETY_PAUSES = frozenset({SAFETY_CHECK_STOPPED, SAFETY_CHECK_UNFINISHED})
# An updated version's estimate (update_estimate). One section's write and check, until a full
# run has measured it: (narrate + skeptic calls) / sections written, the median of the latest
# TYPICAL_RUNS finished full runs.
SECTION_CALLS = 3
# Each new filing a rewritten section reads (its items' reads), and News's link search.
CALLS_PER_NEW_FILING = 2
LINK_SEARCH_CALLS = 1
# The steps that make AI calls (pipeline.STEPS): the link search, the filings' reads, the
# sections' writing and their checks. The rest is code, which every update runs (R28).
AI_STEPS = frozenset({"news", "extract", "narrate", "verify"})


@dataclass
class Entry:
    """One company in the line."""

    ticker: str
    name: str
    cik: int
    # Whether a rated report would be its official prediction (no official one in 30 days).
    official: bool
    run_id: str | None = None
    # Once finished: ready, stopped (the report so far was saved), failed or cancelled.
    outcome: str | None = None
    report_id: str | None = None
    code: str | None = None
    message: str | None = None
    # Once finished: whether Resume can carry its run on (a stopped run can, a failed one can't).
    resumable: bool | None = None
    # "full", or "update": an updated version of the company's newest report. A line saved by
    # a build before updates has none of these fields; its entries load as full reports.
    kind: str = "full"
    # An update's sections to rewrite, exactly ([] = the numbers only); None rewrites whatever
    # is out of date when its turn comes.
    sections: list[str] | None = None
    # An update's sections as the plan's SEC check found them (protocol SectionStatus).
    statuses: list[dict] | None = None
    # About how many AI calls the update takes, and the most if the rating changes.
    calls: int | None = None
    calls_max: int | None = None
    # When the entry was added to the line (ISO): an update's refresh was confirmed then, so a
    # filing after it is late (section_refresh.UpdatePlan.confirmed_at).
    added_at: str | None = None
    # Stopped by a problem that paused the line: it is written again (or resumed) when the line
    # goes on, unless it is the one Liam skips.
    held: bool = False

    def item(self) -> dict[str, Any]:
        return {k: v for k, v in asdict(self).items() if k not in ("cik", "added_at", "held")}


@dataclass
class Pause:
    code: str
    message: str
    reset_at: str | None = None
    fix_command: str | None = None
    # The stopped report that Resume carries on with, if there is one.
    run_id: str | None = None
    # When the line carries on by itself (ISO, UTC): a usage limit's reset, the 5-hour window's,
    # or the time Liam chose. None: it waits for Liam.
    wait_until: str | None = None
    # The plan's usage behind a USAGE_HIGH or USAGE_WEEK pause, 0 to 1; None when the tool only
    # warned, without a number.
    used: float | None = None


@dataclass
class Skip:
    """A company left out of the line, and why, in plain words. `kind` groups them on screen:
    unknown (not found), twice (listed twice), in_line (already waiting), has_report (Leave out:
    it has a report), up_to_date (an update with nothing out of date and no official slot open),
    unchecked (SEC's filing list didn't answer for it), and for the take line no_report and
    recent (a take from the last few days). `cik` is the company's when it was found, for when
    its official slot opens (next_slots); it isn't sent to the app."""

    query: str
    reason: str
    kind: str = "unknown"
    cik: int | None = None


@dataclass
class Reading:
    """One usage window of Liam's AI plan, as the tool last said: `window` is 5h or week, `used`
    0 to 1 (None when it only warned), `resets_at` ISO in UTC when it said."""

    window: str
    used: float | None
    resets_at: str | None = None
    warned: bool = False

    def high(self) -> bool:
        return self.used >= USAGE_SHARE if self.used is not None else self.warned


def _entry(data: dict[str, Any]) -> Entry:
    names = {f.name for f in fields(Entry)}
    return Entry(**{k: v for k, v in data.items() if k in names})


def _again(entry: Entry) -> None:
    """Clear how the entry ended; its run_id is the caller's to keep or not."""
    entry.outcome = entry.report_id = entry.code = entry.message = entry.resumable = None
    entry.held = False


def _pause(data: dict[str, Any]) -> Pause:
    names = {f.name for f in fields(Pause)}
    return Pause(**{k: v for k, v in data.items() if k in names})


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _day(at: datetime) -> str:
    """ "Nov 2", on Liam's calendar."""
    local = at.astimezone()
    return f"{local:%b} {local.day}"


# --- reset times -----------------------------------------------------------------------------

_MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
_CLOCK = re.compile(
    r"(?:\b(?P<mon>[A-Za-z]{3,9})\.?\s+(?P<day>\d{1,2}),?\s+(?:at\s+)?)?"
    r"\b(?P<h>\d{1,2})(?::(?P<m>\d{2}))?\s*(?P<ap>am|pm)?\b"
    r"(?:\s*\((?P<tz>[A-Za-z_]+(?:/[A-Za-z_+\-]+)*)\))?",
    re.IGNORECASE,
)


def _aware(at: datetime) -> datetime:
    return at if at.tzinfo else at.replace(tzinfo=UTC)


def reset_moment(text: Any, now: datetime, *, local: tzinfo | None = None) -> datetime | None:
    """When a usage limit resets, from what the tool said: a time stamp, a Unix time, or words
    such as "3am", "3:40pm (Europe/London)" or "Nov 10, 3pm". A clock time already past today
    is tomorrow's. None when it can't be read."""
    if text is None or text == "":
        return None
    if isinstance(text, int | float) or (
        isinstance(text, str) and text.strip().isdigit() and len(text.strip()) >= 9
    ):
        try:
            return datetime.fromtimestamp(int(text), UTC)
        except (OverflowError, OSError, ValueError):
            return None
    words = str(text).strip()
    try:
        return _aware(datetime.fromisoformat(words.replace("Z", "+00:00"))).astimezone(UTC)
    except ValueError:
        pass
    found = _CLOCK.search(words)
    if not found:
        return None
    hour, minute, half = int(found["h"]), int(found["m"] or 0), (found["ap"] or "").lower()
    if half:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if half == "pm" else 0)
    elif hour > 23 or found["m"] is None:
        return None  # a bare number isn't a time
    if minute > 59:
        return None
    zone: tzinfo | None = local
    if found["tz"]:
        try:
            zone = ZoneInfo(found["tz"])
        except (ZoneInfoNotFoundError, ValueError):
            pass
    # With no zone given, the Mac's own: worked out on a plain local clock time and given its
    # offset last, so "3am" the morning after a clock change isn't an hour out.
    base = (
        now.astimezone(zone).replace(tzinfo=None) if zone else now.astimezone().replace(tzinfo=None)
    )
    month = _MONTHS.get((found["mon"] or "")[:3].lower())
    try:
        if month:
            at = datetime(base.year, month, int(found["day"]), hour, minute)
            if at < base - timedelta(days=180):
                at = at.replace(year=base.year + 1)
        else:
            at = base.replace(hour=hour, minute=minute, second=0, microsecond=0)
            if at <= base:
                at += timedelta(days=1)
    except ValueError:  # "Nov 31", or 29 Feb in a year without it
        return None
    return (at.replace(tzinfo=zone) if zone else at.astimezone()).astimezone(UTC)


def _wait_until(reset: Any, now: datetime) -> str:
    at = reset_moment(reset, now)
    wait = max(at + RESET_MARGIN, now + MIN_WAIT) if at else now + RETRY_AFTER
    return wait.astimezone(UTC).isoformat()


# --- the plan's usage ------------------------------------------------------------------------


def _share(value: Any) -> float | None:
    try:
        used = float(value)
    except (TypeError, ValueError):
        return None
    return used / 100 if used > 1 else used


def _iso(value: Any) -> str | None:
    if value is None or value == "":
        return None
    at = reset_moment(value, datetime.now(UTC))
    return at.isoformat() if at else None


def _readings(info: dict[str, Any]) -> Iterator[Reading]:
    windows = info.get("windows")
    if isinstance(windows, list):  # Codex: each window, with how much is used
        for w in windows:
            if isinstance(w, dict) and w.get("window") in ("5h", "week"):
                yield Reading(w["window"], _share(w.get("used")), _iso(w.get("resets_at")))
        return
    kind = str(info.get("type") or "")
    window = "5h" if kind == "five_hour" else "week" if kind.startswith("seven_day") else None
    if window is None:
        return
    yield Reading(
        window,
        _share(info.get("utilization")),
        _iso(info.get("resets_at")),
        warned=info.get("status") == "allowed_warning",
    )


def usage_readings(rate_limits: Iterable[dict[str, Any] | None]) -> dict[str, Reading]:
    """The latest reading of each usage window from a run's AI calls, taken in call order:
    Claude Code's rate-limit events and Codex's rate-limit updates (ai/client.py's CallRecord)."""
    # Claude Code has several weekly windows (seven_day, seven_day_opus, seven_day_sonnet):
    # the latest reading of each, then the fullest of them stands for the week, so a low
    # model-only window read last can't hide a weekly window past 80%.
    latest: dict[tuple[str, str], Reading] = {}
    for info in rate_limits:
        if isinstance(info, dict):
            kind = str(info.get("type") or "")
            for reading in _readings(info):
                latest[(reading.window, kind)] = reading
    out: dict[str, Reading] = {}
    for (window, _), reading in latest.items():
        if window not in out or _fuller(reading, out[window]):
            out[window] = reading
    return out


def _fuller(a: Reading, b: Reading) -> bool:
    """Whether reading `a` says its window is fuller than `b` does."""
    return (a.high(), a.used if a.used is not None else -1.0) > (
        b.high(),
        b.used if b.used is not None else -1.0,
    )


def _gone(resets_at: str | None, now: datetime) -> bool:
    at = reset_moment(resets_at, now) if resets_at else None
    return at is not None and at <= now


def _percent(reading: Reading) -> str:
    return f"at {round(reading.used * 100)}%" if reading.used is not None else "close to its limit"


# --- what the reports so far say -------------------------------------------------------------


def finished_reports(conn: sqlite3.Connection) -> dict[int, datetime]:
    """Each company's latest finished report (its narrative complete), by CIK."""
    out: dict[int, datetime] = {}
    rows = conn.execute(
        "SELECT u.cik, r.created_at FROM reports r JOIN runs u ON u.run_id = r.run_id"
        " WHERE r.narrative_complete = 1 AND u.cik IS NOT NULL"
    )
    for cik, created in rows:
        try:
            at = _aware(datetime.fromisoformat(str(created).replace("Z", "+00:00")))
        except ValueError:
            continue
        if cik not in out or at > out[cik]:
            out[cik] = at
    return out


def finished_versions(conn: sqlite3.Connection) -> dict[int, datetime]:
    """Each company's newest finished full-method report that isn't hidden, by CIK: a report
    Leave out leaves the company out for, and an update can carry its sections from. Unlike
    finished_reports, a hidden report or a slice doesn't count."""
    out: dict[int, datetime] = {}
    rows = conn.execute(
        "SELECT u.cik, r.created_at FROM reports r JOIN runs u ON u.run_id = r.run_id"
        " WHERE u.cik IS NOT NULL AND u.mode = 'full' AND r.narrative_complete = 1"
        " AND r.report_id NOT IN (SELECT report_id FROM hidden_reports)"
    )
    for cik, created in rows:
        try:
            at = _aware(datetime.fromisoformat(str(created).replace("Z", "+00:00")))
        except ValueError:
            continue
        if cik not in out or at > out[cik]:
            out[cik] = at
    return out


def _latest_prediction(conn: sqlite3.Connection, cik: int, now: datetime) -> datetime | None:
    row = conn.execute(
        "SELECT MAX(run_at) FROM predictions WHERE cik = ? AND run_at <= ?", (cik, now.isoformat())
    ).fetchone()
    return _aware(datetime.fromisoformat(row[0])) if row and row[0] else None


def next_slots(
    conn: sqlite3.Connection, ciks: Iterable[int], *, now: datetime
) -> list[tuple[date, int]]:
    """When official predictions open again for these companies: for each whose slot isn't open
    now (slot_open's 30-day rule), the day its 30 days since its last official prediction end,
    on the Mac's calendar, with how many end that day, soonest first. A company whose slot is
    open, or that was never predicted, isn't counted; one named twice counts once."""
    days: Counter[date] = Counter()
    for cik in set(ciks):
        if slot_open(conn, cik, now):
            continue
        last = _latest_prediction(conn, cik, now)
        if last is not None:
            days[(last + WINDOW).astimezone().date()] += 1
    return sorted(days.items())


def typical_report(conn: sqlite3.Connection) -> dict[str, int] | None:
    """How long one of Liam's reports usually takes and how many AI calls it makes: the median
    of his latest finished full runs. None until there are a few. `code_seconds`, once those
    runs recorded their step times: the median time of the steps that make no AI call
    (code_seconds), which an update runs whatever it rewrites (R28)."""
    rows = conn.execute(
        "SELECT r.started_at, r.ended_at, r.ai_calls, t.json FROM runs r"
        " LEFT JOIN step_outputs t ON t.run_id = r.run_id AND t.step = 'timings'"
        " WHERE r.mode = 'full' AND r.status = 'done' AND r.updates_report_id IS NULL"
        " AND r.ended_at IS NOT NULL ORDER BY r.started_at DESC LIMIT ?",
        (TYPICAL_RUNS,),
    ).fetchall()
    seconds, calls, code = [], [], []
    for started, ended, ai_calls, timings in rows:
        try:
            took = (
                _aware(datetime.fromisoformat(ended)) - _aware(datetime.fromisoformat(started))
            ).total_seconds()
        except (TypeError, ValueError):
            continue
        if took > 0:
            seconds.append(took)
            calls.append(int(ai_calls or 0))
            spent = code_seconds(timings)
            if spent is not None:
                code.append(spent)
    if len(seconds) < TYPICAL_MIN_RUNS:
        return None
    typical = {
        "seconds": round(statistics.median(seconds)),
        "ai_calls": round(statistics.median(calls)),
        "runs": len(seconds),
    }
    if code:
        typical["code_seconds"] = round(statistics.median(code))
    return typical


def code_seconds(timings: str | None) -> float | None:
    """A run's time in the steps that make no AI call (pipeline.STEPS less AI_STEPS), from its
    `timings` step output; None when it recorded none of them."""
    from tearsheet.pipeline import STEPS

    try:
        steps = json.loads(timings or "").get("steps") or {}
        spent = [
            float(v)
            for k, v in steps.items()
            if k in STEPS
            and k not in AI_STEPS
            and isinstance(v, int | float)
            and not isinstance(v, bool)
        ]
    except (AttributeError, TypeError, ValueError):
        return None
    return sum(spent) if spent else None


def section_calls(conn: sqlite3.Connection) -> float:
    """The AI calls one section's write and check takes: the median of (narrate + skeptic
    calls) / sections written over the latest TYPICAL_RUNS finished full runs (an update's runs
    left out), from their `timings` and `narrate` step outputs. SECTION_CALLS until one has
    been measured."""
    rows = conn.execute(
        "SELECT t.json, n.json FROM runs r"
        " JOIN step_outputs t ON t.run_id = r.run_id AND t.step = 'timings'"
        " JOIN step_outputs n ON n.run_id = r.run_id AND n.step = 'narrate'"
        " WHERE r.mode = 'full' AND r.status = 'done' AND r.updates_report_id IS NULL"
        " ORDER BY r.started_at DESC LIMIT ?",
        (TYPICAL_RUNS,),
    ).fetchall()
    per_section: list[float] = []
    for timings, narrate in rows:
        try:
            ai = json.loads(timings).get("ai") or {}
            written = len(json.loads(narrate).get("sections") or [])
            calls = sum(
                int((ai.get(task) or {}).get("calls") or 0) for task in ("narrate", "skeptic")
            )
        except (AttributeError, TypeError, ValueError):
            continue
        if written > 0:
            per_section.append(calls / written)
    return statistics.median(per_section) if per_section else float(SECTION_CALLS)


def rewrite_calls(status: Status, per_section: float) -> int:
    """About how many AI calls a section's rewrite takes: its write and check (`per_section`),
    2 more for each new filing it reads, and 1 more for News's link search."""
    calls = per_section + CALLS_PER_NEW_FILING * len(status.new_docs)
    if status.key is SectionKey.NEWS:
        calls += LINK_SEARCH_CALLS
    return round(calls)


def update_estimate(
    conn: sqlite3.Connection,
    statuses: list[Status],
    *,
    writes: Iterable[SectionKey],
    per_section: float | None = None,
) -> tuple[int, int]:
    """An updated version's (calls, calls_max). `calls` adds up the rewrites of the sections in
    `writes` (rewrite_calls, so it is the sum of those sections' own calls). `calls_max` adds,
    for each carried section (one with a version to carry it from), one skeptic check against a
    changed rating and the rewrite it may send the section to, its new filings' reads included.
    `per_section` is section_calls(conn), when the caller already has it. Its time is the app's
    to work out (updateSeconds, from typical_report's code_seconds and its calls), so the plan
    card, the Refresh confirm and the line's strip all time an update the same way."""
    if per_section is None:
        per_section = section_calls(conn)
    writes = set(writes)
    calls = sum(rewrite_calls(s, per_section) for s in statuses if s.key in writes)
    calls_max = calls + sum(
        1 + rewrite_calls(s, per_section)
        for s in statuses
        if s.key not in writes and s.from_report_id is not None
    )
    return calls, calls_max


@dataclass
class ReportLine:
    waiting: list[Entry] = field(default_factory=list)
    # Every report being written now, the one that started first first (`writing`).
    together: list[Entry] = field(default_factory=list)
    finished: list[Entry] = field(default_factory=list)
    paused: Pause | None = None
    # Raised by clear(), so a report that ends after Cancel all isn't counted in a new line.
    round: int = 0
    # Until when Liam's carry on past the weekly 80% holds (ISO): the week's reset.
    week_ok_until: str | None = None
    # Reports in a row that ended for want of a connection (not kept across a quit).
    offline_in_a_row: int = 0

    # --- what is in it ----------------------------------------------------------------------

    @property
    def writing(self) -> Entry | None:
        """The report being written, the first of them when there are several."""
        return self.together[0] if self.together else None

    def idle(self) -> bool:
        """Nothing waiting, nothing being written and no pause: a new line may start afresh."""
        return not self.waiting and self.writing is None and self.paused is None

    def _taken(self) -> set[int]:
        return {e.cik for e in (*self.waiting, *self.together)}

    def plan(
        self,
        queries: list[str],
        *,
        holdings: HoldingsView,
        tickers: dict[str, int],
        aliases: dict[str, int],
        conn: sqlite3.Connection,
        now: datetime,
        existing: str = "full",
    ) -> tuple[list[Entry], list[Skip]]:
        """Each query looked up the way step 1 looks it up, on the bundled S&P 500 list. Nothing
        changes: `add` takes the entries. `existing` says what becomes of a company that already
        has a finished report (one that isn't hidden): "full" writes it again, "leave" leaves it
        out (has_report), and "update" plans it as a full entry here, which the server's SEC
        check (server._check_updates) makes an update or leaves out."""
        entries: list[Entry] = []
        skipped: list[Skip] = []
        in_line = self._taken()
        listed: set[int] = set()  # the companies this plan has looked at, added or left out
        reports = finished_versions(conn) if existing == "leave" else {}

        def look_up(query: str) -> None:
            try:
                found = resolve(query, tickers, holdings, aliases=aliases)
            except NotCovered as exc:
                reason = str(exc)
                if exc.candidates:
                    reason += " Did you mean " + " or ".join(exc.candidates) + "?"
                skipped.append(Skip(query, reason, "unknown"))
                return
            ticker, cik = found.rated_ticker, found.cik
            if cik in listed:
                skipped.append(Skip(query, f"{ticker} is listed twice.", "twice", cik))
                return
            if cik in in_line:
                skipped.append(Skip(query, f"{ticker} is already in the line.", "in_line", cik))
                return
            listed.add(cik)
            report = reports.get(cik)
            if report is not None:
                why = wording.LINE_HAS_REPORT.format(ticker=ticker, day=_day(report))
                skipped.append(Skip(query, why, "has_report", cik))
                return
            entries.append(Entry(ticker, found.name, cik, slot_open(conn, cik, now)))

        for raw in queries:
            query = raw.strip()
            if query:
                for piece in self._pieces(query, tickers, holdings, aliases):
                    look_up(piece)
        return entries, skipped

    @staticmethod
    def _pieces(
        query: str, tickers: dict[str, int], holdings: HoldingsView, aliases: dict[str, int]
    ) -> list[str]:
        """Tickers pasted with spaces between them ("AAPL MSFT NVDA") are one company each. A
        name keeps its spaces ("Bank of America"); words that are mostly tickers, with a name
        that matches nothing, are split too, so one typo doesn't lose the rest."""
        words = query.split()
        if len(words) < 2:
            return [query]
        known = sum(canonical_ticker(w) in tickers for w in words)
        if known == len(words):
            return words
        if known * 2 >= len(words):
            try:
                resolve(query, tickers, holdings, aliases=aliases)
            except NotCovered:
                return words
        return [query]

    def add(self, entries: list[Entry], *, now: datetime | None = None) -> None:
        """Add the entries at the end, noting when (`now`): an update's refresh is confirmed
        when it is added."""
        if self.idle():
            self.finished = []  # a new line: the last one's Done list is put away
        if now is not None:
            for entry in entries:
                entry.added_at = now.isoformat()
        self.waiting.extend(entries)

    def take_next(self) -> Entry | None:
        if not self.waiting:
            return None
        entry = self.waiting.pop(0)
        self.together.append(entry)
        return entry

    def leave(self, entry: Entry) -> None:
        """The entry is no longer being written (by identity: two entries may look alike)."""
        self.together = [e for e in self.together if e is not entry]

    def end(self, entry: Entry, how: dict[str, Any], *, now: datetime | None = None) -> None:
        """A report in the line has ended. A problem that would stop the rest pauses the line;
        a usage limit's pause ends by itself once the limit resets (given `now`)."""
        entry.outcome = how.get("how", "failed")
        entry.report_id = how.get("report_id")
        entry.code = how.get("code")
        entry.message = how.get("message")
        # Said by the engine (server._job); a stopped report so far resumes, a failed one doesn't.
        entry.resumable = how.get("resumable", entry.outcome == "stopped")
        self.leave(entry)
        self.finished.append(entry)
        if entry.outcome == "failed" and how.get("connection"):
            entry.code = OFFLINE
            self.offline_in_a_row += 1
            if self.offline_in_a_row >= OFFLINE_AFTER and self.paused is None and now is not None:
                self.paused = Pause(
                    OFFLINE,
                    f"{self.offline_in_a_row} reports in a row couldn’t reach SEC or Massive. "
                    "Check your internet connection. The line tries them again in 15 minutes.",
                    wait_until=(now + OFFLINE_WAIT).astimezone(UTC).isoformat(),
                )
            return
        self.offline_in_a_row = 0
        if entry.outcome in ("stopped", "failed") and entry.code in PAUSE_CODES:
            entry.held = True
            wait = None
            if entry.code == "USAGE_LIMIT" and now is not None:
                wait = _wait_until(how.get("reset_at"), now)
            if self.paused is not None and self.paused.code == entry.code:
                # A report beside the one that paused the line met the same problem: the pause
                # stands, until the later of their resets.
                if wait is not None and (self.paused.wait_until or "") < wait:
                    # A new Pause, so the server's wait for the old time ends.
                    reset = how.get("reset_at") or self.paused.reset_at
                    self.paused = replace(self.paused, wait_until=wait, reset_at=reset)
                return
            self.paused = Pause(
                entry.code,
                entry.message or "The report stopped.",
                reset_at=how.get("reset_at"),
                fix_command=how.get("fix_command"),
                # Only a report Resume can carry on: one that failed is written again instead.
                run_id=entry.run_id if entry.resumable else None,
                wait_until=wait,
            )

    def check_usage(self, readings: dict[str, Reading], now: datetime) -> None:
        """Between reports, with companies still waiting: past 80% of the plan's weekly window
        the line asks Liam first (once a week); past 80% of its 5-hour window it waits for that
        window to reset, leaving Liam the rest."""
        if self.paused is not None or not self.waiting:
            return
        week = readings.get("week")
        if week and week.high() and not _gone(week.resets_at, now) and not self._week_ok(now):
            self.paused = Pause(
                USAGE_WEEK,
                f"Your plan's weekly usage is {_percent(week)}.",
                reset_at=week.resets_at,
                used=week.used,
            )
            return
        five = readings.get("5h")
        if five and five.high() and not _gone(five.resets_at, now):
            self.paused = Pause(
                USAGE_HIGH,
                f"Your plan's 5-hour usage is {_percent(five)}.",
                reset_at=five.resets_at,
                wait_until=_wait_until(five.resets_at, now),
                used=five.used,
            )

    def _week_ok(self, now: datetime) -> bool:
        until = reset_moment(self.week_ok_until, now) if self.week_ok_until else None
        return until is not None and now < until

    def resume(self, run_id: str) -> Entry | None:
        """Resume of the report that paused the line: it is written again, then the rest. A
        report cut short by quitting is back first in `waiting` with its run (loads): resumed by
        hand, it is the line's report being written, so Carry on doesn't start it again; the
        line's pause stays."""
        waiting = next((e for e in self.waiting if e.run_id == run_id), None)
        if waiting is not None:
            self.waiting = [e for e in self.waiting if e is not waiting]
            _again(waiting)
            self.together.append(waiting)
            return waiting
        if self.paused is None or self.paused.run_id != run_id:
            return None
        entry = next((e for e in reversed(self.finished) if e.run_id == run_id), None)
        if entry is None:
            return None
        self.finished = [e for e in self.finished if e is not entry]
        _again(entry)
        self.together.append(entry)
        self._put_back_held()
        self.paused = None
        return entry

    def pause(self, code: str, message: str) -> bool:
        """Pause the reports waiting, for a reason from outside the line (the safety check).
        Nothing changes when no report is waiting or a pause is already set, so a stopped
        report's Resume is never lost. Says whether the line was paused."""
        if not self.waiting or self.paused is not None:
            return False
        self.paused = Pause(code, message)
        return True

    def schedule(self, at: datetime, now: datetime) -> bool:
        """Hold the companies waiting until `at`, when the line starts by itself (wake); carry_on
        starts it sooner. Nothing changes when the time is already past, no report is waiting, or
        a pause is set, so a schedule never hides a problem. Says whether the line was held."""
        if not self.waiting or self.paused is not None or at <= now:
            return False
        self.paused = Pause(
            SCHEDULED,
            "The line starts at the time you chose.",
            wait_until=at.astimezone(UTC).isoformat(),
        )
        return True

    def carry_on(self, now: datetime | None = None) -> None:
        """Go on with the companies still waiting (after Tearsheet opened again, or past a
        stopped report without resuming it). Past the weekly 80%, the yes holds until the week
        resets."""
        pause = self.paused
        if pause is not None and pause.code == USAGE_WEEK and now is not None:
            at = reset_moment(pause.reset_at, now) if pause.reset_at else None
            self.week_ok_until = (at if at and at > now else now + WEEK).isoformat()
        if pause is not None:
            self._put_back_unstarted(pause)
        self.paused = None

    def _put_back_unstarted(self, pause: Pause) -> None:
        """The companies whose reports the pause's problem stopped go back first in the line:
        going on must write them too. One that can resume keeps its run; one that couldn't start
        (no AI tool, SEC blocked, sign-in expired), or failed part-way, starts again. The report
        the pause names is left as it ended: going on past it is how Liam skips it."""
        if pause.code == OFFLINE:
            # Every report that couldn't connect is written again, in its place in the line.
            self._put_back(*(e for e in self.finished if e.code == OFFLINE))
            self.offline_in_a_row = 0
        for e in self.finished:
            if pause.run_id is not None and e.run_id == pause.run_id:
                e.held = False
        self._put_back_held()

    def _hold_older_builds(self) -> None:
        """A line saved before entries were `held`: the one report its pause's problem stopped."""
        pause = self.paused
        if pause is None or pause.code not in PAUSE_CODES or any(e.held for e in self.finished):
            return
        stopped = next((e for e in reversed(self.finished) if e.code == pause.code), None)
        if stopped is not None:
            stopped.held = True

    def _put_back_held(self) -> None:
        self._put_back(*(e for e in self.finished if e.held))

    def _put_back(self, *entries: Entry) -> None:
        """Move finished entries to the front of the line, in their order, as if never ended."""
        gone = {id(e) for e in entries}
        self.finished = [e for e in self.finished if id(e) not in gone]
        taken = self._taken()  # one already added again (Start again, or Write a report…) stays out
        back = [e for e in entries if e.cik not in taken]
        for e in back:
            if not (e.held and e.resumable):
                e.run_id = None
            _again(e)
        self.waiting[:0] = back

    def wake(self) -> str | None:
        """A pause's wait is over. Gives the stopped report to resume, if there is one; else the
        line just goes on, with a company that never started put back first."""
        pause = self.paused
        if pause is None or pause.wait_until is None:
            return None
        if pause.run_id is not None:
            return pause.run_id
        self._put_back_unstarted(pause)
        self.paused = None
        return None

    def remove(self, ticker: str) -> bool:
        before = len(self.waiting)
        self.waiting = [e for e in self.waiting if e.ticker != ticker]
        if not self.waiting and self.paused is not None and self.paused.code == SCHEDULED:
            self.paused = None  # nothing is left to start
        return len(self.waiting) < before

    def clear(self) -> None:
        """Cancel all: nothing waiting, and the reports being written are no longer the line's."""
        self.waiting, self.together, self.finished, self.paused = [], [], [], None
        self.round += 1

    # --- for the app ------------------------------------------------------------------------

    def state(self) -> dict[str, Any]:
        return {
            "waiting": [e.item() for e in self.waiting],
            "writing": self.writing.item() if self.writing else None,
            "together": [e.item() for e in self.together],
            "finished": [e.item() for e in self.finished],
            "paused": asdict(self.paused) if self.paused else None,
        }

    # --- kept in the settings table -------------------------------------------------------------

    def dumps(self) -> str:
        return json.dumps(
            {
                "waiting": [asdict(e) for e in self.waiting],
                # `writing` as well, for a build from before reports ran side by side.
                "writing": asdict(self.writing) if self.writing else None,
                "together": [asdict(e) for e in self.together],
                "finished": [asdict(e) for e in self.finished],
                "paused": asdict(self.paused) if self.paused else None,
                "week_ok_until": self.week_ok_until,
            }
        )

    @classmethod
    def loads(cls, text: str | None, *, now: datetime | None = None) -> ReportLine:
        """The line as it was when Tearsheet closed. The reports being written then go first in
        the line, each resumed where it stopped (or started again if its run can't be resumed); a
        line with anything waiting comes back paused, and a wait for a usage limit to reset
        waits for Liam instead. A line set to start later keeps its time while that is still to
        come (`now`); one whose time passed while Tearsheet was closed waits for Liam, so reports
        meant for the night don't start in the morning by themselves."""
        try:
            data = json.loads(text) if text else {}
        except ValueError:
            data = {}
        if not isinstance(data, dict):
            data = {}
        waiting = [_entry(e) for e in data.get("waiting") or []]
        writing = data.get("together") or ([data["writing"]] if data.get("writing") else [])
        # Their run_ids are kept: an interrupted run is resumed rather than started again.
        waiting[:0] = [_entry(e) for e in writing]
        paused = data.get("paused")
        if not waiting and not paused:
            return cls(week_ok_until=data.get("week_ok_until"))
        line = cls(
            waiting=waiting,
            finished=[_entry(e) for e in data.get("finished") or []],
            week_ok_until=data.get("week_ok_until"),
        )
        if paused and waiting and paused.get("code") == SCHEDULED:
            kept = _pause(paused)
            if _gone(kept.wait_until, now or datetime.now(UTC)):
                n = _plural(len(waiting), "report was", "reports were")
                kept = Pause(REOPENED, f"{n} set to start while Tearsheet was closed.")
            line.paused = kept
        elif paused and (not writing or paused.get("code") in PAUSE_CODES):
            line.paused = _pause({**paused, "wait_until": None})
            line._hold_older_builds()
        else:
            line.paused = Pause(
                REOPENED,
                f"{_plural(len(waiting), 'report was', 'reports were')} waiting when Tearsheet closed.",
            )
        return line
