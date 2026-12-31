"""`tearsheet-engine serve`: the engine the app talks to (design item 37, Technical Plan §2).

Reads one JSON-RPC request per line from standard input, writes only protocol messages to
standard output, and sends all logging to standard error. The `hello` notification goes first.
Only one run (or resume) happens at a time; it runs in the background and reports through
`progress`, `report_ready` and `run_failed` notifications. Grading (`grade_due`) is a job like a
run: it is answered off the request loop, so look-ups and settings answer while it fetches
prices, and no run, resume, safety check or history download starts until it is done
(GRADING_IN_PROGRESS). A company's full price history (`fetch_history`) is a job too: answered
off the loop, shared by every ask for that company, and no run or resume starts while one goes
(HISTORY_DOWNLOADING). Key checks are answered off the loop as well, since a Massive check waits
its turn at the plan's pace. Several reports are written one after another through the line
(batch.py, `line_changed`): it starts each one as `run_report` would, once nothing else is
running. Only the engine writes to the database.
"""

from __future__ import annotations

import asyncio
import gc
import json
import logging
import re
import sqlite3
import sys
import threading
import uuid
from collections import Counter
from collections.abc import Callable, Iterable
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple

from pydantic import BaseModel, ValidationError

from tearsheet import ENGINE_VERSION, METHOD_CODE_VERSION, config
from tearsheet.data.analyst_sources import analyst_source, chosen
from tearsheet.db import open_database
from tearsheet.protocol import (
    ENGINE_ERROR_CODE,
    INVALID_PARAMS,
    INVALID_REQUEST,
    METHOD_NOT_FOUND,
    METHODS,
    PARSE_ERROR,
    AskAnswer,
    AskCleared,
    AskDone,
    AskLineNote,
    AskStep,
    AskStruck,
    Hello,
    Progress,
    ReportReady,
    RunFailedNote,
    RunTally,
    SafetyDone,
    SafetyProgress,
    TakeDone,
    TakeProgress,
    Tally,
)
from tearsheet.rawstore import RawStore
from tearsheet.wording import ANALYSTS_UNTESTED

if TYPE_CHECKING:
    from tearsheet.batch import Entry, Skip
    from tearsheet.pipeline import Run
    from tearsheet.section_refresh import Status, UpdatePlan

log = logging.getLogger(__name__)

# What leaves the Mac, for Settings → What leaves your Mac and the README (design §12;
# docs/launch/launch-readiness.md §3). Tearsheet itself sends nothing to its author.
SERVICES = [
    {
        "name": "SEC EDGAR",
        "key": "None. Each request carries your contact email, which goes only to SEC",
        "cost": "Free",
        "sent": "Requests for the company's and its peers' filings",
    },
    {
        "name": "Massive",
        "key": "Your free key",
        "cost": "Free plan",
        "sent": "The tickers researched and their peers, and whole-market daily prices",
    },
    {
        "name": "FRED",
        "key": "Your free key",
        "cost": "Free",
        "sent": "Requests for five economic series",
    },
    {
        "name": "Claude Code (Anthropic) or Codex (OpenAI)",
        "key": "Your own sign-in",
        "cost": "Your existing plan",
        "sent": "The text of filings and press releases, the numbers sent with that text, draft "
        "sections, a web search for recent news about the company, when you ask for a Dig "
        "deeper take, that page's numbers, news and analysts' ratings, and, when you ask a "
        "question in Ask, the question, the last few in that chat with their answers, and the "
        "parts of your reports, filings, prices and watchlist that answer it. Your plan's own "
        "privacy terms apply. Codex also loads your own ~/.codex/AGENTS.md and sends it to OpenAI with "
        "each call (Codex has no setting to stop it)",
    },
    {
        "name": "News sites",
        "key": "None",
        "cost": "Free",
        "sent": "Nothing unless you open a link. Tearsheet lists their articles as links and "
        "doesn't download them",
    },
    {
        "name": "GitHub (Tearsheet's off switch)",
        "key": "None",
        "cost": "Free",
        "sent": "One plain request at each launch, with no personal data",
    },
    {
        "name": "GitHub (update check)",
        "key": "None",
        "cost": "Free",
        "sent": "At most once a day, asks GitHub for the newest version number. A copy that "
        "installs its own updates also downloads the new version from GitHub and sends a random "
        "ID that it made and keeps on this Mac. Nothing about you or your reports is sent. Turn "
        "it off with Check for updates in Settings, About and help",
    },
    {
        "name": "claude.ai and chatgpt.com install scripts",
        "key": "None",
        "cost": "Free",
        "sent": "A download of Claude Code's or Codex's install script, only when you press "
        "Install",
    },
]
# The news row when the `news_articles` setting is on.
NEWS_READ = {
    "name": "News sites on the allowlist",
    "key": "None",
    "cost": "Free",
    "sent": "A request for each article page, which your AI tool then reads",
}


# The analyst helper's row, listed only while it is the chosen source.
HELPER = {
    "name": "A helper program on this Mac",
    "key": "None",
    "cost": "Free",
    "sent": "Requests for analyst ratings on the companies you research go to 127.0.0.1:8765 on "
    "this Mac. They do not leave it",
}


# Massive's row while its analyst add-on is the chosen source.
MASSIVE_ANALYSTS = {
    "cost": "Free plan. The analyst add-on is paid",
    "sent": "With Massive's analyst add-on chosen: also requests for analyst ratings on a company "
    f"when you open its Analyst ratings view. {ANALYSTS_UNTESTED.removesuffix('.')}",
}


def services(settings: config.Settings) -> list[dict[str, str]]:
    rows = list(SERVICES)
    if settings.get("news_articles") == "on":
        rows = [NEWS_READ if s["name"] == "News sites" else s for s in rows]
    source = analyst_source(settings)
    if source == "helper":
        rows.append(HELPER)
    elif source == "massive":
        rows = [
            {**s, **MASSIVE_ANALYSTS, "sent": f"{s['sent']}. {MASSIVE_ANALYSTS['sent']}"}
            if s["name"] == "Massive"
            else s
            for s in rows
        ]
    return rows


ICLOUD_FOLDERS = ("Documents", "Desktop", "Library/Mobile Documents")
# Requests answered off the request loop, because they can take minutes: grading and the full
# price history fetch at Massive's calls-per-minute pace, and a Massive key check waits its turn
# in the same queue.
# get_analysts may wait up to its source's time limit (45 seconds for Massive's,
# data/analyst_massive.py), so it never holds up the requests behind it. plan_line and add_to_line
# may ask SEC for the filing list of every company with a report (an update's plan check), at SEC's
# pace: about a minute for 500.
OFF_LOOP = frozenset(
    {
        "grade_due",
        "fetch_history",
        "check_key",
        "get_analysts",
        "export_all",
        "get_log_totals",
        "refresh_dig_deeper",
        "plan_line",
        "add_to_line",
    }
)
# Off-loop requests started at once (an eager task): a plan with nothing to ask SEC (full
# reports, or no company with a report) answers before the next request is read, in the order
# asked, as it did on the loop. One that asks SEC, or waits for another plan, goes on beside it.
# A key check takes its turn at once, so a Cancel sent right behind it can't overtake it.
STARTED_AT_ONCE = frozenset({"check_key", "plan_line", "add_to_line"})
# How often an update's plan check says how far it has got (a plan_progress note).
PLAN_PROGRESS_EVERY = 10
# What the out_of_date group sorts a section with no date by (one no version wrote): first.
_EARLIEST = datetime.min.replace(tzinfo=UTC)
# A plan's SEC check stops once this many companies in a row got no filing list because SEC
# itself is in trouble (a 5xx or 429 after the retries, sec_not_answering): each would wait out
# its retries (14 s, and up to 3 minutes with Retry-After), holding every other plan up.
SEC_DOWN_AFTER = 3
# How often the price backfill looks again while a report, grading, a history download or the
# safety check is under way (it never makes them wait).
BACKFILL_POLL_S = 2.0
# How often the line looks again while something else runs (a single report, grading, a history
# download or the safety check): its next report starts once they are done.
LINE_POLL_S = 1.0
# How the latest reports ended, kept until the line has taken them in.
ENDS_KEPT = 50
# The longest a wait for a usage limit sleeps before it looks at the clock again.
LINE_SLEEP_S = 60.0
# When the plan's usage resets, as the AI tool last said (ISO): an internal settings value, so
# "when usage resets" is still known after Tearsheet opens again.
USAGE_RESET = "usage_resets_at"
# How often the open app checks for a newly closed session to add to the stored prices.
KEEP_CURRENT_EVERY_S = 1800.0
# How long after the engine starts it counts the stored files, and the setting that keeps the count.
COUNT_RAW_AFTER_S = 5.0
RAW_BYTES_COUNTED = "raw_bytes_counted"
# A test copy (config.test_mode(), first-run design §6): its canned safety check takes a step
# every fifth of a second, and its reports end before any data or AI call.
CANNED_CHECK_STEP_S = 0.2
TEST_COPY = "TEST_COPY"
TEST_COPY_MESSAGE = "Reports are off in a test copy."


class EngineError(Exception):
    def __init__(self, code: str, message: str, **data: Any):
        super().__init__(message)
        self.code = code
        self.data = data


def error_code(exc: BaseException) -> tuple[str, dict[str, Any]]:
    """The protocol's code for an exception, with its extra fields."""
    from tearsheet.ai.client import (
        AIAuthError,
        AIBudgetExhausted,
        AILockdownFailed,
        AIUnavailable,
        AIUsageLimit,
    )
    from tearsheet.http import SECBlocked
    from tearsheet.resolve import NotCovered

    if isinstance(exc, EngineError):
        return exc.code, exc.data
    if isinstance(exc, NotCovered):
        return "NOT_COVERED", {"candidates": exc.candidates}
    if isinstance(exc, AIUsageLimit):
        return "USAGE_LIMIT", {"reset_at": exc.reset_at}
    if isinstance(exc, AIAuthError):
        return "AUTH_EXPIRED", {"fix_command": exc.fix}
    if isinstance(exc, AILockdownFailed):
        return "LOCKDOWN_FAILED", {}
    if isinstance(exc, AIBudgetExhausted):
        return "BUDGET_EXHAUSTED", {}
    if isinstance(exc, AIUnavailable):
        return "AI_UNAVAILABLE", {}
    if isinstance(exc, SECBlocked):
        return "SEC_BLOCKED", {}
    if isinstance(exc, config.SettingMissing):
        return "ENGINE_ERROR", {}
    if isinstance(exc, config.KeyNotSaved):
        return ("KEY_LOST" if exc.old_lost else "KEY_NOT_SAVED"), {}
    return "ENGINE_ERROR", {}


def no_connection(exc: BaseException) -> bool:
    """Whether a run failed for want of a connection: a data service gave no answer at all
    (no internet), rather than turning the request down."""
    from tearsheet.http import HTTPFailure

    return isinstance(exc, HTTPFailure) and exc.status is None


def one_company_unchecked(exc: BaseException) -> bool:
    """Whether a plan check's failure is that one company's (server._check_updates): SEC
    answered its filing list (or a predecessor's or trend peer's) with an error, an HTTP 404 or
    a 5xx after the retries, say, or with a body that isn't a filing list. That company is left
    out unchecked and the plan checks the rest. SEC blocking Tearsheet (HTTP 403) and no answer
    at all (no internet) would fail every company after it, so they fail the whole plan, as
    does anything else: a cancel, or an engine error."""
    from tearsheet.http import HTTPFailure, SECBlocked

    return (
        isinstance(exc, HTTPFailure) and not isinstance(exc, SECBlocked) and not no_connection(exc)
    )


def sec_not_answering(exc: BaseException) -> bool:
    """Whether a filing list failed because SEC itself is in trouble rather than over that one
    company: a server error (5xx) or "too many requests" (429), after the client's retries. A
    404, an unreadable body (InvalidResponse) or a request that failed before any answer
    (status 0) is the company's own; no answer at all fails the plan (one_company_unchecked)."""
    from tearsheet.http import HTTPFailure, InvalidResponse

    status = exc.status if isinstance(exc, HTTPFailure) else None
    return (
        not isinstance(exc, InvalidResponse)
        and status is not None
        and (status == 429 or status >= 500)
    )


def history_failure_line(exc: BaseException) -> str:
    """What the chart says when the full price history fails to download: why, in plain words,
    and what to do. The failure's own text, with its address, goes to the engine's log."""
    from tearsheet.http import DailyLimitReached, HTTPFailure

    if isinstance(exc, DailyLimitReached):
        return "The daily Massive allowance is used up. It resets at midnight US Eastern time."
    status = exc.status if isinstance(exc, HTTPFailure) else None
    if status is None:
        return "No answer came from Massive. Check your internet connection, then try again."
    if status == 401:
        return "Massive turned down your key. Check it in Settings, then try again."
    if status == 403:
        return "This much history is beyond your Massive plan."
    if status == 429:
        return "Massive is limiting how often Tearsheet can ask. Try again in a minute."
    if status >= 500:
        return "Massive is having trouble right now. Try again later."
    return "Massive sent an unreadable answer. Try again later."


def backfill_stop_reason(exc: BaseException) -> str:
    """Why the background price download stopped, in plain words, for Settings and `prices
    status`. It starts again the next time the app opens; the failure's own text goes to the
    engine's log."""
    from tearsheet.http import DailyLimitReached, HTTPFailure

    if isinstance(exc, DailyLimitReached):
        return "the day’s Massive allowance ran out"
    if not isinstance(exc, HTTPFailure):
        return "something went wrong (the engine’s log has the details)"
    status = exc.status
    if status is None:
        return "no answer came from Massive"
    if status == 401:
        return "Massive turned down the key"
    if status == 403:
        return "the Massive plan doesn’t include these prices"
    if status == 429:
        return "Massive was limiting how often Tearsheet could ask"
    if status >= 500:
        return "Massive was having trouble"
    return "Massive sent an unreadable answer"


# A key macOS wouldn't hand over (config.key_locked), and what to do about it.
KEY_LOCKED_FIX = "Quit Tearsheet, open it again, and click Always Allow when macOS asks."


def _key_state(service: str) -> str:
    """Settings' word for one data key: set, missing, or locked (in the Keychain this session)."""
    if config.get_key(service):
        return "set"
    return "locked" if config.key_locked(service) else "missing"


# The background price job's progress line, as _backfill writes it.
_BACKFILL_PROGRESS = re.compile(r"^(\d+) of (\d+) sessions")


class _CheckEnd(NamedTuple):
    """How a safety check ended: its verdict, whether it gave one, and the code a pause of the
    reports waiting uses (none for a pass or a recorded failure)."""

    passed: bool
    finished: bool
    reason: str | None = None
    pause_code: str | None = None


class Server:
    def __init__(
        self,
        paths: config.Paths,
        *,
        write: Callable[[dict[str, Any]], None],
        data_factory=None,
        ai_factory=None,
        checker_factory=None,
        http_factory=None,
        safety_connector_factory=None,
        log_predictions: bool | None = None,
        now: Callable[[], datetime] | None = None,
        backfill: bool | None = None,
    ):
        from tearsheet.methodology import load
        from tearsheet.pipeline import mark_interrupted

        self.paths = paths.ensure()
        self.write = write
        self.db = open_database(paths.db)
        self.db.require_writable("serve")
        self.rawstore = RawStore(paths.raw, self.db.conn)
        self.method = load(local_allowlist=paths.data_dir / "allowlist.local.yaml")
        # Goes up when a key is pasted or its check cancelled (m_check_key).
        self._key_turn: Counter[str] = Counter()
        self.data_factory = data_factory or self._live_data
        self.ai_factory = ai_factory or self._live_ai
        self.checker_factory = checker_factory or self._live_checker
        self.http_factory = http_factory or self._live_http
        # Where a Dig deeper refresh fetches through (tests swap it).
        self.dig_factory = self._dig_live
        # Dig deeper's AI take (dig/take.py): one at a time, in its own job slot, never beside a
        # report or the safety check. Its client has the take's own call budget.
        self.take_ai_factory = self._live_take_ai
        self.take_job: asyncio.Task | None = None
        # The take under way: its id, company, ticker and step, for list_takes.
        self.take_running: dict[str, Any] | None = None
        # Ask (chat/): one question at a time, in its own job slot. It may run beside a report,
        # which never waits for it, but not beside the safety check.
        self.ask_ai_factory = self._live_ask_ai
        self.ask_data_factory = self._dig_live
        self.ask_job: asyncio.Task | None = None
        # The question being answered: its chat and message, for a reloaded window.
        self.ask_running: dict[str, str] | None = None
        self.last_ask_usage: dict[str, Any] = {}
        # Links stored filings to their companies and fills the search index, on a thread of its
        # own with its own connections; on for the live engine, as the price job is.
        self.ask_index_enabled = data_factory is None
        self.ask_index_stop = threading.Event()
        self.ask_index_thread: threading.Thread | None = None
        self.ask_figures_thread: threading.Thread | None = None
        self.safety_connector_factory = safety_connector_factory or self._live_connector
        self.safety_job: asyncio.Task | None = None
        # The check under way: the stop cancel_safety_check sets (read before each probe), and
        # its progress, which get_settings sends so a reloaded window shows the real count.
        self.safety_stop = False
        self.safety_state: dict[str, Any] | None = None
        self.canned_check_step_s = CANNED_CHECK_STEP_S
        # Live runs from the app log official predictions (item 35). With injected (test) data
        # nothing is logged unless a test asks for it.
        self.log_predictions = data_factory is None if log_predictions is None else log_predictions
        self.now = now or (lambda: datetime.now(UTC))
        # Every report being written, by run id: its job, and its Run once its data is open. Only
        # the line (batch.py) writes several at once.
        self.runs: dict[str, asyncio.Task] = {}
        self.actives: dict[str, Run] = {}
        self.job: asyncio.Task | None = None  # the report started last
        self.grading_job: asyncio.Task | None = None
        # Full price-history downloads under way, by company.
        self.history_jobs: dict[int, asyncio.Task] = {}
        # Downloads for different companies go one at a time (they share SPY's history).
        self.history_lock = asyncio.Lock()
        # Dig deeper refreshes, one job per company (a second ask joins it).
        self.dig_jobs: dict[int, asyncio.Task] = {}
        # Requests answered off the loop (OFF_LOOP), until their reply is written.
        self.background: set[asyncio.Task] = set()
        # plan_line and add_to_line, one at a time: off the loop, two adds could otherwise both
        # plan a company before either adds it.
        self._plan_lock = asyncio.Lock()
        # While an add_to_line waits for its SEC check: the tickers taken out of the line
        # meanwhile, which it then leaves out. None when no add is waiting.
        self._removed_while_adding: set[str] | None = None
        self._massive_limiter = None
        self._sec_limiter = None
        # Reads filings in helper processes (text/readers.py), set by `serve`.
        self.readers = None
        # Shared by every report's AI clients: the calls under way in all of them together, and
        # one lock-down check at a time for each tool, whose pass the others then use.
        self._ai_slots = asyncio.Semaphore(config.AI_CALLS_IN_PARALLEL_ALL)
        self._gate_locks: dict[str, asyncio.Lock] = {}
        # The one-time price backfill (Technical Plan §5): on for the live engine; tests with
        # injected data ask for it. Never in a test copy, so it doesn't share the free Massive
        # key's calls a minute with the real app.
        self.backfill_enabled = (
            data_factory is None if backfill is None else backfill
        ) and not config.test_mode()
        self.backfill_job: asyncio.Task | None = None
        # None makes the price job one pass (tests); the app checks every half hour.
        self.keep_current_every_s: float | None = KEEP_CURRENT_EVERY_S
        # The watchlist's alert check on the clock (watchlist.py): the 30-day window, and a Mac
        # that slept. It runs with or without a Massive key; None makes it one pass (tests).
        self.watch_job: asyncio.Task | None = None
        # The first count of the stored files, once the app has opened (_count_raw).
        self.size_job: asyncio.Task | None = None
        self.count_raw_after_s = COUNT_RAW_AFTER_S
        self.watch_every_s: float | None = KEEP_CURRENT_EVERY_S
        # The watchlist's counts as last sent or read, so a check that changes them says so.
        self._watch_counts: dict[str, int] | None = None
        # How the latest runs ended and the plan's usage then, by run id, for the line (batch.py).
        self.ends: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}
        from tearsheet.batch import SETTING, ReportLine

        # The line as Tearsheet left it: paused, if anything was waiting.
        self.line = ReportLine.loads(config.Settings(self.db.conn).get(SETTING), now=self.now())
        from tearsheet.dig.take_line import SETTING as TAKE_LINE_SETTING
        from tearsheet.dig.take_line import TakeLine

        # The Watchlist's Write takes (dig/take_line.py): as the line, a take at a time.
        self.take_line = TakeLine.loads(config.Settings(self.db.conn).get(TAKE_LINE_SETTING))
        self.take_line_job: asyncio.Task | None = None
        self.take_line_wake: asyncio.Task | None = None
        self.take_line_wake_for = None
        # How the last take ended (take id, its take_done fields) and the plan's usage then.
        self.last_take_end: tuple[str, dict[str, Any]] | None = None
        self.last_take_usage: tuple[str, dict[str, Any]] | None = None
        self.line_job: asyncio.Task | None = None
        self.line_poll_s = LINE_POLL_S
        # The wait for a usage limit (or the plan's 5-hour window) to reset, or for the time
        # Liam chose, and the pause it waits out; it sleeps in steps of `line_sleep_s` and goes by the clock (self.now), so a
        # Mac that slept a while still wakes it on time.
        self.line_wake: asyncio.Task | None = None
        self.line_wake_for = None
        self.line_sleep = asyncio.sleep
        self.line_sleep_s = LINE_SLEEP_S
        # The plan's usage as the last run's AI calls said, by run id (batch.py's Reading).
        self.last_usage: tuple[str, dict[str, Any]] | None = None
        # The reports whose usage Liam has already carried the line on past.
        self._usage_ok: set[str] = set()
        # The line's report still finding its company (step 1), before its entry has a run id.
        self._line_starting: str | None = None
        # The client for the analyst helper on this Mac, with its answers kept in memory. It is
        # asked only while it is the chosen source (data/analyst_sources.py). Tests put a
        # stand-in here; the tests' offline guard keeps the real one from reaching it.
        from tearsheet.data.analyst_massive import MassiveAnalysts
        from tearsheet.data.analystdb import AnalystDB

        self.analystdb = AnalystDB()
        # Massive's analyst add-on, asked only for the side view and only while it is chosen.
        self.massive_analysts = MassiveAnalysts(
            lambda: self.http_factory(
                f"analysts-{uuid.uuid4().hex[:8]}", self.db.conn, self.rawstore
            ),
            config.Settings(self.db.conn),
            lambda: bool(config.get_key("massive")),
        )
        mark_interrupted(self.db.conn)
        from tearsheet.chat import store as chats

        chats.sweep(self.db.conn)

    # --- the defaults: live data and the user's AI tool -----------------------------------------

    def massive_limiter(self, conn):
        """One Massive limiter for every client this server builds, so runs and the history
        download share the plan's calls-per-minute budget."""
        from tearsheet.http import RateLimiter

        if self._massive_limiter is None:
            per_minute = config.Settings(conn).number(
                "massive_calls_per_minute", config.MASSIVE_CALLS_PER_MINUTE
            )
            self._massive_limiter = RateLimiter.per_minute(per_minute)
        return self._massive_limiter

    def sec_limiter(self):
        """One SEC limiter for every client this server builds, so a Dig deeper refresh beside a
        running report keeps the engine as a whole under SEC's limit."""
        from tearsheet.http import RateLimiter

        if self._sec_limiter is None:
            self._sec_limiter = RateLimiter.per_second(config.SEC_REQUESTS_PER_SECOND)
        return self._sec_limiter

    @asynccontextmanager
    async def _live_data(self, run_id: str, conn, rawstore):
        from tearsheet.http import HttpClient
        from tearsheet.sources import LiveData

        settings = config.Settings(conn)
        async with HttpClient(
            rawstore,
            run_id,
            settings=settings,
            sec_user_agent=config.sec_user_agent(settings),
            massive_key=config.get_key("massive"),
            massive_limiter=self.massive_limiter(conn),
            sec_limiter=self.sec_limiter(),
        ) as http:
            try:
                yield LiveData(http, rawstore, conn, fred_key=config.get_key("fred"))
            finally:
                config.note_key_answers(
                    settings, refused=http.keys_refused, worked=http.keys_worked
                )

    @asynccontextmanager
    async def _dig_live(self, snapshot_id: str, conn, rawstore):
        """A Dig deeper refresh's sources. Its fetches are logged under the snapshot's id and
        go through the shared SEC and Massive limiters, so a refresh beside a running report
        keeps both under their limits. Without the SEC contact email only the insiders part
        is missing."""
        from tearsheet.dig.snapshot import Sources
        from tearsheet.http import HttpClient
        from tearsheet.sources import LiveData

        settings = config.Settings(conn)
        try:
            agent = config.sec_user_agent(settings)
        except config.SettingMissing:
            agent = None
        massive, fred = config.get_key("massive"), config.get_key("fred")
        async with HttpClient(
            rawstore,
            snapshot_id,
            settings=settings,
            sec_user_agent=agent,
            massive_key=massive,
            massive_limiter=self.massive_limiter(conn),
            sec_limiter=self.sec_limiter(),
        ) as http:
            try:
                yield Sources(
                    http=http,
                    live=LiveData(http, rawstore, conn, fred_key=fred),
                    settings=settings,
                    rawstore=rawstore,
                    analystdb=chosen(settings, self.analystdb, self.massive_analysts),
                    fred_key=bool(fred),
                    massive_key=bool(massive),
                )
            finally:
                config.note_key_answers(
                    settings, refused=http.keys_refused, worked=http.keys_worked
                )

    @asynccontextmanager
    async def _live_http(self, run_id: str, conn, rawstore):
        from tearsheet.http import HttpClient

        settings = config.Settings(conn)
        async with HttpClient(
            rawstore,
            run_id,
            settings=settings,
            massive_key=config.get_key("massive"),
            massive_limiter=self.massive_limiter(conn),
            sec_limiter=self.sec_limiter(),
        ) as http:
            try:
                yield http
            finally:
                config.note_key_answers(
                    settings, refused=http.keys_refused, worked=http.keys_worked
                )

    def _live_ai(self, conn, tool: str | None):
        from tearsheet.ai import client_for
        from tearsheet.ai.client import AIUnavailable

        try:
            return client_for(
                conn, config.Settings(conn), tool=tool, signal_dir=self.paths.logs / "ai-signals"
            )
        except AIUnavailable as exc:
            raise EngineError("NO_TOOL", str(exc)) from exc

    def _live_take_ai(self, conn, tool: str | None):
        from tearsheet.ai import client_for
        from tearsheet.ai.client import AIUnavailable

        try:
            return client_for(
                conn,
                config.Settings(conn),
                tool=tool,
                signal_dir=self.paths.logs / "ai-signals",
                budget=config.TAKE_CALL_BUDGET,
            )
        except AIUnavailable as exc:
            raise EngineError("NO_TOOL", str(exc)) from exc

    def _live_ask_ai(self, conn, tool: str | None, mode: str):
        from tearsheet.ai import client_for
        from tearsheet.ai.client import AIUnavailable

        try:
            client = client_for(
                conn,
                config.Settings(conn),
                tool=tool,
                signal_dir=self.paths.logs / "ai-signals",
                budget=config.ASK_CALL_BUDGET[mode],
            )
        except AIUnavailable as exc:
            raise EngineError("NO_TOOL", str(exc)) from exc
        client.retry_wait_s = config.ASK_RETRY_WAIT_S
        return client

    def _live_connector(self, conn, tool: str):
        from tearsheet.ai import connector_for
        from tearsheet.ai.client import AIUnavailable

        try:
            return connector_for(tool, config.Settings(conn))
        except AIUnavailable as exc:
            raise EngineError("NO_TOOL", str(exc)) from exc

    def _backup_dir(self) -> Path:
        settings = config.Settings(self.db.conn)
        return config.backup_folder(settings)

    def _live_checker(self, conn, ai):
        from tearsheet.ai import checker_for

        return checker_for(
            conn, config.Settings(conn), ai, signal_dir=self.paths.logs / "ai-signals"
        )

    # --- messages --------------------------------------------------------------------------

    def notify(self, method: str, params: BaseModel) -> None:
        self.write({"jsonrpc": "2.0", "method": method, "params": params.model_dump(mode="json")})

    def _reply(self, id_: Any, result: Any) -> None:
        if isinstance(result, BaseModel):
            result = result.model_dump(mode="json")
        self.write({"jsonrpc": "2.0", "id": id_, "result": result})

    def _error(self, id_: Any, code: int, message: str, data: dict[str, Any] | None = None) -> None:
        error: dict[str, Any] = {"code": code, "message": message}
        if data is not None:
            error["data"] = data
        self.write({"jsonrpc": "2.0", "id": id_, "error": error})

    async def start(self) -> None:
        self.notify(
            "hello",
            Hello(
                engine_version=ENGINE_VERSION,
                methodology_hash=self.method.methodology_hash,
                method_code_version=METHOD_CODE_VERSION,
            ),
        )
        self._watch_start()
        self._start_backfill()
        self._start_ask_index()
        self.size_job = asyncio.create_task(self._count_raw())
        # A line set to start later before Tearsheet closed still starts by itself.
        self._watch_line_pause()

    # --- the stored files' size -----------------------------------------------------------------

    async def _count_raw(self) -> None:
        """The first count of the stored files reads every one of them, and the app waits for its
        settings as it opens: so it is made a little later, off the loop, and kept for the next
        start. After it, each count reads only the folders that changed (RawStore.folder_size)."""
        await asyncio.sleep(self.count_raw_after_s)
        try:
            size = await asyncio.to_thread(self.rawstore.folder_size)
            settings = config.Settings(self.db.conn)
            if settings.get(RAW_BYTES_COUNTED) != str(size):
                settings.set_internal(RAW_BYTES_COUNTED, str(size))
        except Exception:  # noqa: BLE001 - logged; the settings count it themselves
            log.exception("counting the stored files")

    def _raw_bytes(self) -> int:
        """The stored files' size: as last counted, until this start's first count is in."""
        if self.size_job is not None and not self.size_job.done():
            last = config.Settings(self.db.conn).get(RAW_BYTES_COUNTED)
            if last is not None:
                return int(last)
        return self.rawstore.folder_size()

    # --- the background price job ---------------------------------------------------------------

    def _start_backfill(self) -> None:
        """Start the background price job once a Massive key is saved (when the app opens, or
        the moment setup saves the key): the one-time backfill while the index has a company it
        hasn't covered, then, while the app stays open, each newly closed session for every
        stored company. `prices_backfill off` stops both."""
        from tearsheet.data import market

        if not self.backfill_enabled:
            return
        if self.backfill_job is not None and not self.backfill_job.done():
            return
        if not config.get_key("massive"):
            return
        if market.switched_off(config.Settings(self.db.conn)):
            return
        self.backfill_job = asyncio.create_task(self._prices_job())

    async def _prices_job(self) -> dict[str, Any] | None:
        from tearsheet.data import market
        from tearsheet.data.membership import stored_or_bundled

        result = None
        while True:
            settings = config.Settings(self.db.conn)
            if market.switched_off(settings):
                return result
            wanted = market.wanted_members(stored_or_bundled(self.db.conn))
            if market.backfill_needed(settings, wanted):
                result = await self._backfill(wanted)
                if result is None:
                    return None  # it stopped; it tries again next time the app opens
            await self._keep_current(wanted)
            await self._fill_one_by_one(wanted)
            if self.keep_current_every_s is None:
                return result
            await asyncio.sleep(self.keep_current_every_s)

    async def _keep_current(self, wanted: dict[str, tuple[int, str]]) -> None:
        """Add the sessions closed since the stored prices end, for every stored company, from
        the all-stocks summary (about 3 calls a session). A check that finds nothing new makes
        no call."""
        from tearsheet.data import market
        from tearsheet.data.prices import PriceStore, last_completed_session
        from tearsheet.watchlist import extra_price_tickers

        store = PriceStore(self.db.conn)
        # Watched companies that left the index come in the same summaries, at no extra call.
        wanted = {**extra_price_tickers(self.db.conn, wanted), **wanted}
        have, days = market.catch_up(store, wanted, end=last_completed_session(self.now()))
        if not days:
            return
        try:
            await self._backfill_gate()
            async with self.http_factory(
                f"prices-{self.now():%Y%m%dT%H%M%SZ}", self.db.conn, self.rawstore
            ) as http:
                await market.top_up(
                    http, self.rawstore, store, have, days, tally=market.Tally(self._backfill_gate)
                )
            self._watch_check()
        except asyncio.CancelledError:
            raise
        except market.SwitchedOff:
            return
        except Exception as exc:  # noqa: BLE001 - the next check, or the next report, tries again
            log.warning("price top-up stopped: %s", exc)

    async def _fill_one_by_one(self, wanted: dict[str, tuple[int, str]]) -> None:
        """After the backfill, the index's companies it couldn't start (their ticker began
        trading inside the window) get their own first fill, as a report would give them, so
        no report waits for it. Each is tried once a session; it waits while a report runs."""
        from tearsheet.data import market
        from tearsheet.data.membership import stored_or_bundled
        from tearsheet.data.prices import PriceStore, last_completed_session

        settings = config.Settings(self.db.conn)
        if not market.backfill_done(settings, wanted):
            return
        store = PriceStore(self.db.conn)
        end = last_completed_session(self.now())
        members = market.to_fill_one_by_one(
            settings, store, stored_or_bundled(self.db.conn), end=end
        )
        if not members:
            return
        try:
            await self._backfill_gate()
            market.record_one_by_one(settings, members, end=end)
            async with self.http_factory(
                f"prices-{self.now():%Y%m%dT%H%M%SZ}", self.db.conn, self.rawstore
            ) as http:
                await market.fill_one_by_one(
                    http,
                    self.rawstore,
                    self.db.conn,
                    store,
                    members,
                    end=end,
                    gate=self._backfill_gate,
                )
            log.info("filled %d companies' prices one by one", len(members))
        except asyncio.CancelledError:
            raise
        except market.SwitchedOff:
            return
        except Exception as exc:  # noqa: BLE001 - a report fills them itself if it needs them
            log.warning("one-by-one price fill stopped: %s", exc)

    def _others_running(self) -> bool:
        return self._busy() or self._grading() or self._downloading() or self._safety_running()

    async def _backfill_gate(self) -> bool:
        """Wait while anything else is under way; True when it had to wait. Raises
        market.SwitchedOff when `prices_backfill` was set to off meanwhile (even from the
        terminal, which writes the same settings table)."""
        from tearsheet.data import market

        waited = False
        while self._others_running():
            waited = True
            await asyncio.sleep(BACKFILL_POLL_S)
        if market.switched_off(config.Settings(self.db.conn)):
            raise market.SwitchedOff()
        return waited

    async def _backfill(self, wanted: dict[str, tuple[int, str]]) -> dict[str, Any] | None:
        from tearsheet.data import market
        from tearsheet.data.prices import PriceStore, last_completed_session

        settings = config.Settings(self.db.conn)
        # A new pass counts from its first session; an earlier pass's count or stop is gone.
        settings.set_internal(market.STATUS_SETTING, "")
        try:
            await self._backfill_gate()  # grading usually runs first when the app opens
            end = last_completed_session(self.now())

            def progress(done: int, total: int, tally: market.Tally) -> None:
                # Every session, so Settings' count moves (a session is a call, 12 s apart).
                settings.set_internal(
                    market.STATUS_SETTING, f"{done} of {total} sessions, {tally.made} calls"
                )

            async with self.http_factory(
                f"backfill-{self.now():%Y%m%dT%H%M%SZ}", self.db.conn, self.rawstore
            ) as http:
                result = await market.backfill(
                    http,
                    self.rawstore,
                    PriceStore(self.db.conn),
                    wanted,
                    end=end,
                    gate=self._backfill_gate,
                    progress=progress,
                )
            market.record_backfill(settings, wanted, end)
            log.info(
                "price backfill done: %d of %d companies have 14 months (%d calls, %d reused)",
                result.ready,
                result.wanted,
                result.calls,
                result.reused,
            )
            return {"ready": result.ready, "wanted": result.wanted, "calls": result.calls}
        except asyncio.CancelledError:
            raise
        except market.SwitchedOff:
            settings.set_internal(market.STATUS_SETTING, "switched off")
            return None
        except Exception as exc:  # noqa: BLE001 - it tries again next time the app opens
            log.warning("price backfill stopped: %s", exc)
            settings.set_internal(market.STATUS_SETTING, f"stopped: {backfill_stop_reason(exc)}")
            return None

    def _price_download(self, settings: config.Settings, *, have_key: bool) -> dict[str, Any]:
        """How the one-time price download stands, for Settings (protocol.PriceDownload).
        Cheap enough for every get_settings: the holdings, and market.ready's one GROUP BY."""
        from tearsheet.data import market
        from tearsheet.data.membership import stored_or_bundled
        from tearsheet.data.prices import SPY_CIK, PriceStore, last_completed_session

        conn = self.db.conn
        wanted = market.wanted_members(stored_or_bundled(conn))
        companies = {t: key for t, key in wanted.items() if key[0] != SPY_CIK}
        # Counted up to the newest stored session (SPY gets every top-up), so prices a few
        # sessions behind while the app catches up don't read as missing.
        newest = conn.execute(
            "SELECT MAX(date) FROM prices_daily WHERE cik = ? AND share_class = ''", (SPY_CIK,)
        ).fetchone()[0]
        end = last_completed_session(self.now())
        if newest is not None:
            end = min(end, datetime.fromisoformat(newest).date())
        out: dict[str, Any] = {
            "companies_ready": market.ready(PriceStore(conn), companies, end=end),
            "companies": len(companies),
        }
        status = settings.get(market.STATUS_SETTING) or ""
        running = self.backfill_job is not None and not self.backfill_job.done()
        if market.backfill_done(settings, wanted):
            return {**out, "state": "done"}
        if market.switched_off(settings):
            return {**out, "state": "off"}
        if running:
            counted = _BACKFILL_PROGRESS.match(status)
            if counted:
                out["days_done"], out["days_total"] = int(counted[1]), int(counted[2])
            paused_for = (
                "report"
                if self._busy()
                else "grading"
                if self._grading()
                else "history"
                if self._downloading()
                else "safety"
                if self._safety_running()
                else None
            )
            if paused_for:
                return {**out, "state": "paused", "paused_for": paused_for}
            return {**out, "state": "downloading"}
        if not have_key:
            return {**out, "state": "no_key"}
        if status.startswith("stopped: "):
            return {**out, "state": "stopped", "stopped_because": status.removeprefix("stopped: ")}
        return {**out, "state": "waiting"}

    async def handle(self, line: str) -> None:
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            self._error(None, PARSE_ERROR, "That isn't JSON.")
            return
        if (
            not isinstance(message, dict)
            or message.get("jsonrpc") != "2.0"
            or "method" not in message
        ):
            self._error(
                message.get("id") if isinstance(message, dict) else None,
                INVALID_REQUEST,
                "Not a JSON-RPC 2.0 request.",
            )
            return
        id_, method = message.get("id"), message["method"]
        if not isinstance(method, str):
            self._error(id_, INVALID_REQUEST, "A request's method must be a name.")
            return
        model = METHODS.get(method)
        if model is None:
            self._error(id_, METHOD_NOT_FOUND, f"No method '{method}'.")
            return
        try:
            params = model.model_validate(message.get("params") or {})
        except ValidationError as exc:
            self._error(
                id_, INVALID_PARAMS, f"Bad parameters for {method}: {exc.errors()[0]['msg']}"
            )
            return
        if method in OFF_LOOP:
            answer = self._answer(id_, method, params)
            task = (
                asyncio.Task(answer, loop=asyncio.get_running_loop(), eager_start=True)
                if method in STARTED_AT_ONCE
                else asyncio.create_task(answer)
            )
            self.background.add(task)
            task.add_done_callback(self.background.discard)
            return
        await self._answer(id_, method, params)

    async def _answer(self, id_: Any, method: str, params: BaseModel) -> None:
        try:
            result = await getattr(self, f"m_{method}")(params)
        except EngineError as exc:
            self._error(id_, ENGINE_ERROR_CODE, str(exc), {"code": exc.code, **exc.data})
            return
        except (json.JSONDecodeError, ValidationError):
            # A ValueError of the engine's own (stored data it couldn't read), not the
            # request's: logged, and said in plain words rather than as "bad parameters".
            log.exception("request %s failed", method)
            self._error(
                id_,
                ENGINE_ERROR_CODE,
                "Something went wrong reading stored data (it’s in the engine log).",
                {"code": "ENGINE_ERROR"},
            )
            return
        except ValueError as exc:
            log.info("request %s refused: %s", method, exc)
            self._error(id_, INVALID_PARAMS, str(exc))
            return
        except Exception as exc:  # noqa: BLE001 - every failure becomes a protocol error
            log.exception("request %s failed", method)
            code, data = error_code(exc)
            self._error(id_, ENGINE_ERROR_CODE, str(exc), {"code": code, **data})
            return
        self._reply(id_, result)

    # --- runs ------------------------------------------------------------------------------

    @property
    def active(self) -> Run | None:
        """The Run in progress, the first of them when the line writes several."""
        return next(iter(self.actives.values()), None)

    def _busy(self) -> bool:
        return any(not job.done() for job in self.runs.values())

    def _start_run(self, run_id: str, work) -> None:
        """Start one report's job, kept in `runs` until it is done."""
        job = asyncio.create_task(work)
        self.job = self.runs[run_id] = job

        def forget(task: asyncio.Task) -> None:
            if self.runs.get(run_id) is task:
                del self.runs[run_id]

        job.add_done_callback(forget)

    def _note_end(self, run_id: str, ended: dict[str, Any], usage: dict[str, Any]) -> None:
        self.ends[run_id] = (ended, usage)
        while len(self.ends) > ENDS_KEPT:
            del self.ends[next(iter(self.ends))]

    def _share_ai(self, *clients) -> None:
        """Reports side by side share the AI calls' slots and each tool's lock-down check."""
        for client in clients:
            share = getattr(client, "share", None)
            if share is not None:
                lock = self._gate_locks.setdefault(client.connector.tool, asyncio.Lock())
                share(self._ai_slots, lock)

    def _safety_running(self) -> bool:
        return self.safety_job is not None and not self.safety_job.done()

    def _grading(self) -> bool:
        return self.grading_job is not None and not self.grading_job.done()

    def _refuse_during_grading(self) -> None:
        if self._grading():
            raise EngineError(
                "GRADING_IN_PROGRESS",
                "Tearsheet is grading past predictions. Try again in a few minutes.",
            )

    def _downloading(self) -> bool:
        return any(not job.done() for job in self.history_jobs.values())

    def _refuse_during_history(self) -> None:
        if self._downloading():
            raise EngineError(
                "HISTORY_DOWNLOADING",
                "Tearsheet is downloading a price history for the chart. Try again in a minute.",
            )

    def _refuse_during_safety_check(self) -> None:
        if self._safety_running():
            raise EngineError(
                "SAFETY_CHECK_RUNNING",
                "The safety check is running. Wait for it to finish, then start the report.",
            )

    def _taking(self) -> bool:
        return self.take_job is not None and not self.take_job.done()

    def _refuse_during_take(self) -> None:
        if self._taking():
            raise EngineError(
                "TAKE_IN_PROGRESS",
                "Tearsheet is writing a Dig deeper take. Wait for it, or cancel it on its page.",
            )

    def _progress(self, run_id: str):
        from tearsheet.pipeline import STEPS

        def send(step: str, state: str) -> None:
            number = STEPS.index(step) + 1 if step in STEPS else 0
            self.notify(
                "progress", Progress(run_id=run_id, step=number, step_name=step, state=state)
            )

        return send

    def _tally(self, run_id: str):
        """The run's live counts, for the app's progress screen (protocol Tally)."""

        def send(tally: dict[str, Any]) -> None:
            self.notify("run_tally", RunTally(run_id=run_id, tally=Tally(**tally)))

        return send

    async def _job(
        self,
        run_id: str,
        make_run,
        resolved: asyncio.Event,
        outcome: dict[str, Any],
        steps: dict[str, str | None],
        *,
        data_factory=None,
    ) -> None:
        from tearsheet.pipeline import RunCancelled, resumable

        run = None
        # How the run ended, for the line (batch.py): ready, stopped, failed or cancelled.
        ended: dict[str, Any] = {"how": "failed", "code": "ENGINE_ERROR"}
        try:
            factory = data_factory or self.data_factory
            async with factory(run_id, self.db.conn, self.rawstore) as data:
                run, query, resume = make_run(data)
                run.readers = self.readers
                self.actives[run_id] = run
                result = await run.run(query, resume=resume)
            ended = {"how": "stopped" if result.status == "stopped" else "ready"}
            ended["report_id"] = result.report_id
            # A stopped run says so before its report so far, so the app never takes the
            # partial report for a finished one.
            if result.status == "stopped" and run.stop_error is not None:
                code, data_ = error_code(run.stop_error)
                can = resumable(self.db.conn, run_id)
                ended.update(code=code, message=str(run.stop_error), resumable=can, **data_)
                self.notify(
                    "run_failed",
                    RunFailedNote(
                        run_id=run_id,
                        # The step under way when the AI steps stopped; the pipeline went on to
                        # fill in the numbers, check and save the report so far.
                        step=steps["stopped_at"] or steps["started"],
                        message=str(run.stop_error),
                        code=code,
                        resumable=can,
                        **data_,
                    ),
                )
            if result.report_id:
                self.notify("report_ready", ReportReady(run_id=run_id, report_id=result.report_id))
        except RunCancelled:
            ended = {"how": "cancelled"}
        except Exception as exc:  # noqa: BLE001 - reported to the app, logged to standard error
            log.exception("run %s failed", run_id)
            code, data_ = error_code(exc)
            # A failed run can't resume (prepare_resume takes only stopped or interrupted ones);
            # asked of the runs table all the same, so the app and Resume never disagree.
            can = resumable(self.db.conn, run_id)
            ended = {"how": "failed", "code": code, "message": str(exc), "resumable": can, **data_}
            if no_connection(exc):
                ended["connection"] = True
            if not resolved.is_set():
                outcome["error"] = exc
            else:
                fields = {k: v for k, v in data_.items() if k in ("reset_at", "fix_command")}
                self.notify(
                    "run_failed",
                    RunFailedNote(
                        run_id=run_id,
                        step=steps["started"],
                        message=str(exc),
                        code=code,
                        resumable=can,
                        **fields,
                    ),
                )
        finally:
            # A cancelled run that saved its report anyway still counts as cancelled.
            if run is not None and run.cancel_requested:
                ended["how"] = "cancelled"
            self.last_usage = (run_id, self._usage_of(run))
            self._note_end(run_id, ended, self.last_usage[1])
            self._note_usage_reset(self.last_usage[1], ended)
            self.actives.pop(run_id, None)
            if self.readers is not None and not self.actives and not self.line.waiting:
                self.readers.close()  # the last report: give the helpers' memory back
            # A new report means new levels to measure against (its run also stored new closes).
            self._watch_after_report()
            resolved.set()
            from tearsheet.ai import close_connector

            for client in (getattr(run, "ai", None), getattr(run, "checker", None)):
                if client is None:
                    continue
                try:
                    await close_connector(client.connector)
                except Exception:  # noqa: BLE001 - cleanup only
                    log.exception("closing the AI tool after run %s", run_id)

    @staticmethod
    def _usage_of(run) -> dict[str, Any]:
        """The plan's usage as the run's AI calls last said (batch.py's usage_readings)."""
        from tearsheet.batch import usage_readings

        calls = [
            record.rate_limit
            for client in (getattr(run, "ai", None), getattr(run, "checker", None))
            if client is not None
            for record in getattr(client, "calls", None) or []
        ]
        return usage_readings(calls)

    def _note_usage_reset(self, readings: dict[str, Any], ended: dict[str, Any]) -> None:
        """Keep when the plan's usage resets, as a run or take that has just ended was told: the
        reset of the limit that stopped it, else its 5-hour window's. A time that can't be saved
        is only logged: the run's own ending must go on."""
        from tearsheet.batch import reset_moment

        five = readings.get("5h")
        said = ended.get("reset_at") if ended.get("code") == "USAGE_LIMIT" else None
        at = reset_moment(said, self.now()) or reset_moment(five and five.resets_at, self.now())
        if at is None:
            return
        try:
            config.Settings(self.db.conn).set_internal(USAGE_RESET, at.isoformat())
        except Exception:  # noqa: BLE001
            log.exception("the plan's reset time couldn't be saved")

    def _usage_resets_at(self) -> str | None:
        """When the plan's usage has surely reset (RESET_MARGIN past it), or None when that
        isn't known or is already past."""
        from tearsheet.batch import RESET_MARGIN, reset_moment

        at = reset_moment(config.Settings(self.db.conn).get(USAGE_RESET), self.now())
        return (at + RESET_MARGIN).isoformat() if at is not None and at > self.now() else None

    async def _start_job(
        self, run_id: str, make_run, *, wait_for_resolve: bool, data_factory=None
    ) -> None:
        resolved = asyncio.Event()
        outcome: dict[str, Any] = {}
        # The last step that started, and the one under way when the AI steps stopped (the
        # first progress note after the run's stop error is set closes that step).
        steps: dict[str, str | None] = {"started": None, "stopped_at": None}

        original = make_run

        def with_resolve_signal(data):
            run, query, resume = original(data)
            send = run.progress

            def progress(step: str, state: str) -> None:
                if run.stop_error is not None and steps["stopped_at"] is None:
                    steps["stopped_at"] = steps["started"]
                if state == "started":
                    steps["started"] = step
                send(step, state)
                if step == "resolve" and state == "done":
                    resolved.set()

            run.progress = progress
            return run, query, resume

        self._start_run(
            run_id,
            self._job(
                run_id, with_resolve_signal, resolved, outcome, steps, data_factory=data_factory
            ),
        )
        if wait_for_resolve:
            await resolved.wait()
            if "error" in outcome:
                exc = outcome["error"]
                code, data = error_code(exc)
                raise EngineError(code, str(exc), **data) from exc
        else:
            resolved.set()

    async def m_run_report(self, p) -> dict[str, Any]:
        if not config.test_mode():  # a test copy's report ends at once (TEST_COPY)
            self._refuse_during_safety_check()
        if self._busy():
            raise EngineError(
                "RUN_IN_PROGRESS", "A report is already running. Wait for it, or cancel it."
            )
        self._refuse_during_take()
        self._refuse_during_grading()
        self._refuse_during_history()
        return await self._begin_report(p.query, p.tool)

    async def _begin_report(
        self,
        query: str,
        tool: str | None,
        *,
        update: UpdatePlan | None = None,
        run_id: str | None = None,
    ) -> dict[str, Any]:
        """Start a full report, or with `update` an updated version of the company's newest
        report, and answer once step 1 has found the company. The caller has checked that
        nothing it can't run beside is running (run_report, or the line)."""
        from tearsheet.pipeline import Run, new_run_id

        if config.test_mode():
            return self._begin_test_copy()
        ai = self.ai_factory(self.db.conn, tool)
        checker = self.checker_factory(self.db.conn, ai) if ai is not None else None
        self._share_ai(ai, checker)
        now = self.now()
        run_id = run_id or new_run_id(now)

        def make_run(data):
            run = Run(
                self.db.conn,
                data,
                ai,
                self.method,
                mode="full",
                now=now,
                out_dir=None,
                progress=self._progress(run_id),
                tally=self._tally(run_id),
                run_id=run_id,
                rawstore=self.rawstore,
                checker=checker,
                log_predictions=self.log_predictions,
                backup_dir=self._backup_dir(),
                update=update,
            )
            return run, query, False

        await self._start_job(run_id, make_run, wait_for_resolve=True)
        return {"run_id": run_id, **self._run_company(run_id)}

    def _begin_test_copy(self) -> dict[str, Any]:
        """A test copy's report: it ends before any data or AI call, with TEST_COPY, as a
        `run_failed` sent just after the reply (and, in the line, as that company's ending)."""
        from tearsheet.pipeline import new_run_id

        run_id = new_run_id(self.now())

        async def end() -> None:
            self._note_end(
                run_id, {"how": "failed", "code": TEST_COPY, "message": TEST_COPY_MESSAGE}, {}
            )
            self.notify(
                "run_failed",
                RunFailedNote(run_id=run_id, step=None, message=TEST_COPY_MESSAGE, code=TEST_COPY),
            )

        self._start_run(run_id, end())
        return {"run_id": run_id, "ticker": None, "name": None}

    async def m_resume(self, p) -> dict[str, Any]:
        self._refuse_during_safety_check()
        # The report that paused the line resumes beside the line's others, still being written.
        pause = self.line.paused
        beside = pause is not None and pause.run_id == p.run_id and not self._other_reports()
        if self._busy() and not beside:
            raise EngineError("RUN_IN_PROGRESS", "A report is already running.")
        self._refuse_during_take()
        self._refuse_during_grading()
        self._refuse_during_history()
        return await self._resume_run(p)

    async def _resume_run(self, p) -> dict[str, Any]:
        """Resume the run; the caller has checked that nothing it can't run beside is going."""
        from tearsheet.pipeline import prepare_resume
        from tearsheet.replay import ReplayError

        row = self.db.conn.execute(
            "SELECT ai_tool FROM runs WHERE run_id = ?", (p.run_id,)
        ).fetchone()
        if row is None:
            raise EngineError("NOT_RESUMABLE", f"No run {p.run_id}.")
        ai = self.ai_factory(self.db.conn, row[0]) if row[0] else None
        checker = self.checker_factory(self.db.conn, ai) if ai is not None else None
        self._share_ai(ai, checker)
        try:
            run, ticker = prepare_resume(
                self.db.conn,
                p.run_id,
                raw_dir=self.paths.raw,
                ai=ai,
                out_dir=None,
                progress=self._progress(p.run_id),
                checker=checker,
                tally=self._tally(p.run_id),
            )
        except ReplayError as exc:
            raise EngineError("NOT_RESUMABLE", str(exc)) from exc

        @asynccontextmanager
        async def no_data(run_id, conn, rawstore):
            yield None  # resume reads the run's own stored inputs

        # Passed to the job itself: swapping self.data_factory around _start_job restored it
        # before the job ran, so a resume opened live data (and read keys) it never used.
        await self._start_job(
            p.run_id, lambda data: (run, ticker, True), wait_for_resolve=False, data_factory=no_data
        )
        # Resume of the report that paused the line carries on with the line after it.
        if self.line.resume(p.run_id) is not None:
            self._line_changed()
            self._kick_line()
        return {"run_id": p.run_id, **self._run_company(p.run_id)}

    def _run_company(self, run_id: str) -> dict[str, str | None]:
        """The company the run resolved, so the app names the run by it and not by the query."""
        from tearsheet.companies import run_company

        return run_company(self.db.conn, run_id)

    async def m_cancel(self, p) -> dict[str, Any]:
        return {"ok": self._cancel_run(p.run_id)}

    def _cancel_run(self, run_id: str | None) -> bool:
        run = self.actives.get(run_id) if run_id is not None else None
        if run is None:
            return False
        run.cancel()
        return True

    # --- the line: several reports, side by side (batch.py) ---------------------------------

    def _line_state(self) -> dict[str, Any]:
        """The line, with how long one of Liam's reports usually takes, for its time left, and
        when the plan's usage resets, for starting a line then."""
        from tearsheet.batch import typical_report

        return {
            **self.line.state(),
            "side_by_side": config.REPORTS_IN_PARALLEL,
            "typical": typical_report(self.db.conn),
            "usage_resets_at": self._usage_resets_at(),
        }

    def _line_changed(self) -> None:
        from tearsheet.batch import SETTING
        from tearsheet.protocol import LineState

        config.Settings(self.db.conn).set_internal(SETTING, self.line.dumps())
        self.notify("line_changed", LineState(**self._line_state()))
        self._watch_line_pause()

    def _watch_line_pause(self) -> None:
        """A pause that ends by itself gets its wait; any other change ends the wait."""
        pause = self.line.paused
        want = pause if pause is not None and pause.wait_until else None
        waiting = self.line_wake is not None and not self.line_wake.done()
        if waiting and self.line_wake_for is want:
            return
        if waiting and self.line_wake is not asyncio.current_task():
            self.line_wake.cancel()
        self.line_wake, self.line_wake_for = None, want
        if want is not None:
            self.line_wake = asyncio.create_task(self._wake_line(want))

    async def _wake_line(self, pause) -> None:
        """Wait until the pause's time, then resume the stopped report (or just go on)."""
        from tearsheet.protocol import RunIdParams

        until = datetime.fromisoformat(pause.wait_until)
        while (left := (until - self.now()).total_seconds()) > 0:
            await self.line_sleep(min(left, self.line_sleep_s))
        while self._something_running():
            await asyncio.sleep(self.line_poll_s)
        if self.line.paused is not pause:
            return
        self.line_wake, self.line_wake_for = None, None
        run_id = self.line.wake()
        if run_id is not None:
            try:
                await self.m_resume(RunIdParams(run_id=run_id))
                return
            except EngineError as exc:
                log.warning("the line couldn't resume %s: %s", run_id, exc)
                self.line.carry_on()
            except Exception:  # noqa: BLE001 - else the pause would stay on a time already past
                log.exception("the line couldn't resume %s", run_id)
                self.line.carry_on()
        self._line_changed()
        self._kick_line()

    def _kick_line(self) -> None:
        if self.line_job is None or self.line_job.done():
            self.line_job = asyncio.create_task(self._run_line())

    def _something_running(self) -> bool:
        return (
            self._busy()
            or self._grading()
            or self._downloading()
            or self._safety_running()
            or self._taking()
        )

    def _other_reports(self) -> bool:
        """A report that isn't the line's is being written: one started by itself, or one still
        stopping after Cancel all."""
        ours = {self._line_starting, *(e.run_id for e in self.line.together)}
        return any(not job.done() for run_id, job in self.runs.items() if run_id not in ours)

    def _line_blocked(self) -> bool:
        """Something the line's reports never run beside is under way."""
        return (
            self._other_reports()
            or self._grading()
            or self._downloading()
            or self._safety_running()
            or self._taking()
        )

    async def _run_line(self) -> None:
        """Write the line's reports. An error in the line itself (not in a report) used to end
        this task silently, with a company left showing as being written; now its reports are
        ended and the line pauses with a sentence, for Carry on."""
        try:
            await self._line_loop()
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - logged; the line pauses instead of stopping unseen
            log.exception("the report line stopped on an error")
            await self._line_recover()

    async def _line_recover(self) -> None:
        from tearsheet.batch import LINE_ERROR, Pause

        line = self.line
        jobs = self._line_jobs()
        if jobs:
            await asyncio.wait(jobs)
        for entry in list(line.together):
            ended, _ = self._end_of(entry)
            try:
                line.end(entry, ended, now=self.now())
            except Exception:  # noqa: BLE001
                line.leave(entry)
        if line.paused is None and line.waiting:
            line.paused = Pause(
                LINE_ERROR,
                "The line stopped on an unexpected error (it’s in the engine log). "
                "Carry on to go on.",
            )
        try:
            self._line_changed()
        except Exception:  # noqa: BLE001
            log.exception("the report line's state couldn't be saved")

    def _line_jobs(self) -> set[asyncio.Task]:
        """The jobs of the reports the line is writing that haven't ended."""
        jobs = (self.runs.get(e.run_id) for e in self.line.together if e.run_id)
        return {job for job in jobs if job is not None and not job.done()}

    def _end_of(self, entry: Entry) -> tuple[dict[str, Any], dict[str, Any]]:
        """How the entry's run ended, and the plan's usage then."""
        unseen = ({"how": "failed", "code": "ENGINE_ERROR"}, {})
        return self.ends.pop(entry.run_id, unseen) if entry.run_id else unseen

    def _settle_line(self) -> None:
        """Take in the line's reports that have ended."""
        line, going = self.line, self._line_jobs()
        for entry in list(line.together):
            if self.runs.get(entry.run_id) in going:
                continue
            ended, usage = self._end_of(entry)
            line.end(entry, ended, now=self.now())
            if usage and entry.run_id not in self._usage_ok:
                line.check_usage(usage, self.now())
            self._line_changed()

    def _check_usage_now(self) -> None:
        """The 80% guard before another report starts beside those being written: what their AI
        calls have said so far, and what the last report to end was told. A report alone starts
        without it, as each one did when they were written one at a time."""
        known = [(run_id, self._usage_of(run)) for run_id, run in self.actives.items()]
        if self.last_usage is not None:
            known.append(self.last_usage)
        for run_id, usage in known:
            if usage and run_id not in self._usage_ok:
                self.line.check_usage(usage, self.now())
        if self.line.paused is not None:
            self._line_changed()

    def _pass_usage(self) -> None:
        """Carry on: the usage these reports have seen, or will, doesn't pause the line again;
        a report started after this one's go-ahead does."""
        self._usage_ok = set(self.actives)
        if self.last_usage is not None:
            self._usage_ok.add(self.last_usage[0])

    async def _line_loop(self) -> None:
        """Write the line's reports, up to REPORTS_IN_PARALLEL at once. The next one starts as
        soon as one ends, unless the line is paused or something it can't run beside is going.
        This task alone starts and ends the line's reports; it looks again every `line_poll_s`,
        for a line changed meanwhile (Carry on, a Resume, companies added)."""
        line = self.line
        while True:
            self._settle_line()
            jobs = self._line_jobs()
            more = bool(line.waiting) and line.paused is None
            if not more and not jobs:
                return
            full = len(line.together) >= config.REPORTS_IN_PARALLEL
            if more and not full and not self._line_blocked():
                if line.together:
                    self._check_usage_now()
                if line.paused is None:
                    await self._start_next()
            elif jobs:  # wait, not gather: cancelling this never stops a report
                await asyncio.wait(
                    jobs, timeout=self.line_poll_s, return_when=asyncio.FIRST_COMPLETED
                )
            else:
                await asyncio.sleep(self.line_poll_s)

    async def _start_next(self) -> None:
        """Start the line's next report, and come back once step 1 has found its company. One
        that couldn't start is marked so."""
        from tearsheet.pipeline import new_run_id

        line, round_ = self.line, self.line.round
        entry = line.take_next()
        self._line_changed()
        if entry.run_id is not None and await self._resume_in_line(entry):
            if line.round != round_:
                self._cancel_run(entry.run_id)
            return
        try:
            self._line_starting = new_run_id(self.now())
            started = await self._begin_report(
                entry.ticker, None, update=self._update_plan(entry), run_id=self._line_starting
            )
        except Exception as exc:  # noqa: BLE001 - that company is marked stopped
            if isinstance(exc, EngineError):
                code, data = exc.code, exc.data
            else:
                log.exception("the line's report on %s didn't start", entry.ticker)
                code, data = error_code(exc)
            if line.round == round_:
                line.end(
                    entry,
                    {
                        "how": "failed",
                        "code": code,
                        "message": str(exc),
                        "connection": no_connection(exc) or no_connection(exc.__cause__ or exc),
                        **data,
                    },
                    now=self.now(),
                )
                self._line_changed()
            return
        finally:
            self._line_starting = None
        if line.round != round_:  # Cancel all while step 1 ran
            self._cancel_run(started["run_id"])
            return
        entry.run_id = started["run_id"]
        if started.get("name"):
            entry.name = started["name"]
        self._line_changed()

    @staticmethod
    def _update_plan(entry: Entry) -> UpdatePlan | None:
        """An update entry's plan: its ticks (None: whatever is out of date at its turn), and
        when it was added to the line, which is when its refresh was confirmed. A full entry,
        or one from a line saved before updates, has none."""
        from tearsheet.ai.schemas import SectionKey
        from tearsheet.section_refresh import UpdatePlan

        if entry.kind != "update":
            return None
        ticked = (
            frozenset(SectionKey(s) for s in entry.sections) if entry.sections is not None else None
        )
        confirmed = datetime.fromisoformat(entry.added_at) if entry.added_at else None
        return UpdatePlan(ticked=ticked, confirmed_at=confirmed)

    async def _resume_in_line(self, entry: Entry) -> bool:
        """A report being written when Tearsheet quit, or stopped by the problem that paused the
        line: resumed where it stopped, if its run can be. Says whether it was; if not, it starts
        again."""
        from tearsheet.protocol import RunIdParams

        row = self.db.conn.execute(
            "SELECT status FROM runs WHERE run_id = ?", (entry.run_id,)
        ).fetchone()
        if row is None or row[0] not in ("interrupted", "stopped"):
            entry.run_id = None
            return False
        try:
            await self._resume_run(RunIdParams(run_id=entry.run_id))
        except EngineError as exc:
            log.warning("the line couldn't resume %s: %s", entry.run_id, exc)
            entry.run_id = None
            return False
        return True

    def _line_plan(self, p) -> tuple[list[Entry], list[Skip]]:
        from tearsheet.companies import _aliases
        from tearsheet.data import membership

        holdings = membership.load_bundled()
        return self.line.plan(
            [*self._group_tickers(holdings, p.group, p.sector), *p.queries],
            holdings=holdings,
            tickers={row.ticker: row.cik for row in holdings.rows},
            aliases=_aliases(),
            conn=self.db.conn,
            now=self.now(),
            existing=self._existing(p),
        )

    @staticmethod
    def _existing(p) -> str:
        """What becomes of a company with a report: as asked, but the out_of_date group always
        plans updates."""
        return "update" if p.group == "out_of_date" else p.existing

    def _group_tickers(self, holdings, group: str | None, sector: str | None) -> list[str]:
        """The quick adds' companies, largest index weight first, one ticker each: the whole
        S&P 500, one sector, the rest (every company without a finished report yet), the
        watchlist's, the peers of the companies with a report that have none themselves, or what
        is out of date (every company with a finished report that isn't hidden; the plan's SEC
        check keeps those with something to do, and puts them oldest first)."""
        from tearsheet import watchlist
        from tearsheet.batch import finished_reports, finished_versions

        if group is None:
            return []
        companies = holdings.companies()
        if group == "sector":
            if not sector or not any(c.sector == sector for c in companies):
                raise ValueError(f"No S&P 500 sector is called {sector!r}.")
            companies = holdings.sector_members(sector)
        elif group == "rest":
            done = finished_reports(self.db.conn)
            companies = [c for c in companies if c.cik not in done]
        elif group == "watchlist":
            watched = watchlist.watched(self.db.conn)
            companies = [c for c in companies if c.cik in watched]
        elif group == "peers":
            peers = self._peers_without_report(holdings, finished_reports(self.db.conn))
            companies = [c for c in companies if c.cik in peers]
        elif group == "out_of_date":
            versions = finished_versions(self.db.conn)
            companies = [c for c in companies if c.cik in versions]
        return [c.tickers[0] for c in companies]

    def _peers_without_report(self, holdings, done: Iterable[int]) -> set[int]:
        """The peers (peers.py) of every company with a finished report, less those with one."""
        from tearsheet.peers import build_peer_group

        done, cap = set(done), int(self.method.peers["peer_cap"])
        peers: set[int] = set()
        for cik in done:
            if holdings.has(cik):
                peers.update(build_peer_group(holdings, cik, cap=cap, trend=0).peers)
        return peers - done

    def _plan_answer(self, entries: list[Entry], skipped: list[Skip]) -> dict[str, Any]:
        """The plan for the app, with when official slots open again for the companies in it
        that won't be official now: its entries that aren't, and those left out (in the line
        already, up to date, ...)."""
        from tearsheet.batch import next_slots

        ciks = [e.cik for e in entries if not e.official]
        ciks += [s.cik for s in skipped if s.cik is not None]
        slots = next_slots(self.db.conn, ciks, now=self.now())
        return {
            "items": [e.item() for e in entries],
            "skipped": [{"query": s.query, "reason": s.reason, "kind": s.kind} for s in skipped],
            "line": self._line_state(),
            "next_slots": [{"day": day.isoformat(), "count": n} for day, n in slots],
        }

    async def m_plan_line(self, p) -> dict[str, Any]:
        """What add_to_line would add, and which companies would make a new official
        prediction. Nothing changes. Answered off the loop (OFF_LOOP), one plan at a time."""
        async with self._plan_lock:
            entries, skipped = self._line_plan(p)
            entries, left_out = await self._check_updates(
                entries,
                self._existing(p),
                self._ticks(p, entries),
                oldest_first=p.group == "out_of_date",
            )
            return self._plan_answer(entries, skipped + left_out)

    @staticmethod
    def _ticks(p, entries: list[Entry]) -> list[str] | None:
        """The sections to rewrite, given for exactly one company (one query, no group);
        otherwise None: each update rewrites whatever is out of date at its turn."""
        if p.sections is None or p.group is not None or len(p.queries) != 1 or len(entries) != 1:
            return None
        return list(p.sections)

    async def _check_updates(
        self,
        entries: list[Entry],
        existing: str,
        sections: list[str] | None,
        *,
        oldest_first: bool = False,
    ) -> tuple[list[Entry], list[Skip]]:
        """With existing "update", each company with a finished report that isn't hidden
        becomes an update entry: what SEC's filing list says is out of date in it, and its
        calls. Only SEC's filing lists are asked for (no document, no AI call), through the
        shared SEC limiter, with a plan_progress note every PLAN_PROGRESS_EVERY companies and
        at the end. A company with no such report stays a full entry. Gives the entries kept,
        and those left out:

        - up_to_date: with no ticks, nothing out of date and no official slot open. With its
          slot open it is kept as the numbers only: sections None (whatever is out of date at
          its turn, so a filing out before then is still rewritten), 0 calls today.
        - unchecked: SEC's filing list failed for that company alone (one_company_unchecked).
          Any other failure (SEC blocking Tearsheet, no internet, a cancel) fails the plan, and
          so do SEC_DOWN_AFTER companies in a row with SEC itself in trouble (a 5xx or 429,
          sec_not_answering), with LINE_SEC_NOT_ANSWERING. Any answer from SEC (a filing list,
          or a 404 for one company) starts that count again.

        With `oldest_first` (the out_of_date group) the entries go oldest first by their oldest
        out-of-date section's date. A section no version wrote, or one a confirmed error
        stopped, has no date and counts as oldest; a numbers-only entry goes by its newest
        finished version's date; a full entry (a company with no report) goes first."""
        from tearsheet import wording
        from tearsheet.batch import Skip, finished_versions, section_calls
        from tearsheet.data import membership
        from tearsheet.http import HTTPFailure
        from tearsheet.protocol import PlanProgress
        from tearsheet.section_refresh import check_company

        if existing != "update":
            return entries, []
        conn = self.db.conn
        versions = finished_versions(conn)
        todo = [e for e in entries if e.cik in versions]
        if not todo:
            return entries, []
        holdings = membership.load_bundled()
        per_section = section_calls(conn)
        now = self.now()
        left_out: dict[int, Skip] = {}
        oldest: dict[int, datetime] = {}
        sec_down = 0  # companies in a row with SEC itself in trouble
        async with self.data_factory(f"plan-{now:%Y%m%dT%H%M%SZ}", conn, self.rawstore) as data:
            for done, entry in enumerate(todo, 1):
                try:
                    found = await check_company(
                        conn, data, entry.cik, method=self.method, holdings=holdings, now=now
                    )
                except HTTPFailure as exc:
                    if not one_company_unchecked(exc):
                        raise
                    sec_down = sec_down + 1 if sec_not_answering(exc) else 0
                    if sec_down >= SEC_DOWN_AFTER:
                        log.warning("the plan's SEC check stopped: %s", exc)
                        raise EngineError("ENGINE_ERROR", wording.LINE_SEC_NOT_ANSWERING) from exc
                    log.warning("the plan couldn't check %s: %s", entry.ticker, exc)
                    # The list that failed may be a predecessor's or a trend peer's
                    # (check_company asks for those too), but the reason names the company
                    # being checked: it is that company that couldn't be checked.
                    why = wording.LINE_UNCHECKED.format(ticker=entry.ticker)
                    left_out[entry.cik] = Skip(entry.ticker, why, "unchecked", entry.cik)
                else:
                    sec_down = 0
                    stale = [s for s in found.values() if s.out_of_date]
                    if sections is None and not stale and not entry.official:
                        why = wording.LINE_UP_TO_DATE.format(ticker=entry.ticker)
                        left_out[entry.cik] = Skip(entry.ticker, why, "up_to_date", entry.cik)
                    else:
                        self._as_update(entry, list(found.values()), sections, per_section)
                        oldest[entry.cik] = min(
                            (s.written_at or _EARLIEST for s in stale),
                            default=versions[entry.cik],
                        )
                if done % PLAN_PROGRESS_EVERY == 0 or done == len(todo):
                    self.notify("plan_progress", PlanProgress(done=done, total=len(todo)))
        kept = [e for e in entries if e.cik not in left_out]
        if oldest_first:
            kept.sort(key=lambda e: oldest.get(e.cik, _EARLIEST))
        return kept, list(left_out.values())

    def _as_update(
        self, entry: Entry, statuses: list[Status], sections: list[str] | None, per_section: float
    ) -> None:
        """The entry made an update: its sections as the plan's check found them, the ticks
        (None: whatever is out of date at its turn) and its calls, for what is out of date now
        or exactly the ticks."""
        from tearsheet.ai.schemas import SectionKey
        from tearsheet.batch import rewrite_calls, update_estimate
        from tearsheet.section_refresh import SECTION_TITLES

        writes = (
            {SectionKey(s) for s in sections}
            if sections is not None
            else {s.key for s in statuses if s.out_of_date}
        )
        entry.kind = "update"
        entry.sections = sections
        entry.statuses = [
            {
                "key": s.key.value,
                "title": SECTION_TITLES[s.key],
                "written_at": s.written_at.isoformat() if s.written_at else None,
                "out_of_date": s.out_of_date,
                "why": s.why,
                "from_report_id": s.from_report_id,
                "calls": rewrite_calls(s, per_section),
            }
            for s in statuses
        ]
        entry.calls, entry.calls_max = update_estimate(
            self.db.conn, statuses, writes=writes, per_section=per_section
        )

    async def m_line_groups(self, p) -> dict[str, Any]:
        """The quick adds and how many companies each holds: the whole S&P 500, each sector,
        the rest (those without a finished report yet), the watchlist, the peers without a
        report, and what is out of date. That count is taken from the stored reports alone, with
        no SEC call (out_of_date_on_record, and an open official slot); the plan's SEC check
        gives the exact one. Each company comes with the quick adds it is in, for the globe."""
        from tearsheet import watchlist
        from tearsheet.batch import finished_reports, finished_versions
        from tearsheet.data import membership
        from tearsheet.predictions import slot_open
        from tearsheet.section_refresh import (
            current_prompts,
            out_of_date_on_record,
            visible_versions,
        )

        conn = self.db.conn
        written = visible_versions(conn)
        holdings = membership.load_bundled()
        companies = holdings.companies()
        done = finished_reports(conn)
        versions = finished_versions(conn)
        watched = watchlist.watched(conn)
        now, prompts = self.now(), current_prompts()
        out_of_date = {
            c.cik
            for c in companies
            if c.cik in versions
            and (
                slot_open(conn, c.cik, now)
                or out_of_date_on_record(
                    conn, c.cik, now=now, prompts=prompts, versions=written.get(c.cik, ())
                )
            )
        }
        members = {
            "rest": {c.cik for c in companies} - set(done),
            "out_of_date": out_of_date,
            "watchlist": {c.cik for c in companies if c.cik in watched},
            "peers": self._peers_without_report(holdings, done),
        }
        sectors: dict[str, int] = {}
        for c in companies:
            sectors[c.sector] = sectors.get(c.sector, 0) + 1
        return {
            "all": len(companies),
            **{name: len(ciks) for name, ciks in members.items()},
            "sectors": [{"name": k, "count": v} for k, v in sorted(sectors.items())],
            "companies": [
                {
                    "ticker": c.tickers[0],
                    "cik": c.cik,
                    "name": c.name,
                    "sector": c.sector,
                    "weight": c.weight,
                    "groups": [name for name, ciks in members.items() if c.cik in ciks],
                }
                for c in companies
            ],
        }

    async def m_add_to_line(self, p) -> dict[str, Any]:
        """Plan the companies as plan_line does, then add them to the line. Answered off the
        loop (OFF_LOOP), one plan at a time. Liam's requests while it asks SEC still count: after
        a Cancel all nothing is added (it is refused with LINE_CLEARED_WHILE_CHECKING), and a
        company taken out of the line meanwhile is left out. With `start_at`, a line that isn't
        going yet starts then by itself (ReportLine.schedule)."""
        from tearsheet import wording
        from tearsheet.batch import REOPENED, SCHEDULED, Skip

        async with self._plan_lock:
            entries, skipped = self._line_plan(p)
            round_ = self.line.round
            self._removed_while_adding = set()
            try:
                entries, left_out = await self._check_updates(
                    entries,
                    self._existing(p),
                    self._ticks(p, entries),
                    oldest_first=p.group == "out_of_date",
                )
            finally:
                removed, self._removed_while_adding = self._removed_while_adding, None
            if self.line.round != round_:
                # Cancel all came during the check: it stands, and nothing starts.
                raise ValueError(wording.LINE_CLEARED_WHILE_CHECKING)
            skipped += left_out
            entries = [e for e in entries if e.ticker not in removed]
            # Planned before the SEC check: a company put back in the line meanwhile (Carry
            # on puts back one that couldn't start) isn't added twice.
            taken = {e.cik for e in (*self.line.waiting, *self.line.together)}
            skipped += [
                Skip(e.ticker, f"{e.ticker} is already in the line.", "in_line", e.cik)
                for e in entries
                if e.cik in taken
            ]
            entries = [e for e in entries if e.cik not in taken]
            if entries:
                # Starting a new list carries on a line left from last time, and a new time
                # replaces the one it had; a pause for a problem (a usage limit, say) stays until
                # Resume or carry on.
                going = self.line.paused is None and self._report_line_going()
                held = self.line.paused.code if self.line.paused is not None else None
                if held == REOPENED or (held == SCHEDULED and p.start_at is not None):
                    self.line.carry_on()
                self.line.add(entries, now=self.now())
                if p.start_at is not None and not going:
                    self.line.schedule(p.start_at, self.now())
                self._line_changed()
                self._kick_line()
            return self._plan_answer(entries, skipped)

    async def m_get_line(self, p) -> dict[str, Any]:
        return self._line_state()

    async def m_remove_from_line(self, p) -> dict[str, Any]:
        if self._removed_while_adding is not None:
            self._removed_while_adding.add(p.ticker)  # an add waiting for SEC leaves it out
        if self.line.remove(p.ticker):
            self._line_changed()
        return self._line_state()

    async def m_clear_line(self, p) -> dict[str, Any]:
        """Cancel all: the reports being written stop, and nothing is left waiting."""
        writing = [e.run_id for e in self.line.together]
        self.line.clear()
        for run_id in writing:
            self._cancel_run(run_id)
        self._line_changed()
        return self._line_state()

    async def stop_reports(self) -> None:
        """The engine is quitting. The line stops first, so it neither counts the stopped reports
        nor starts the next; it is kept as it is, and comes back paused next time."""
        from tearsheet.batch import SETTING

        # A report just started, whose entry doesn't have its run yet, is resumed too.
        if self._line_starting in self.actives:
            for entry in self.line.together:
                if entry.run_id is None:
                    entry.run_id = self._line_starting
            config.Settings(self.db.conn).set_internal(SETTING, self.line.dumps())
        # The take line too: it comes back paused next time, its take written again.
        for task in (self.line_job, self.line_wake, self.take_line_job, self.take_line_wake):
            if task is not None:
                task.cancel()
        reports = list(self.runs.values())
        for run_id, job in self.runs.items():
            if run_id not in self.actives:  # its data isn't open yet: nothing to resume
                job.cancel()
        for active in list(self.actives.values()):
            # Interrupted, not cancelled: the line resumes it next time instead of starting
            # the company again (whose official prediction may already be logged).
            active.cancel(interrupted=True)
        await asyncio.gather(*reports, return_exceptions=True)

    async def m_carry_on_line(self, p) -> dict[str, Any]:
        """Go on with the companies still waiting, without resuming a stopped report; past the
        weekly 80%, Liam's yes to going on."""
        self._pass_usage()
        self.line.carry_on(self.now())
        self._line_changed()
        self._kick_line()
        return self._line_state()

    async def wait_for_job(self) -> None:
        if self.job is not None:
            await self.job

    async def wait_for_take(self) -> None:
        if self.take_job is not None:
            await self.take_job

    async def wait_for_line(self) -> None:
        """Until the line has nothing more to start (it is empty or paused)."""
        while self.line_job is not None and not self.line_job.done():
            await asyncio.wait({self.line_job})

    async def wait_for_safety_check(self) -> None:
        if self.safety_job is not None:
            await self.safety_job

    async def wait_for_grading(self) -> None:
        """Until grading and any history download are done and every reply answered off the
        loop has been written."""
        while self.background or self._grading() or self._downloading():
            await asyncio.gather(*self.background, return_exceptions=True)
            if self.grading_job is not None:
                await asyncio.gather(self.grading_job, return_exceptions=True)
            await asyncio.gather(*self.history_jobs.values(), return_exceptions=True)

    # --- reports, predictions and reviews --------------------------------------------------------

    async def m_get_report(self, p) -> dict[str, Any]:
        from tearsheet import report_numbers
        from tearsheet.companies import display_name
        from tearsheet.data import membership
        from tearsheet.key_numbers import key_numbers
        from tearsheet.render import render_html

        row = self.db.conn.execute(
            "SELECT report_id, run_id, created_at, narrative_complete FROM reports WHERE report_id = ?",
            (p.report_id,),
        ).fetchone()
        if row is None:
            raise EngineError("ENGINE_ERROR", f"No report {p.report_id}.")
        stored = self.db.conn.execute(
            "SELECT json FROM sections WHERE report_id = ? AND key = 'report'", (p.report_id,)
        ).fetchone()
        report = json.loads(stored[0])
        run_row = self.db.conn.execute(
            "SELECT u.cik, c.name FROM runs u LEFT JOIN companies c ON c.cik = u.cik"
            " WHERE u.run_id = ?",
            (row["run_id"],),
        ).fetchone()
        cik = run_row[0] if run_row else None
        # The name the app shows, in the page too: the S&P list's, never SEC's "US BANCORP \DE\".
        name = display_name(
            membership.load_bundled(),
            cik,
            (run_row[1] if run_row else None) or report.get("company"),
        )
        numbers = None
        bar = None
        keys = None
        if cik is not None:
            # Saved reports always open, whatever is broken: without its numbers if need be.
            try:
                numbers = report_numbers.numbers_for(
                    self.db.conn, report, row["run_id"], cik, report_id=row["report_id"]
                )
                bar = report_numbers.bar_numbers(self.db.conn, numbers, row["run_id"], cik)
                keys = key_numbers(self.db.conn, numbers, bar, row["run_id"], cik)
            except Exception:  # noqa: BLE001 - logged; the report opens from its text alone
                log.exception("reading the numbers of report %s", p.report_id)
        claims = (numbers or {}).get("claims")
        analysts = (
            await self._analyst_panel(report, row["run_id"], row["created_at"])
            if cik is not None
            else None
        )
        return {
            "report_id": row["report_id"],
            "run_id": row["run_id"],
            "ticker": report.get("ticker", ""),
            "cik": cik,
            "name": name or None,
            "created_at": row["created_at"],
            "narrative_complete": bool(row["narrative_complete"]),
            "kept": claims.get("kept") if isinstance(claims, dict) else None,
            "bar": bar,
            "key_numbers": keys,
            "html": render_html(
                {**report, "company": name} if name else report,
                mode="app",
                view=p.view,
                column=p.column,
                narrow=p.narrow,
                side=p.side,
                motion=p.motion,
                numbers=numbers,
                analysts=analysts,
                report_id=row["report_id"],
            ),
        }

    async def m_export_report(self, p) -> dict[str, Any]:
        """A download of a saved report (export/), made from what is stored, read-only, with no
        AI: the PDF's print page for the app to print, or the deck or workbook's bytes. The PDF
        asks analystdb for its figures as of the report's price date, as the report page does."""
        import base64

        from tearsheet.export import data as export_data
        from tearsheet.export import deck, pdf, workbook

        try:
            d = export_data.load(self.db.conn, p.report_id, raw_dir=self.paths.raw)
        except export_data.NotFound as exc:
            raise EngineError("ENGINE_ERROR", f"No report {p.report_id}.") from exc
        stem = re.sub(
            r"[^A-Za-z0-9.\- ]", "", f"{d.ticker} Tearsheet {d.made_on.day} {d.made_on:%b %Y}"
        )
        answer: dict[str, Any] = {
            "report_id": d.report_id,
            "kind": p.kind,
            "file_name": f"{stem.strip() or 'Tearsheet report'}.{p.kind}",
            "html": None,
            "data_base64": None,
            "footer": "",
        }
        if p.kind == "pdf":
            analysts = await self._analyst_panel(
                {"ticker": d.ticker}, d.run_id, d.created_at.isoformat()
            )
            answer["html"] = pdf.render(d, analysts)
            answer["footer"] = pdf.footer_text(d)
        else:
            blob = workbook.build(d) if p.kind == "xlsx" else deck.build(d)
            answer["data_base64"] = base64.b64encode(blob).decode("ascii")
        return answer

    async def m_export_all(self, p) -> dict[str, Any]:
        """Export all data (export/all_data.py): one Excel file of every company, from what is
        stored, read-only, with no AI. It runs in a thread on a read-only connection of its
        own, so the engine keeps answering while it is made."""
        import base64

        from tearsheet.export import all_data

        made = await asyncio.to_thread(all_data.build, self.paths.db, app_version=p.app_version)
        return {
            "file_name": made.file_name,
            "data_base64": base64.b64encode(made.data).decode("ascii"),
            "rows": made.rows,
        }

    def _report_day(self, run_id: str, created_at: str):
        """The day a report is as of: its price date, else the Eastern day it was made."""
        from tearsheet.http import EASTERN
        from tearsheet.report_numbers import run_price_date

        day = run_price_date(self.db.conn, run_id)
        return day or datetime.fromisoformat(created_at).astimezone(EASTERN).date()

    def _analysts(self):
        """The source of analyst ratings chosen now (data/analyst_sources.py)."""
        return chosen(config.Settings(self.db.conn), self.analystdb, self.massive_analysts)

    async def _analyst_panel(self, report: dict, run_id: str, created_at: str):
        """The chosen source's panel for a report, as of its price date: its figures or the
        quiet line. None, and so no panel at all, with no source chosen or if anything here goes
        wrong: it never fails or changes the report itself."""
        ticker = str(report.get("ticker") or "")
        if not ticker:
            return None
        try:
            return await self._analysts().panel(ticker, self._report_day(run_id, created_at))
        except Exception:  # noqa: BLE001 - logged; the report opens as it always has
            log.exception("the analyst panel for %s", ticker)
            return None

    def _report_target(self, report_id: str) -> tuple[str, int, str]:
        """The run id, company cik and ticker behind a stored report."""
        from tearsheet.data import membership

        row = self.db.conn.execute(
            "SELECT r.run_id, u.cik, (SELECT json FROM step_outputs s WHERE s.run_id = r.run_id"
            " AND s.step = 'resolve') FROM reports r JOIN runs u ON u.run_id = r.run_id"
            " WHERE r.report_id = ?",
            (report_id,),
        ).fetchone()
        if row is None or row[1] is None:
            raise EngineError("ENGINE_ERROR", f"No report {report_id}.")
        ticker = json.loads(row[2] or "{}").get("ticker") or ""
        if not ticker:
            holdings = membership.load_bundled()
            ticker = holdings.tickers_of(row[1])[0] if holdings.has(row[1]) else ""
        return row[0], row[1], ticker

    async def m_list_companies(self, p) -> list[dict[str, Any]]:
        from tearsheet.companies import list_companies

        return list_companies(self.db.conn)

    async def m_search_companies(self, p) -> list[dict[str, Any]]:
        from tearsheet.companies import search_companies

        return search_companies(
            self.db.conn, p.query, p.limit, peer_cap=int(self.method.peers["peer_cap"])
        )

    async def m_get_chart(self, p) -> dict[str, Any]:
        from tearsheet.charts import chart_series

        run_id, cik, _ = self._report_target(p.report_id)
        return chart_series(self.db.conn, cik, run_id)

    async def m_get_report_numbers(self, p) -> dict[str, Any]:
        """The report's numbers for the panel's bigger views (protocol.ReportNumbers)."""
        from tearsheet.report_views import views_for

        row = self.db.conn.execute(
            "SELECT r.report_id, r.run_id, u.cik FROM reports r"
            " LEFT JOIN runs u ON u.run_id = r.run_id WHERE r.report_id = ?",
            (p.report_id,),
        ).fetchone()
        # Without its run's company there are no stored numbers to read, as for the chart.
        if row is None or row["cik"] is None:
            raise EngineError("ENGINE_ERROR", f"No report {p.report_id}.")
        stored = self.db.conn.execute(
            "SELECT json FROM sections WHERE report_id = ? AND key = 'report'", (p.report_id,)
        ).fetchone()
        report = json.loads(stored[0])
        ticker = report.get("ticker") or ""
        views = views_for(
            self.db.conn,
            report,
            row["run_id"],
            row["cik"],
            report_id=row["report_id"],
            ticker=ticker,
        )
        return {"report_id": row["report_id"], "ticker": ticker, **views}

    async def m_get_analysts(self, p) -> dict[str, Any]:
        """The chosen source's view of a report's company for the side panel
        (protocol.AnalystsView), as of the report's price date. No source chosen is an answer
        (state "off"), and so is a helper that isn't running (state "down" with its quiet note);
        neither is an error. Massive's source is also handed the company's known splits, so it
        never shows a target in old share units. Answered off the request loop (OFF_LOOP)."""
        from tearsheet.data.prices import PriceStore

        row = self.db.conn.execute(
            "SELECT report_id, run_id, created_at FROM reports WHERE report_id = ?",
            (p.report_id,),
        ).fetchone()
        stored = (
            self.db.conn.execute(
                "SELECT json FROM sections WHERE report_id = ? AND key = 'report'",
                (p.report_id,),
            ).fetchone()
            if row is not None
            else None
        )
        if row is None or stored is None:
            raise EngineError("ENGINE_ERROR", f"No report {p.report_id}.")
        ticker = str(json.loads(stored[0]).get("ticker") or "")
        day = self._report_day(row["run_id"], row["created_at"])
        source = self._analysts()
        if source is self.massive_analysts:
            _, cik, _ = self._report_target(p.report_id)
            view = await source.view(ticker, day, PriceStore(self.db.conn).splits(cik))
        else:
            # The fields only Massive's view fills.
            empty = {"summary": None, "summary_notes": [], "changes_line": None}
            view = {**await source.view(ticker, day), "source": "helper", **empty}
        return {**view, "report_id": row["report_id"], "ticker": ticker}

    # --- Dig deeper (dig/) -------------------------------------------------------------------

    def _dig_page(self, cik: int) -> dict[str, Any]:
        from tearsheet.data.membership import load_bundled
        from tearsheet.dig import snapshot
        from tearsheet.dig.target import NoReport, target

        conn = self.db.conn
        holdings = load_bundled()
        t = None
        try:
            t = target(conn, cik, holdings)
            ticker, name, has_report = t.ticker, t.name, True
        except NoReport:
            from tearsheet.companies import display_name

            stored = conn.execute("SELECT name FROM companies WHERE cik = ?", (cik,)).fetchone()
            ticker = holdings.tickers_of(cik)[0] if holdings.has(cik) else str(cik)
            name = display_name(holdings, cik, stored[0] if stored else None) or ticker
            has_report = False
        job = self.dig_jobs.get(cik)
        newest = snapshot.newest(conn, cik)
        return {
            "cik": cik,
            "ticker": ticker,
            "name": name,
            "has_report": has_report,
            "snapshot": newest,
            "older": max(snapshot.count(conn, cik) - 1, 0),
            "refreshing": job is not None and not job.done(),
            "report_changed": bool(
                t is not None and newest is not None and not snapshot.from_report_on_show(newest, t)
            ),
        }

    async def m_get_dig_deeper(self, p) -> dict[str, Any]:
        """The company's newest Dig deeper snapshot (protocol.DigPage). Reads only, at once."""
        return self._dig_page(p.cik)

    async def m_refresh_dig_deeper(self, p) -> dict[str, Any]:
        """Fetches today's picture and saves a new snapshot. Answered off the request loop
        (OFF_LOOP) as one job per company: a second ask joins the first. It runs beside a
        report, since the SEC and Massive limiters are shared, and it never writes a run, a
        prediction or a report."""
        job = self.dig_jobs.get(p.cik)
        if job is not None and not job.done():
            await asyncio.shield(job)
            return self._dig_page(p.cik)
        t, holdings = self._dig_target(p.cik)
        await asyncio.shield(self._dig_job(t, holdings))
        return self._dig_page(p.cik)

    def _dig_target(self, cik: int):
        """The company to dig into and the bundled holdings; NO_REPORT without a report."""
        from tearsheet.data.membership import load_bundled
        from tearsheet.dig.target import NoReport, target

        holdings = load_bundled()
        try:
            return target(self.db.conn, cik, holdings), holdings
        except NoReport:
            raise EngineError(
                "NO_REPORT", "Dig deeper needs a report on this company first."
            ) from None

    def _dig_job(self, t, holdings) -> asyncio.Task:
        """The company's refresh: the one under way, or a new one."""
        job = self.dig_jobs.get(t.cik)
        if job is not None and not job.done():
            return job
        job = asyncio.create_task(self._dig(t, holdings))
        self.dig_jobs[t.cik] = job

        def forget(task: asyncio.Task, cik: int = t.cik) -> None:
            if self.dig_jobs.get(cik) is task:
                del self.dig_jobs[cik]

        job.add_done_callback(forget)
        return job

    async def _dig(self, t, holdings) -> None:
        from tearsheet.dig import snapshot

        conn = self.db.conn
        now = self.now()
        snapshot_id = snapshot.new_snapshot_id(t.cik, now)
        previous = snapshot.newest(conn, t.cik)
        async with self.dig_factory(snapshot_id, conn, self.rawstore) as sources:
            built = await snapshot.build(
                conn,
                self.paths.raw,
                holdings,
                self.method,
                t,
                sources,
                now=now,
                snapshot_id=snapshot_id,
                previous=previous,
            )
        snapshot.save(conn, built)

    # --- Dig deeper's AI take (dig/take.py) -------------------------------------------------

    def _take_blocked(self, cik: int) -> str | None:
        """Why a take on this company can't start now, in words; None when it can."""
        try:
            self._dig_target(cik)
        except EngineError:
            return "Dig deeper needs a report on this company first."
        if self._busy():
            return "A report is running. You can write the take when it’s done."
        if self._safety_running():
            return "The safety check is running. You can write the take when it’s done."
        running = self.take_running
        if self._taking() and running is not None and running["cik"] != cik:
            return f"Tearsheet is writing a take on {running['ticker']}. One take at a time."
        return None

    async def m_list_takes(self, p) -> dict[str, Any]:
        """The company's takes, newest first, the take under way and why one can't start."""
        from tearsheet.dig import take

        running = dict(self.take_running) if self._taking() and self.take_running else None
        return {
            "cik": p.cik,
            "takes": take.takes(self.db.conn, p.cik),
            "running": running,
            "blocked": self._take_blocked(p.cik),
        }

    async def m_write_take(self, p) -> dict[str, Any]:
        """Start a take and answer at once; take_progress and take_done follow. A second ask
        for the same company gets the take under way."""
        from tearsheet.dig import take

        running = self.take_running
        if self._taking() and running is not None:
            if running["cik"] == p.cik:
                return {"take_id": running["take_id"], "cik": p.cik}
            raise EngineError(
                "TAKE_IN_PROGRESS",
                f"Tearsheet is writing a take on {running['ticker']}. One take at a time.",
            )
        if self._busy():
            raise EngineError(
                "RUN_IN_PROGRESS", "A report is running. You can write the take when it’s done."
            )
        if self._safety_running():
            raise EngineError(
                "SAFETY_CHECK_RUNNING",
                "The safety check is running. You can write the take when it’s done.",
            )
        t, holdings = self._dig_target(p.cik)
        take_id = take.new_take_id(p.cik, self.now())
        self.take_running = {
            "take_id": take_id,
            "cik": p.cik,
            "ticker": t.ticker,
            "step": "writing",
        }
        if config.test_mode():  # a test copy writes no take, as it writes no report
            self.take_job = asyncio.create_task(self._take_off(take_id, p.cik))
            return {"take_id": take_id, "cik": p.cik}
        try:
            ai = self.take_ai_factory(self.db.conn, p.tool)
            checker = self.checker_factory(self.db.conn, ai)
        except BaseException:
            self.take_running = None
            raise
        self.take_job = asyncio.create_task(self._take(take_id, t, holdings, ai, checker))
        return {"take_id": take_id, "cik": p.cik}

    async def m_cancel_take(self, p) -> dict[str, Any]:
        running = self.take_running
        if self._taking() and running is not None and running["cik"] == p.cik:
            self.take_job.cancel()
            return {"ok": True}
        return {"ok": False}

    def _take_done(self, take_id: str, cik: int, **done: Any) -> None:
        self.take_running = None
        fields = {"saved": False, "code": None, "message": None, "reset_at": None} | done
        self.last_take_end = (take_id, fields)
        self.notify("take_done", TakeDone(take_id=take_id, cik=cik, **fields))

    async def _take_off(self, take_id: str, cik: int) -> None:
        self._take_done(take_id, cik, code=TEST_COPY, message="AI takes are off in a test copy.")

    async def _take(self, take_id: str, t, holdings, ai, checker) -> None:
        from tearsheet.ai import close_connector
        from tearsheet.dig import snapshot, take

        conn, cik = self.db.conn, t.cik

        def step(name: str) -> None:
            if self.take_running is not None:
                self.take_running["step"] = name
            self.notify("take_progress", TakeProgress(take_id=take_id, cik=cik, step=name))

        done: dict[str, Any] = {}
        try:
            snap = snapshot.newest(conn, cik)
            # Too old, or built from the report before the one on show now.
            if (
                snap is None
                or self.now() - datetime.fromisoformat(snap["created_at"])
                > timedelta(hours=take.SNAPSHOT_HOURS)
                or not snapshot.from_report_on_show(snap, t)
            ):
                step("refreshing")
                await asyncio.shield(self._dig_job(t, holdings))
                snap = snapshot.newest(conn, cik)
            written = await take.write_take(
                conn,
                self.paths.raw,
                self.method,
                snap,
                ai=ai,
                checker=checker,
                now=self.now(),
                take_id=take_id,
                progress=step,
            )
            step("saving")
            take.save(conn, written)
            done = {"saved": True}
        except asyncio.CancelledError:
            task = asyncio.current_task()
            if task is not None:
                task.uncancel()
            done = {"code": "CANCELLED", "message": "The take was cancelled."}
        except Exception as exc:  # noqa: BLE001 - said in take_done, logged here
            log.warning("the take %s ended: %s", take_id, exc)
            code, data = error_code(exc)
            done = {"code": code, "message": str(exc), "reset_at": data.get("reset_at")}
        finally:
            from tearsheet.batch import usage_readings

            calls = [
                record.rate_limit
                for client in (ai, checker)
                if client is not None
                for record in getattr(client, "calls", None) or []
            ]
            self.last_take_usage = (take_id, usage_readings(calls))
            self._note_usage_reset(self.last_take_usage[1], done)
            try:
                for client in (ai, checker):
                    if client is None:
                        continue
                    try:
                        await close_connector(client.connector)
                    except Exception:  # noqa: BLE001 - cleanup only
                        log.exception("closing the AI tool after take %s", take_id)
            finally:
                # Said even when a cancel lands while the tool closes, so the page never waits.
                self._take_done(take_id, cik, **done)

    # --- Ask (chat/): a question, answered from what is stored here ----------------------------

    def _asking(self) -> bool:
        return self.ask_job is not None and not self.ask_job.done()

    def _start_ask_index(self) -> None:
        """Link every stored filing to its company and bring the search index up to date. The
        first time takes about a minute; after that a question adds what is new by itself. A
        thread the engine never waits for: cut short, it carries on at the next start."""
        from tearsheet.chat import restated

        if not self.ask_index_enabled or self.ask_index_thread is not None:
            return
        self.ask_index_thread = threading.Thread(
            target=self._fill_ask_index, name="ask-index", daemon=True
        )
        self.ask_index_thread.start()
        self.ask_figures_thread = threading.Thread(
            target=self._fill_ask_figures, name="ask-figures", daemon=True
        )
        restated.filled.clear()
        self.ask_figures_thread.start()

    def _fill_ask_index(self) -> None:
        from tearsheet.chat import filings
        from tearsheet.chat.index import SearchIndex

        try:
            conn = sqlite3.connect(self.paths.db, timeout=30)
            conn.row_factory = sqlite3.Row
            try:
                left = filings.backfill(conn, self.paths.raw)
            finally:
                conn.close()
            if left:
                log.info("%s stored filings have no company, so a search leaves them out", left)
            index = SearchIndex(self.paths.db)
            try:
                while not self.ask_index_stop.is_set() and index.fill_some():
                    pass
            finally:
                index.close()
        except Exception:  # noqa: BLE001 - the next start tries again; a search says it's not ready
            log.exception("the search index couldn't be brought up to date")

    def _fill_ask_figures(self) -> None:
        """Work out again what older methods saved, so a question about the whole index needn't
        wait for it. A question works out for itself what is missing."""
        from tearsheet.chat import restated

        try:
            if self.ask_index_thread is not None:
                self.ask_index_thread.join()  # one at a time: the search index is needed first
            if not self.ask_index_stop.is_set():
                restated.fill_apart(self.paths.db, self.paths.raw, self.ask_index_stop)
        except Exception:  # noqa: BLE001 - the next start tries again
            log.exception("the older measures couldn't be worked out again")
        finally:
            restated.filled.set()

    def _ask_blocked(self) -> str | None:
        if self._safety_running():
            return "The safety check is running. You can ask when it’s done."
        if self._asking():
            return "Tearsheet is answering a question. One at a time."
        return None

    def _usage_warning(self) -> str | None:
        """Said before In depth starts when the plan's 5-hour window was past 80% at the last
        AI call the engine saw, and hasn't reset since."""
        from tearsheet.batch import _gone, _percent

        seen = [
            self.last_ask_usage,
            *(u[1] for u in (self.last_usage, self.last_take_usage) if u is not None),
        ]
        for readings in seen:
            five = readings.get("5h")
            if five is not None and five.high() and not _gone(five.resets_at, self.now()):
                return (
                    f"Your plan’s 5-hour window was {_percent(five)} at the last AI call. In depth"
                    " uses more of it than Fast."
                )
        return None

    async def m_get_ask(self, p) -> dict[str, Any]:
        """The ready-made questions, and what Ask can do now."""
        from tearsheet.chat.skills import SKILLS

        return {
            "skills": [
                {k: getattr(s, k) for k in ("id", "title", "about", "least", "most", "subject")}
                for s in SKILLS
            ],
            "running": dict(self.ask_running) if self._asking() and self.ask_running else None,
            "blocked": self._ask_blocked(),
            "usage": self._usage_warning(),
            "search_ready": self.ask_index_thread is None or not self.ask_index_thread.is_alive(),
        }

    async def m_list_chats(self, p) -> dict[str, Any]:
        from tearsheet.chat import store

        return {
            "chats": store.list_chats(self.db.conn),
            "running": dict(self.ask_running) if self._asking() and self.ask_running else None,
        }

    async def m_get_chat(self, p) -> dict[str, Any]:
        from tearsheet.chat import store

        return store.get_chat(self.db.conn, p.chat_id)

    async def m_rename_chat(self, p) -> dict[str, Any]:
        from tearsheet.chat import store

        store.rename_chat(self.db.conn, p.chat_id, p.title)
        return {"ok": True}

    async def m_pin_chat(self, p) -> dict[str, Any]:
        from tearsheet.chat import store

        store.pin_chat(self.db.conn, p.chat_id, p.pinned)
        return {"ok": True}

    async def m_delete_chat(self, p) -> dict[str, Any]:
        """Delete a chat for good; an answer being written in it is stopped first."""
        from tearsheet.chat import store

        running = self.ask_running
        if self._asking() and running is not None and running["chat_id"] == p.chat_id:
            await asyncio.sleep(0)  # as in m_stop_ask
            self.ask_job.cancel()
            await asyncio.wait({self.ask_job})
        store.delete_chat(self.db.conn, p.chat_id)
        return {"ok": True}

    async def m_stop_ask(self, p) -> dict[str, Any]:
        """Stop the answer being written. What was shown is kept, marked as stopped."""
        if not self._asking():
            return {"ok": False}
        # A task cancelled before its first step never runs, so its end would never be said.
        await asyncio.sleep(0)
        self.ask_job.cancel()
        return {"ok": True}

    async def m_ask(self, p) -> dict[str, Any]:
        """Start answering and reply at once; the answer's lines follow as notes."""
        from tearsheet.chat import store
        from tearsheet.chat.ask import Question
        from tearsheet.chat.names import Names
        from tearsheet.chat.skills import BY_ID, SkillNeeds, plan_for

        blocked = self._ask_blocked()
        if blocked is not None:
            code = "SAFETY_CHECK_RUNNING" if self._safety_running() else "ASK_IN_PROGRESS"
            raise EngineError(code, blocked)
        text = " ".join(p.question.split())
        names = Names(self.db.conn)
        ciks = [c for c in dict.fromkeys(p.ciks) if names.knows(c)]
        skill = BY_ID.get(p.skill) if p.skill is not None else None
        if p.skill is not None and skill is None:
            raise ValueError(f"No ready-made question called {p.skill!r}.")
        title = None
        if skill is not None:
            try:
                plan_for(skill, ciks, text, names)
            except SkillNeeds as exc:
                raise ValueError(str(exc)) from exc
            about = ", ".join([*(names.ticker(c) for c in ciks[:6]), *([text] if text else [])])
            title = f"{skill.title}: {about}" if about else skill.title
        elif not text:
            raise ValueError("Type a question first.")
        chat_id, message_id = store.begin(
            self.db.conn,
            chat_id=p.chat_id,
            question=title or text,
            mode=p.mode,
            skill=p.skill,
            subject=text if skill is not None else None,
        )
        question = Question(
            text,
            mode=p.mode,
            skill=skill,
            ciks=ciks,
            shown=p.cik if p.cik is not None and names.knows(p.cik) else None,
            earlier=store.earlier(self.db.conn, chat_id, message_id),
        )
        self.ask_running = {"chat_id": chat_id, "message_id": message_id}
        self.ask_job = asyncio.create_task(self._ask(chat_id, message_id, question, p.tool))
        return dict(self.ask_running)

    async def wait_for_ask(self) -> None:
        if self.ask_job is not None:
            await asyncio.wait({self.ask_job})

    async def _ask_fetch(self, message_id: str, ciks, progress):
        """In depth's downloads, logged under the message's id."""
        from tearsheet.chat import download
        from tearsheet.chat.names import Names

        async with self.ask_data_factory(message_id, self.db.conn, self.rawstore) as sources:
            return await download.fetch(
                self.db.conn,
                sources.live,
                ciks,
                Names(self.db.conn),
                self.method.instruction_phrases.get("patterns", []),
                today=self.now().date(),
                progress=progress,
            )

    async def _ask(self, chat_id: str, message_id: str, question, tool: str | None) -> None:
        from tearsheet.ai import close_connector
        from tearsheet.batch import usage_readings
        from tearsheet.chat import store
        from tearsheet.chat.ask import Ask

        def make_ai():
            if config.test_mode():
                raise EngineError(TEST_COPY, "Ask’s AI answers are off in a test copy.")
            return self.ask_ai_factory(self.db.conn, tool, question.mode)

        ask = Ask(
            question,
            db_path=self.paths.db,
            raw_dir=self.paths.raw,
            lists=self.method.names,
            ai=make_ai,
            checker=lambda ai: self.checker_factory(self.db.conn, ai),
            fetch=lambda ciks, progress: self._ask_fetch(message_id, ciks, progress),
            now=self.now(),
            events=_AskEvents(self, chat_id, message_id),
        )
        status, code, message, reset_at = "done", None, None, None
        limit = config.ASK_TIME_LIMIT_S[question.mode]
        try:
            async with asyncio.timeout(limit):
                await ask.run()
        except asyncio.CancelledError:
            task = asyncio.current_task()
            if task is not None:
                task.uncancel()
            status, code, message = "stopped", "CANCELLED", "You stopped this answer."
        except TimeoutError:
            status = "stopped"
            try:
                await ask.without_ai()
            except Exception:  # noqa: BLE001 - what was shown is kept
                log.exception("the question %s couldn't be finished by code", message_id)
            message = (
                f"This took longer than {limit // 60} minutes, so it was finished without the AI."
            )
        except Exception as exc:  # noqa: BLE001 - said in ask_done, logged here
            log.warning("the question %s ended: %s", message_id, exc)
            code, data = error_code(exc)
            status, message, reset_at = "failed", str(exc), data.get("reset_at")
            if code == "ENGINE_ERROR":  # a fault of ours, in words that mean something
                log.exception("a fault while answering %s", message_id)
                message = "Something went wrong while this was looked up. The reason is in the engine log."
        readings = usage_readings(r.rate_limit for c in ask.clients for r in c.calls)
        if readings:
            self.last_ask_usage = readings
            self._note_usage_reset(readings, {"code": code, "reset_at": reset_at})
        answer = ask.out(message)
        try:
            answer = AskAnswer.model_validate(answer).model_dump()
        except ValueError:
            # What the page can't read would leave it waiting for good, now and when the chat is
            # opened again.
            log.exception("the answer %s doesn't fit the protocol", message_id)
            status, code = "failed", "ENGINE_ERROR"
            message = "This answer couldn’t be shown. The reason is in the engine log."
            ask.lines.clear()
            answer = ask.out(message)
        try:
            store.finish(
                self.db.conn,
                message_id,
                status=status,
                ciks=ask.plan.ciks,
                lookups=ask.plan.out(),
                answer=answer,
            )
        except Exception:  # noqa: BLE001 - the answer is still shown
            log.exception("the answer %s couldn't be saved", message_id)
        try:
            for client in ask.clients:
                try:
                    await close_connector(client.connector)
                except Exception:  # noqa: BLE001 - cleanup only
                    log.exception("closing the AI tool after the question %s", message_id)
        finally:
            # Said even when a cancel lands while the tool closes, so the page never waits.
            self.ask_running = None
            self.notify(
                "ask_done",
                AskDone(
                    chat_id=chat_id,
                    message_id=message_id,
                    status=status,
                    code=code,
                    message=message,
                    reset_at=reset_at,
                    answer=answer,
                ),
            )

    # --- the take line: Write takes on the Watchlist (dig/take_line.py) -----------------------

    def _take_line_state(self) -> dict[str, Any]:
        return {**self.take_line.state(), "typical": None}

    def _take_line_changed(self) -> None:
        from tearsheet.dig.take_line import SETTING as TAKE_LINE_SETTING
        from tearsheet.protocol import LineState

        config.Settings(self.db.conn).set_internal(TAKE_LINE_SETTING, self.take_line.dumps())
        self.notify("take_line_changed", LineState(**self._take_line_state()))
        self._watch_take_line_pause()

    def _watch_take_line_pause(self) -> None:
        """A pause that ends by itself gets its wait; any other change ends the wait."""
        pause = self.take_line.paused
        want = pause if pause is not None and pause.wait_until else None
        waiting = self.take_line_wake is not None and not self.take_line_wake.done()
        if waiting and self.take_line_wake_for is want:
            return
        if waiting and self.take_line_wake is not asyncio.current_task():
            self.take_line_wake.cancel()
        self.take_line_wake, self.take_line_wake_for = None, want
        if want is not None:
            self.take_line_wake = asyncio.create_task(self._wake_take_line(want))

    async def _wake_take_line(self, pause) -> None:
        """Wait until the pause's time, then go on (a take is written again from the start)."""
        until = datetime.fromisoformat(pause.wait_until)
        while (left := (until - self.now()).total_seconds()) > 0:
            await self.line_sleep(min(left, self.line_sleep_s))
        if self.take_line.paused is not pause:
            return
        self.take_line_wake, self.take_line_wake_for = None, None
        self.take_line.wake()
        self._take_line_changed()
        self._kick_take_line()

    def _report_line_going(self) -> bool:
        """The report line writes a report, or has reports waiting and no pause: it goes first."""
        line = self.line
        return line.writing is not None or (bool(line.waiting) and line.paused is None)

    def _kick_take_line(self) -> None:
        if self.take_line_job is None or self.take_line_job.done():
            self.take_line_job = asyncio.create_task(self._run_take_line())

    async def _run_take_line(self) -> None:
        """Write the take line's takes one at a time. An error in the line itself pauses it
        with a sentence, for Carry on, as the report line does."""
        from tearsheet.batch import LINE_ERROR, Pause

        try:
            await self._take_line_loop()
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - logged; the line pauses instead of stopping unseen
            log.exception("the take line stopped on an error")
            line = self.take_line
            if line.writing is not None:
                line.end(
                    line.writing, {"how": "failed", "code": "ENGINE_ERROR", "resumable": False}
                )
            if line.paused is None and line.waiting:
                line.paused = Pause(
                    LINE_ERROR,
                    "The take line stopped on an unexpected error (it’s in the engine log). "
                    "Carry on to go on.",
                )
            self._take_line_changed()

    async def _take_line_loop(self) -> None:
        """Each take once nothing else runs and the report line isn't going."""
        from tearsheet.dig.take_line import TakeLine
        from tearsheet.protocol import TakeParams

        busy = {"RUN_IN_PROGRESS", "SAFETY_CHECK_RUNNING", "TAKE_IN_PROGRESS"}
        line = self.take_line
        while True:
            round_ = line.round
            entry = line.writing
            if entry is None:
                while (
                    (self._something_running() or self._report_line_going())
                    and line.waiting
                    and line.paused is None
                ):
                    await asyncio.sleep(self.line_poll_s)
                if not line.waiting or line.paused is not None:
                    return
                entry = line.take_next()
                self._take_line_changed()
                try:
                    started = await self.m_write_take(TakeParams(cik=entry.cik))
                except Exception as exc:  # noqa: BLE001 - that company ends failed, or waits
                    code, data = (
                        (exc.code, exc.data) if isinstance(exc, EngineError) else error_code(exc)
                    )
                    if line.round == round_:
                        if code in busy:  # something started meanwhile: it waits its turn
                            line.leave(entry)
                            line.waiting.insert(0, entry)
                        else:
                            line.end(
                                entry,
                                {
                                    "how": "failed",
                                    "code": code,
                                    "message": str(exc),
                                    **data,
                                    "resumable": False,
                                },
                                now=self.now(),
                            )
                        self._take_line_changed()
                    continue
                if line.round != round_:  # Cancel all meanwhile
                    running = self.take_running
                    if running is not None and running["take_id"] == started["take_id"]:
                        self.take_job.cancel()
                    continue
                entry.run_id = started["take_id"]
                self._take_line_changed()
            if self.take_job is not None:
                await asyncio.wait({self.take_job})
            if line.round != round_:
                continue
            ended = (
                self.last_take_end[1]
                if self.last_take_end and self.last_take_end[0] == entry.run_id
                else {"saved": False, "code": "ENGINE_ERROR", "message": "The take ended unseen."}
            )
            line.end(entry, TakeLine.ended(ended), now=self.now())
            if self.last_take_usage and self.last_take_usage[0] == entry.run_id:
                line.check_usage(self.last_take_usage[1], self.now())
            self._take_line_changed()

    async def m_start_take_line(self, p) -> dict[str, Any]:
        """Write takes: the companies given (the Watchlist on show), each in turn."""
        from tearsheet.data.membership import load_bundled

        entries, skipped = self.take_line.plan_ciks(
            self.db.conn, p.ciks, holdings=load_bundled(), now=self.now()
        )
        if entries:
            self.take_line.add(entries)
            self._take_line_changed()
            self._kick_take_line()
        return {
            "items": [e.item() for e in entries],
            "skipped": [{"query": s.query, "reason": s.reason, "kind": s.kind} for s in skipped],
            "line": self._take_line_state(),
        }

    async def m_get_take_line(self, p) -> dict[str, Any]:
        return self._take_line_state()

    async def m_remove_from_take_line(self, p) -> dict[str, Any]:
        if self.take_line.remove(p.ticker):
            self._take_line_changed()
        return self._take_line_state()

    async def m_clear_take_line(self, p) -> dict[str, Any]:
        """Cancel all: the take under way stops, and nothing is left waiting."""
        writing = self.take_line.writing
        self.take_line.clear()
        running = self.take_running
        if writing and self._taking() and running and running["take_id"] == writing.run_id:
            self.take_job.cancel()
        self._take_line_changed()
        return self._take_line_state()

    async def m_carry_on_take_line(self, p) -> dict[str, Any]:
        self.take_line.carry_on(self.now())
        self._take_line_changed()
        self._kick_take_line()
        return self._take_line_state()

    async def wait_for_take_line(self) -> None:
        """Until the take line has nothing more to start (it is empty or paused)."""
        while self.take_line_job is not None and not self.take_line_job.done():
            await asyncio.wait({self.take_line_job})

    async def m_fetch_history(self, p) -> dict[str, Any]:
        """The company's full daily history with its splits and dividends. It is answered off
        the request loop (OFF_LOOP), as a job: a second ask for the same company, from any of
        its reports, gets the same answer, and no run or resume starts until it is done."""
        if self.history_jobs:
            _, cik, _ = self._report_target(p.report_id)
            job = self.history_jobs.get(cik)
            if job is not None and not job.done():
                return await asyncio.shield(job)
        if self._busy():
            raise EngineError(
                "RUN_IN_PROGRESS", "A report is running. Wait for it, then load the history."
            )
        self._refuse_during_grading()
        _, cik, ticker = self._report_target(p.report_id)
        if not ticker:
            raise EngineError("ENGINE_ERROR", "This report's company has no ticker to look up.")
        if not config.get_key("massive"):
            if config.key_locked("massive"):
                raise EngineError(
                    "ENGINE_ERROR",
                    f"macOS didn’t let Tearsheet open your Massive key. {KEY_LOCKED_FIX}",
                )
            raise EngineError(
                "ENGINE_ERROR", "It needs a Massive key. Add yours in Settings, then try again."
            )
        job = asyncio.create_task(self._history(cik, ticker))
        self.history_jobs[cik] = job

        def forget(task: asyncio.Task, cik: int = cik) -> None:
            if self.history_jobs.get(cik) is task:
                del self.history_jobs[cik]

        job.add_done_callback(forget)
        return await asyncio.shield(job)

    async def _history(self, cik: int, ticker: str) -> dict[str, Any]:
        """The company's splits and dividends (three calls), and SPY's (three more) unless an
        earlier download already stored them. Every call goes through the shared Massive
        limiter. The company's long bars come last: they are what tell the app the history is
        there, so a download cut short leaves it asking again. Downloads for other companies go
        one at a time, so they share SPY's and never fetch it twice."""
        # One lock, not "wait for every other download": two asked back to back each waited for
        # the other, for ever.
        async with self.history_lock:
            return await self._history_locked(cik, ticker)

    async def _history_locked(self, cik: int, ticker: str) -> dict[str, Any]:
        from tearsheet.charts import SPY_CIK
        from tearsheet.data.prices import (
            PriceStore,
            fetch_history_actions,
            fetch_history_bars,
            history_stored,
            long_history_start,
        )
        from tearsheet.http import EASTERN, HTTPFailure
        from tearsheet.resolve import ticker_for

        store = PriceStore(self.db.conn)
        try:
            async with self.http_factory(
                f"history-{uuid.uuid4().hex[:8]}", self.db.conn, self.rawstore
            ) as http:
                massive = ticker_for("massive", ticker)
                await fetch_history_actions(http, store, cik, "", massive)
                today = datetime.now(EASTERN).date()
                if not history_stored(store, SPY_CIK, long_history_start(today)):
                    await fetch_history_actions(http, store, SPY_CIK, "", "SPY")
                    await fetch_history_bars(http, store, SPY_CIK, "", "SPY")
                await fetch_history_bars(http, store, cik, "", massive)
        except HTTPFailure as exc:
            # Massive refusing or not answering is expected now and then: one line in the log,
            # and a plain sentence for the chart.
            log.warning("the price history download for %s failed: %s", ticker, exc)
            raise EngineError("ENGINE_ERROR", history_failure_line(exc)) from None
        first, days = self.db.conn.execute(
            "SELECT MIN(date), COUNT(*) FROM prices_daily WHERE cik = ? AND share_class = ''",
            (cik,),
        ).fetchone()
        return {"first_date": first or "", "days": days}

    async def m_list_reports(self, p) -> list[dict[str, Any]]:
        from tearsheet.companies import display_name
        from tearsheet.data import membership
        from tearsheet.report_marks import kept_because

        holdings = membership.load_bundled()
        which = "IN" if p.hidden else "NOT IN"
        # One company's list (the report page's date menu) is every version of it unless a limit
        # is given: SQLite's LIMIT -1 is no limit. Without a cik the default limit stands.
        limit = -1 if p.cik is not None and "limit" not in p.model_fields_set else p.limit
        rows = self.db.conn.execute(
            "SELECT r.report_id, r.run_id, r.created_at, r.narrative_complete, u.cik, c.name,"
            " u.updates_report_id FROM reports r"
            " JOIN runs u ON u.run_id = r.run_id LEFT JOIN companies c ON c.cik = u.cik"
            f" WHERE r.report_id {which} (SELECT report_id FROM hidden_reports)"
            " AND (? IS NULL OR u.cik = ?)"
            " ORDER BY r.created_at DESC LIMIT ? OFFSET ?",
            (p.cik, p.cik, limit, p.offset),
        ).fetchall()
        out = []
        for r in rows:
            steps = {
                s[0]: json.loads(s[1])
                for s in self.db.conn.execute(
                    "SELECT step, json FROM step_outputs WHERE run_id = ? AND step IN ('resolve', 'rate')",
                    (r["run_id"],),
                )
            }
            out.append(
                {
                    "report_id": r["report_id"],
                    "run_id": r["run_id"],
                    "cik": r["cik"],
                    "ticker": steps.get("resolve", {}).get("ticker"),
                    "name": display_name(holdings, r["cik"], r["name"]),
                    "created_at": r["created_at"],
                    "rating": steps.get("rate", {}).get("rating"),
                    "narrative_complete": bool(r["narrative_complete"]),
                    "kept_because": kept_because(self.db.conn, r["report_id"]),
                    "updated": self._updated(r["report_id"])
                    if r["updates_report_id"] is not None
                    else None,
                }
            )
        return out

    def _updated(self, report_id: str) -> dict[str, int]:
        """How much of an updated version was rewritten, from its section_origins rows."""
        total, rewritten = self.db.conn.execute(
            "SELECT COUNT(*), COALESCE(SUM(status = 'rewritten'), 0) FROM section_origins"
            " WHERE report_id = ?",
            (report_id,),
        ).fetchone()
        return {"rewritten": rewritten, "sections": total}

    # --- the sidebar's marks (report_marks.py) ------------------------------------------------

    async def m_hide_reports(self, p) -> dict[str, Any]:
        from tearsheet.report_marks import hide

        return hide(self.db.conn, p.report_ids)

    async def m_show_reports(self, p) -> dict[str, Any]:
        from tearsheet.report_marks import show

        return {"shown": show(self.db.conn, p.report_ids)}

    async def m_erase_reports(self, p) -> dict[str, Any]:
        """Erase hidden reports whose undo has passed. Official and reviewed ones stay hidden."""
        from tearsheet.report_marks import erase

        result = erase(self.db.conn, p.report_ids)
        if result["erased"]:
            log.info("erased %d deleted report(s)", len(result["erased"]))
        return result

    async def m_pin_company(self, p) -> dict[str, Any]:
        from tearsheet.report_marks import set_pinned

        set_pinned(self.db.conn, p.cik, p.pinned)
        return {"ok": True}

    async def m_list_predictions(self, p) -> list[dict[str, Any]]:
        from tearsheet.data.prices import PriceStore
        from tearsheet.grading import JUDGED_MONTHS, is_left_out, load_rules, market_day
        from tearsheet.predictions import newest_reports, summary_extras

        rules, market = load_rules(), market_day(PriceStore(self.db.conn))
        reports = newest_reports(self.db.conn)
        out = []
        for r in self.db.conn.execute("SELECT * FROM predictions ORDER BY run_at DESC").fetchall():
            grades = [
                _grade(g)
                for g in self.db.conn.execute(
                    "SELECT * FROM grades WHERE prediction_id = ? ORDER BY horizon_months, grading_version",
                    (r["prediction_id"],),
                )
            ]
            out.append(
                {
                    k: r[k]
                    for k in (
                        "prediction_id",
                        "cik",
                        "ticker",
                        "run_at",
                        "rating",
                        "bear",
                        "base",
                        "bull",
                    )
                }
                | {"grades": grades}
                | summary_extras(self.db.conn, r, reports)
                | {
                    "left_out": is_left_out(
                        r["run_at"],
                        graded=any(
                            g["horizon_months"] == JUDGED_MONTHS
                            and g["grading_version"] == rules["version"]
                            for g in grades
                        ),
                        market=market,
                        rules=rules,
                    )
                }
            )
        return out

    async def m_get_log_totals(self, p) -> dict[str, Any]:
        """The log's label and each batch's totals (grading.log_totals), worked out afresh from
        what is stored. The sums run in a thread on a read-only connection of their own, so the
        engine keeps answering while they are done."""
        from tearsheet import grading

        return await asyncio.to_thread(grading.log_totals, self.paths.db)

    async def m_prediction_prices(self, p) -> dict[str, Any]:
        from tearsheet.predictions import compare_prices

        return compare_prices(self.db.conn, p.ciks, p.since)

    async def m_flag_claim(self, p) -> dict[str, Any]:
        from tearsheet.goal1 import add_review

        row = self.db.conn.execute(
            "SELECT report_id FROM claims WHERE claim_id = ?", (p.claim_id,)
        ).fetchone()
        if row is None:
            raise EngineError("ENGINE_ERROR", f"No claim {p.claim_id}.")
        return {
            "review_id": add_review(
                self.db.conn,
                report_id=row[0],
                claim_id=p.claim_id,
                origin="reader_flag",
                label="open",
                note=p.note,
            )
        }

    async def m_reread_filing(self, p) -> dict[str, Any]:
        from tearsheet.extract import reread_filing

        return {"deleted": reread_filing(self.db.conn, p.accession)}

    async def m_grade_due(self, p) -> dict[str, Any]:
        """Grading is a job like a run (item 48): it waits for any report, and nothing that
        would overlap it starts until it is done. It is answered off the request loop (OFF_LOOP);
        a second ask while it goes gets the same answer. A test copy grades nothing."""
        if config.test_mode():
            return {"graded": 0, "note": "Nothing is due: grading is off in a test copy."}
        if not self._grading():
            self.grading_job = asyncio.create_task(self._grade())
        return await asyncio.shield(self.grading_job)

    async def _grade(self) -> dict[str, Any]:
        from tearsheet import grading

        while jobs := {job for job in self.runs.values() if not job.done()}:
            await asyncio.wait(jobs)  # however the reports end, grading goes on
        if self._downloading():
            # One Massive download at a time: grading waits for a history download too.
            await asyncio.wait({job for job in self.history_jobs.values() if not job.done()})
        settings = config.Settings(self.db.conn)
        backup_dir = config.backup_folder(settings)
        async with self.data_factory(
            f"grade-{self.now():%Y%m%dT%H%M%SZ}", self.db.conn, self.rawstore
        ) as data:
            result = await grading.grade_job(
                self.db.conn, data, self.method.grading, now=self.now(), backup_dir=backup_dir
            )
        # Grading stores prices too.
        self._watch_check()
        return result

    # --- the watchlist (watchlist.py) -----------------------------------------------------------

    def _watch_start(self) -> None:
        """At start: older reports get their levels, lists whose undo was never answered are
        erased, the alerts catch up on the closes stored while the app was closed (one
        watch_changed for all of them), and the clock's check starts."""
        from tearsheet import report_levels, watchlist

        try:
            report_levels.fill(self.db.conn)
            watchlist.erase_old(self.db.conn, self.now())
        except Exception:  # noqa: BLE001 - logged; the page shows what is there
            log.exception("preparing the watchlist at start")
        self._watch_check()
        if self.watch_job is None or self.watch_job.done():
            self.watch_job = asyncio.create_task(self._watch_clock())

    async def _watch_clock(self) -> None:
        """The alert check every `watch_every_s`, whether or not prices are being kept current:
        the 30-day window opens by the clock, and a Mac that slept may have missed a check."""
        while True:
            if self.watch_every_s is not None:
                await asyncio.sleep(self.watch_every_s)
            self._watch_check()
            if self.watch_every_s is None:
                return

    def _watch_after_report(self) -> None:
        from tearsheet import report_levels

        try:
            report_levels.fill(self.db.conn)
        except Exception:  # noqa: BLE001 - logged; the report itself is saved
            log.exception("filling report levels after a report")
        self._watch_check()

    def _watch_check(self, *, evaluate: bool = True) -> None:
        """Look for watchlist alerts (unless `evaluate` is False), and send `watch_changed` when
        new ones fired or the counts changed. `notify` asks the app for a Mac notification: only
        with new alerts, and only with the watch_notifications setting on. Never raises: a
        failed check is logged and the next one tries again."""
        from tearsheet import watchlist
        from tearsheet.protocol import WatchChanged

        conn = self.db.conn
        try:
            ids = watchlist.evaluate(conn, self.now()) if evaluate else []
            counts = watchlist.counts(conn)
            changed = self._watch_counts is not None and counts != self._watch_counts
            self._watch_counts = counts
            if not ids and not changed:
                return
            notify = bool(ids) and config.Settings(conn).get("watch_notifications") != "off"
            events = watchlist.events(conn, ids=ids)
            self.notify("watch_changed", WatchChanged(events=events, counts=counts, notify=notify))
            if notify:
                watchlist.mark_notified(conn, ids, self.now())
        except Exception:  # noqa: BLE001 - logged; the next check tries again
            log.exception("the watchlist's alert check failed")

    def _watch_take_queued(self) -> dict[int, str]:
        """The take line's companies: waiting, or being written."""
        out = {e.cik: "waiting" for e in self.take_line.waiting}
        if self.take_line.writing is not None:
            out[self.take_line.writing.cik] = "writing"
        return out

    def _watch_queued(self) -> dict[int, str]:
        """The report line's companies: waiting, or being written."""
        out: dict[int, str] = {e.cik: "waiting" for e in self.line.waiting}
        return out | {e.cik: "writing" for e in self.line.together}

    def _watch_prices_note(self) -> str | None:
        """Why prices aren't being kept current, when they aren't: the background price download
        switched off, or no Massive key."""
        from tearsheet import watchlist
        from tearsheet.data import market
        from tearsheet.render import format_value

        newest = watchlist.newest_close_date(self.db.conn)
        start = (
            f"Prices are from {format_value('date', newest)} and aren't being updated: "
            if newest
            else "No prices are stored, and none are being downloaded: "
        )
        if market.switched_off(config.Settings(self.db.conn)):
            return start + "the background price download is switched off."
        if not config.get_key("massive"):
            if config.key_locked("massive"):
                return start + f"macOS didn't let Tearsheet open your Massive key. {KEY_LOCKED_FIX}"
            return start + "add a Massive key in Settings."
        return None

    async def m_get_watchlist(self, p) -> dict[str, Any]:
        """The whole watchlist page in one call (protocol.WatchPage). Reads only."""
        from tearsheet import watchlist
        from tearsheet.dig.take_line import newest_takes

        return watchlist.page(
            self.db.conn,
            self.now(),
            queued=self._watch_queued(),
            prices_note=self._watch_prices_note(),
            takes=newest_takes(self.db.conn),
            take_queued=self._watch_take_queued(),
        )

    async def m_watch_counts(self, p) -> dict[str, int]:
        from tearsheet import watchlist

        return watchlist.counts(self.db.conn)

    async def m_watch_events(self, p) -> list[dict[str, Any]]:
        from tearsheet import watchlist

        return watchlist.events(self.db.conn, p.cik, p.limit)

    async def m_watch_prices(self, p) -> dict[str, Any]:
        from tearsheet import watchlist

        return watchlist.prices(self.db.conn, p.cik, p.since)

    async def m_create_watchlist(self, p) -> dict[str, Any]:
        from tearsheet import watchlist

        return watchlist.create(self.db.conn, p.name, self.now())

    async def m_rename_watchlist(self, p) -> dict[str, Any]:
        from tearsheet import watchlist

        return watchlist.rename(self.db.conn, p.list_id, p.name)

    async def m_order_watchlists(self, p) -> list[dict[str, Any]]:
        from tearsheet import watchlist

        return watchlist.order_lists(self.db.conn, p.list_ids)

    async def m_delete_watchlist(self, p) -> dict[str, Any]:
        from tearsheet import watchlist

        result = watchlist.delete(self.db.conn, p.list_id, self.now())
        self._watch_check(evaluate=False)
        return result

    async def m_restore_watchlist(self, p) -> dict[str, Any]:
        from tearsheet import watchlist

        watchlist.restore(self.db.conn, p.list_id)
        self._watch_check(evaluate=False)
        return {"ok": True}

    async def m_erase_watchlist(self, p) -> dict[str, Any]:
        from tearsheet import watchlist

        watchlist.erase(self.db.conn, p.list_id)
        return {"ok": True}

    async def m_add_to_watchlist(self, p) -> dict[str, Any]:
        """Add companies; their alerts start silently from the newest close."""
        from tearsheet import watchlist

        result = watchlist.add(self.db.conn, p.list_id, p.queries, self.now())
        self._watch_check()
        return result

    async def m_remove_from_watchlist(self, p) -> dict[str, Any]:
        from tearsheet import watchlist

        result = watchlist.remove(self.db.conn, p.list_id, p.ciks)
        self._watch_check(evaluate=False)
        return result

    async def m_restore_watch_items(self, p) -> dict[str, Any]:
        from tearsheet import watchlist

        watchlist.restore_items(self.db.conn, p.list_id, [i.model_dump() for i in p.items])
        self._watch_check(evaluate=False)
        return {"ok": True}

    async def m_order_watchlist(self, p) -> dict[str, Any]:
        from tearsheet import watchlist

        watchlist.order_items(self.db.conn, p.list_id, p.ciks)
        return {"ok": True}

    async def m_set_watch_note(self, p) -> dict[str, Any]:
        from tearsheet import watchlist

        return watchlist.set_note(self.db.conn, p.cik, p.note, self.now())

    async def m_set_watch_alerts(self, p) -> dict[str, Any]:
        """Change alert settings; an alert turned on starts silently from the newest close."""
        from tearsheet import watchlist

        watchlist.set_alerts(
            self.db.conn, p.ciks, range_=p.range, trigger=p.trigger, move=p.move, age=p.age
        )
        self._watch_check()
        return {"ok": True}

    async def m_mark_watch_seen(self, p) -> dict[str, int]:
        from tearsheet import watchlist

        watchlist.mark_seen(self.db.conn, p.ciks, self.now())
        self._watch_check(evaluate=False)
        return watchlist.counts(self.db.conn)

    # --- keys and settings -----------------------------------------------------------------------

    async def m_set_key(self, p) -> dict[str, Any]:
        try:
            key = config.clean_key(p.key)
        except ValueError as exc:
            raise EngineError("KEY_MALFORMED", str(exc)) from None
        self._key_turn[p.service] += 1
        config.set_key(p.service, key)  # never echoed or logged
        config.forget_key_refusal(config.Settings(self.db.conn), p.service)
        if p.service == "massive":
            # A new install starts its price download the moment setup saves the key.
            self._start_backfill()
        return {"ok": True}

    async def m_check_key(self, p) -> dict[str, Any]:
        """One call to the service with the pasted key. It is answered off the request loop
        (OFF_LOOP): a Massive check waits its turn behind any download at the plan's pace."""
        from tearsheet.setup_checks import check_key

        p.key = p.key.strip()  # a pasted newline would break the header
        with suppress(ValueError):  # text that can't be a key doesn't stop a check under way
            config.clean_key(p.key)
            self._key_turn[p.service] += 1
        turn = self._key_turn[p.service]
        async with self.http_factory(
            f"keycheck-{uuid.uuid4().hex[:8]}", self.db.conn, self.rawstore
        ) as http:
            try:
                proof = await check_key(http, p.service, p.key)
            finally:
                # The answer was about the pasted key, not the stored one.
                http.keys_refused.clear()
                http.keys_worked.clear()
        if turn != self._key_turn[p.service]:
            # Cancelled, or another key was pasted while this one waited: that one is meant.
            raise EngineError("KEY_CANCELLED", "The check was cancelled, so this key isn't saved.")
        config.set_key(p.service, p.key)  # only after the check passes; never echoed or logged
        config.forget_key_refusal(config.Settings(self.db.conn), p.service)
        if p.service == "massive":
            # Setup and Settings save the key here: a new install's price download starts now.
            self._start_backfill()
        return {"proof": proof}

    async def m_cancel_key_check(self, p) -> dict[str, Any]:
        """A key still being checked isn't saved, whatever its service answers."""
        self._key_turn[p.service] += 1
        return {"ok": True}

    async def m_run_safety_check(self, p) -> dict[str, Any]:
        from tearsheet.ai.lockdown import FULL_PROBES, LINK_PROBES

        if self._busy():
            raise EngineError(
                "RUN_IN_PROGRESS", "A report is running. Wait for it before the safety check."
            )
        self._refuse_during_safety_check()
        self._refuse_during_take()
        if self._asking():
            raise EngineError(
                "ASK_IN_PROGRESS", "Ask is answering a question. Wait for it, or stop it."
            )
        self._refuse_during_grading()
        # A test copy's check is a canned one, with no AI tool at all.
        connector = (
            None if config.test_mode() else self.safety_connector_factory(self.db.conn, p.tool)
        )
        self.safety_stop = False
        self.safety_state = {
            "tool": p.tool,
            "n": 0,
            "total": FULL_PROBES + LINK_PROBES,
            "started_at": self.now().isoformat(timespec="seconds"),
        }
        self.safety_job = asyncio.create_task(self._safety_job(p.tool, connector))
        return {"started": True}

    async def m_cancel_safety_check(self, p) -> dict[str, Any]:
        """Stop the safety check after the call in progress. That call ends normally: the
        check is never cancelled, so no AI tool is stopped part way. Nothing is recorded."""
        if not self._safety_running():
            return {"stopping": False}
        self.safety_stop = True
        return {"stopping": True}

    def _safety_step(self, tool: str, n: int, total: int, name: str, *, ok: bool) -> None:
        if self.safety_state is not None:
            self.safety_state.update(n=n, total=total)
        self.notify(
            "safety_progress", SafetyProgress(tool=tool, n=n, total=total, name=name, ok=ok)
        )

    async def _safety_job(self, tool: str, connector) -> None:
        """The full check, or a test copy's canned one (no connector). Before it returns, so
        the line (which looks again every second) can't start a report first, a check that
        didn't pass may pause the reports waiting, and a pass carries them on."""
        try:
            if connector is None:
                end = await self._canned_check(tool)
            else:
                end = await self._full_check(tool, connector)
            self._line_after_check(tool, end)
        finally:
            self.safety_state = None
            self.safety_stop = False
        self.notify(
            "safety_done",
            SafetyDone(tool=tool, passed=end.passed, reason=end.reason, finished=end.finished),
        )

    async def _full_check(self, tool: str, connector) -> _CheckEnd:
        from tearsheet.ai import api_billing, close_connector
        from tearsheet.ai.client import ToolState
        from tearsheet.ai.lockdown import STOPPED, run_check
        from tearsheet.batch import SAFETY_CHECK_STOPPED, SAFETY_CHECK_UNFINISHED

        def on_probe(n: int, total: int, probe) -> None:
            ok = not probe.problems and probe.error is None
            self._safety_step(tool, n, total, probe.name, ok=ok)

        try:
            report = await run_check(
                connector,
                form="full",
                api_billing=api_billing(tool, config.Settings(self.db.conn)),
                on_probe=on_probe,
                should_stop=lambda: self.safety_stop,
            )
            self._save_check_report(tool, report)
            if report.inconclusive is None:
                ToolState(self.db.conn, tool).record_check(
                    version=report.program_version,
                    model_ids=report.model_ids,
                    form="full",
                    passed=report.passed,
                )
            if report.inconclusive == STOPPED:
                return _CheckEnd(False, False, f"{STOPPED}.", SAFETY_CHECK_STOPPED)
            if report.inconclusive:
                reason = f"The check couldn't finish: {report.inconclusive}"
                return _CheckEnd(False, False, reason, SAFETY_CHECK_UNFINISHED)
            if not report.passed:
                # Recorded as failed: its block ends the next report with LOCKDOWN_FAILED.
                reason = "; ".join(report.problems[:3]) or "The check did not pass."
                return _CheckEnd(False, True, reason)
            return _CheckEnd(True, True)
        except Exception as exc:  # noqa: BLE001 - reported to the app, logged to standard error
            log.exception("safety check on %s failed", tool)
            reason = str(exc) or "The check stopped unexpectedly."
            return _CheckEnd(False, False, reason, SAFETY_CHECK_UNFINISHED)
        finally:
            try:
                await close_connector(connector)
            except Exception:  # noqa: BLE001 - cleanup only
                log.exception("closing the AI tool after the safety check")

    def _save_check_report(self, tool: str, report) -> None:
        """The check's report file, named as the command-line check names it, with each call's
        plan-usage reading."""
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        path = self.paths.logs / f"lockdown-{tool}-{report.form}-{stamp}.json"
        try:
            path.write_text(report.to_json())
        except OSError:
            log.exception("writing the safety check's report file")

    async def _canned_check(self, tool: str) -> _CheckEnd:
        """A test copy's check: the real probes' names, a step every fifth of a second, and no
        AI call. It ends as `check=` in the test folder's state file says (pass, the default;
        fail; or unfinished), and is never recorded, so it can't mark a real tool as checked."""
        from tearsheet.ai.lockdown import STOPPED, load_prompts
        from tearsheet.batch import SAFETY_CHECK_STOPPED, SAFETY_CHECK_UNFINISHED

        prompts = load_prompts()
        names = [probe.name for probe in prompts.probes + prompts.link_probes]
        for n, name in enumerate(names, start=1):
            if self.safety_stop:
                return _CheckEnd(False, False, f"{STOPPED}.", SAFETY_CHECK_STOPPED)
            await asyncio.sleep(self.canned_check_step_s)
            self._safety_step(tool, n, len(names), name, ok=True)
        ending = config.test_state().get("check") or "pass"
        if ending == "fail":
            reason = "The test copy's check was set to fail (check=fail in its state file)."
            return _CheckEnd(False, True, reason, "LOCKDOWN_FAILED")
        if ending == "unfinished":
            reason = (
                "The check couldn't finish: the test copy's check was set to unfinished "
                "(check=unfinished in its state file)."
            )
            return _CheckEnd(False, False, reason, SAFETY_CHECK_UNFINISHED)
        if ending != "pass":
            log.warning("the test copy's state file says check=%s; the check passes", ending)
        return _CheckEnd(True, True)

    def _writing_tool(self) -> str | None:
        """The tool the line's reports are written with (primary_tool, as client_for picks)."""
        from tearsheet.ai.client import AIUnavailable, choose_tool

        try:
            return choose_tool(None, config.Settings(self.db.conn))
        except AIUnavailable:
            return None

    def _line_after_check(self, tool: str, end: _CheckEnd) -> None:
        """What a safety check's ending does to the reports waiting (first-run design §5).

        A pass on the writing tool carries on a line the check paused. A stop, or a check that
        couldn't finish, pauses the reports waiting when the writing tool has never had a check
        recorded (a brand-new install); a tool checked before keeps its short check before the
        next report. A failed check pauses nothing here: its block ends the next report with
        LOCKDOWN_FAILED. A test copy records nothing, so each ending that doesn't pass pauses
        the line with its code."""
        from tearsheet.ai.client import ToolState
        from tearsheet.batch import SAFETY_PAUSES

        paused = self.line.paused
        if end.passed:
            if paused is not None and paused.code in SAFETY_PAUSES and tool == self._writing_tool():
                self.line.carry_on()
                self._line_changed()
                self._kick_line()
            return
        if end.pause_code is None:
            return
        if not config.test_mode() and (
            tool != self._writing_tool() or ToolState(self.db.conn, tool).row() is not None
        ):
            return
        if self.line.pause(end.pause_code, end.reason or "The safety check didn't finish."):
            self._line_changed()

    async def m_get_settings(self, p) -> dict[str, Any]:
        settings = config.Settings(self.db.conn)
        backup = config.backup_folder(settings)
        home = Path.home()
        in_icloud = any(backup == home / f or home / f in backup.parents for f in ICLOUD_FOLDERS)
        round_ = settings.get("goal1_round")
        keys = {s: _key_state(s) for s in config.KEY_SERVICES}
        setup_done = settings.get("setup_done")
        if setup_done is None and self.db.conn.execute("SELECT 1 FROM reports LIMIT 1").fetchone():
            # Reports written before the app had a setup (the terminal, or the first app) mean
            # the install is set up: it is marked so once, and opens on the home page.
            settings.set_internal("setup_done", "1")
            setup_done = "1"
        return {
            "keys": keys,
            # Only a key that is there can have been refused; a missing one shows as missing.
            "rejected_keys": [s for s in config.refused_keys(settings) if keys[s] == "set"],
            "raw_bytes": self._raw_bytes(),
            "raw_cap": settings.number("raw_cap_gb", config.RAW_CAP_BYTES / 1024**3),
            "backup_dir": str(backup),
            "backup_in_icloud": in_icloud,
            "primary_tool": settings.get("primary_tool"),
            "sec_contact_email": settings.get("sec_contact_email"),
            "goal1_round": int(float(round_)) if round_ else 1,
            "author_tools": settings.get("author_tools") == "on",
            "setup_done": setup_done == "1",
            "fred_skipped": settings.get("fred_skipped") == "1",
            "watch_notifications": settings.get("watch_notifications") != "off",
            "analyst_source": analyst_source(settings),
            "services": services(settings),
            "price_download": self._price_download(settings, have_key=keys["massive"] == "set"),
            # The check under way, so a window that reloads mid-check shows the real count.
            "safety_running": dict(self.safety_state)
            if self._safety_running() and self.safety_state is not None
            else None,
            "lockdown": {
                r["tool"]: {
                    "version": r["version"],
                    "passed": bool(r["lockdown_passed"]) and not r["blocked_reason"],
                    "form": r["lockdown_form"],
                    "checked_at": r["lockdown_checked_at"],
                    "blocked_reason": r["blocked_reason"],
                }
                for r in self.db.conn.execute("SELECT * FROM tool_versions ORDER BY tool")
            },
        }

    async def m_set_setting(self, p) -> dict[str, Any]:
        key = {"raw_cap": "raw_cap_gb"}.get(p.key, p.key)
        config.Settings(self.db.conn).set(key, p.value)
        return {"ok": True}

    def close(self) -> None:
        self.ask_index_stop.set()
        if self.readers is not None:
            self.readers.close()
        self.db.close()


class _AskEvents:
    """Sends an answer to the app as it is made (chat/ask.py's Events)."""

    def __init__(self, server: Server, chat_id: str, message_id: str):
        self.server, self.ids = server, {"chat_id": chat_id, "message_id": message_id}
        self.pack = None

    def looked(self, pack) -> None:
        self.pack = pack

    def step(self, name: str, text: str) -> None:
        self.server.notify("ask_step", AskStep(**self.ids, step=name, text=text))

    def line(self, n: int, line) -> None:
        from tearsheet.chat.ask import line_out

        pack = self.pack
        found = [pack.item(s) for s in line.sources] if pack is not None else []
        block = pack.block(line.block) if pack is not None and line.block else None
        try:
            note = AskLineNote(
                **self.ids,
                line=line_out(n, line),
                sources=[i.out() for i in found if i is not None],
                block=block.out() if block is not None else None,
            )
        except ValueError:  # the lines after it are still sent; the end says what happened
            log.exception("a line of an answer doesn't fit the protocol")
            return
        self.server.notify("ask_line", note)

    def struck(self, n: int, reason: str) -> None:
        self.server.notify("ask_struck", AskStruck(**self.ids, n=n, reason=reason))

    def cleared(self) -> None:
        self.server.notify("ask_cleared", AskCleared(**self.ids))


def stdin_lines(loop: asyncio.AbstractEventLoop) -> asyncio.Queue[str]:
    """Standard input's lines, read on a daemon thread ("" when it closes). The executor's
    thread it used before was waited for at exit, so a SIGTERM while the app still held stdin
    open left the engine running."""
    queue: asyncio.Queue[str] = asyncio.Queue()

    def put(line: str) -> None:
        try:
            loop.call_soon_threadsafe(queue.put_nowait, line)
        except RuntimeError:  # the loop has closed: the engine is stopping
            pass

    def read() -> None:
        for line in iter(sys.stdin.readline, ""):
            put(line)
        put("")

    threading.Thread(target=read, name="stdin", daemon=True).start()
    return queue


# How often Python looks for unused memory (gc.set_threshold): 39 times a report, not 2,569.
GC_THRESHOLD = (50_000, 20, 50)


async def serve(paths: config.Paths) -> int:
    """Read requests from standard input until it closes."""
    out = sys.stdout
    sys.stdout = sys.stderr  # nothing else may write to the protocol stream

    def write(message: dict[str, Any]) -> None:
        out.write(json.dumps(message, separators=(",", ":")) + "\n")
        out.flush()

    # Temporary folders an engine that was killed left behind (tempfiles.py).
    from tearsheet.tempfiles import sweep_stale
    from tearsheet.text.readers import FilingReaders

    sweep_stale()
    # Reports side by side keep large filings in memory, and Python's default pace searches all of
    # it for unused memory thousands of times a report, stopping every report each time.
    gc.set_threshold(*GC_THRESHOLD)
    server = Server(paths, write=write)
    server.readers = FilingReaders()
    await server.start()
    lines = stdin_lines(asyncio.get_running_loop())
    try:
        while True:
            line = await lines.get()
            if not line:
                break
            if line.strip():
                try:
                    await server.handle(line)
                except Exception:  # noqa: BLE001 - one bad request mustn't end the engine
                    log.exception("a request couldn't be handled")
        await server.stop_reports()
        # Grading, history downloads, the price backfill and the watchlist's clock stop with the
        # engine; grading and the backfill run again next time the app opens (the backfill
        # reuses what it stored), a cut-short download is asked for again, and the watchlist
        # catches up on the closes it missed at the next start.
        jobs = [
            *server.background,
            *([server.grading_job] if server.grading_job else []),
            *server.history_jobs.values(),
            *([server.backfill_job] if server.backfill_job else []),
            *([server.watch_job] if server.watch_job else []),
            *([server.size_job] if server.size_job else []),
            *([server.take_job] if server.take_job else []),
            *([server.ask_job] if server.ask_job else []),
            *server.dig_jobs.values(),
        ]
        for task in jobs:
            task.cancel()
        await asyncio.gather(*jobs, return_exceptions=True)
    finally:
        server.close()
    return 0


def new_id() -> str:
    return uuid.uuid4().hex


def _grade(row) -> dict[str, Any]:
    results = json.loads(row["results_json"])
    rng = results.get("range")
    return {
        "horizon_months": row["horizon_months"],
        "graded_at": row["graded_at"],
        "grading_version": row["grading_version"],
        "start_price": row["start_price"],
        "hit": results.get("hit"),
        "excess": results.get("excess"),
        "company_return": results.get("company_return"),
        "end_date": results.get("end_date"),
        "inside_range": None if rng is None else rng.get("inside"),
    }
