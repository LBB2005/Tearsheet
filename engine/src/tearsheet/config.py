"""Settings, paths and keys (design item 3).

Values marked "confirmed in Phase 0" are the believed values. Each has a row in
docs/phase0-results.md, and is changed here once the live test settles it.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import sqlite3
import stat
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import keyring
import keyring.errors

from tearsheet import ENGINE_VERSION
from tearsheet.wording import ANALYSTS_UNTESTED

log = logging.getLogger(__name__)

# --- Paths -------------------------------------------------------------------

DEFAULT_DATA_DIR = Path.home() / "Library" / "Application Support" / "Tearsheet"
DEFAULT_BACKUP_DIR = Path.home() / "Tearsheet Backups"
DATA_DIR_ENV = "TEARSHEET_DATA_DIR"


PRIVATE_FOLDER = 0o700


def make_private(path: Path) -> None:
    """Take everyone else's access to one file or folder away, and change nothing else about it.
    Links and other users' files are left alone, and a disk that has no modes (or refuses) never
    stops the engine."""
    try:
        info = path.lstat()
        if not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode)):
            return
        if info.st_uid == os.getuid() and info.st_mode & 0o077:
            os.chmod(path, info.st_mode & 0o700)
    except OSError as exc:
        log.warning("%s couldn't be made private (%s)", path.name, type(exc).__name__)


@dataclass(frozen=True)
class Paths:
    """Where one data folder keeps its database, raw downloads and logs."""

    data_dir: Path

    @property
    def db(self) -> Path:
        return self.data_dir / "tearsheet.sqlite"

    @property
    def raw(self) -> Path:
        return self.data_dir / "raw"

    @property
    def logs(self) -> Path:
        return self.data_dir / "logs"

    def ensure(self) -> Paths:
        for folder in (self.data_dir, self.raw, self.logs):
            folder.mkdir(parents=True, exist_ok=True, mode=PRIVATE_FOLDER)
        self.make_private()
        return self

    def make_private(self) -> None:
        """Only this user can open the data folder and what it holds (security review, 30 Dec
        2026). It runs at every start, so a folder from before this rule is put right too. The
        folder's own mode is what keeps others out; the files' modes are a second lock. A folder
        kept on another disk through a link is followed, so the real one is private."""
        for folder in (self.data_dir, self.raw, self.logs):
            make_private(folder.resolve())
        for folder in (self.data_dir, self.logs):
            try:
                entries = list(folder.iterdir())
            except OSError:
                continue
            for entry in entries:
                make_private(entry)


def resolve_data_dir(cli_value: str | os.PathLike[str] | None = None) -> Path:
    """`--data-dir`, then `TEARSHEET_DATA_DIR`, then the default folder."""
    chosen = cli_value or os.environ.get(DATA_DIR_ENV)
    return Path(chosen).expanduser() if chosen else DEFAULT_DATA_DIR


# --- Keys (macOS Keychain) ---------------------------------------------------

DEFAULT_KEYCHAIN_SERVICE = "Tearsheet"
# A test copy's own Keychain name (first-run design §6), so the real keys are never seen or
# replaced.
KEYCHAIN_SERVICE_ENV = "TEARSHEET_KEYCHAIN_SERVICE"
KEY_SERVICES = ("massive", "fred", "alphavantage")


def keychain_service() -> str:
    """The Keychain service the keys are kept under: `TEARSHEET_KEYCHAIN_SERVICE` when it is
    set, and `Tearsheet` otherwise."""
    return os.environ.get(KEYCHAIN_SERVICE_ENV) or DEFAULT_KEYCHAIN_SERVICE


def _check_key_service(service: str) -> None:
    if service not in KEY_SERVICES:
        raise ValueError(f"Unknown key '{service}'. Keys are: {', '.join(KEY_SERVICES)}.")


# Keys macOS wouldn't hand over in this engine's run. A key saved by another program (the
# development engine, say) puts a question on screen when this one reads it, and a read the
# question answers no, or a locked Keychain, fails. That key then counts as missing until the
# engine starts again or a key is saved, so the question isn't asked again at every read, and
# the app can say why (key_locked).
_keychain_said_no: set[str] = set()


def get_key(service: str) -> str | None:
    """Read one data key from the Keychain. Keys are never logged or sent to the window."""
    _check_key_service(service)
    if service in _keychain_said_no:
        return None
    _use_the_keychain()
    try:
        return keyring.get_password(keychain_service(), service)
    except keyring.errors.KeyringError as exc:
        _keychain_said_no.add(service)
        log.warning("The Keychain didn't give the %s key: %s", service, exc)
        return None


def key_locked(service: str) -> bool:
    """Whether macOS refused this key in this run (see _keychain_said_no)."""
    return service in _keychain_said_no


class KeyNotSaved(Exception):
    """The Keychain didn't take a key. The message is for the user and never holds the key.
    `old_lost`: there was one before, and it couldn't be put back."""

    def __init__(self, message: str, *, old_lost: bool = False):
        super().__init__(message)
        self.old_lost = old_lost


# The longest thing taken for a key. Real ones are 16 to 40 characters.
KEY_MAX_CHARS = 512
EMPTY_KEYRING = "keyring.backends.null.Keyring"


def clean_key(value: str) -> str:
    """A pasted key without the space around it. Raises ValueError, in words that never repeat
    it, for anything that can't be one: a header or an address can't carry it safely."""
    key = value.strip()
    if not key:
        raise ValueError("Paste your key first.")
    if len(key) > KEY_MAX_CHARS or not all("!" <= c <= "~" for c in key):
        raise ValueError("That doesn't look like a key. Copy the key itself, then paste again.")
    return key


def _use_the_keychain() -> None:
    """Keys go in the macOS Keychain and nowhere else. The keyring library would otherwise follow
    PYTHON_KEYRING_BACKEND or the user's keyringrc.cfg, which can name a plain text file. Two
    others are honoured: a backend already chosen (the tests' own), and the library's empty one,
    which keeps nothing at all, so a hidden test build stays off the real Keychain
    (docs/test-builds.md)."""
    if sys.platform == "darwin" and keyring.core._keyring_backend is None:
        from keyring.backends import macOS, null

        empty = os.environ.get("PYTHON_KEYRING_BACKEND") == EMPTY_KEYRING
        keyring.set_keyring(null.Keyring() if empty else macOS.Keyring())


def set_key(service: str, value: str) -> None:
    """Save one data key in the Keychain. Raises KeyNotSaved when macOS won't take it, with the
    key that was there still in place: the library removes the old one before it adds the new
    one, so a save that fails halfway would lose both."""
    _check_key_service(service)
    value = clean_key(value) if value.strip() else ""  # an empty one clears it
    _use_the_keychain()
    name = keychain_service()
    old = get_key(service)
    try:
        keyring.set_password(name, service, value)
    except keyring.errors.KeyringError as exc:
        log.warning("The Keychain didn't save the %s key (%s)", service, type(exc).__name__)
        # An old key that couldn't be read can't be put back, and macOS may have removed it before
        # it refused the new one, so it is never promised.
        unread = lost = old is None and key_locked(service)
        try:
            if old is not None and keyring.get_password(name, service) != old:
                keyring.set_password(name, service, old)
        except keyring.errors.KeyringError:
            lost = True
        about_old = (
            "Your old key may need to be pasted again too."
            if lost
            else "Your old key is still there."
        )
        raise KeyNotSaved(
            "macOS didn't let Tearsheet save the key in your Keychain. Unlock your Mac's "
            "Keychain and paste it again." + (f" {about_old}" if old is not None or unread else ""),
            old_lost=lost,
        ) from None
    _keychain_said_no.discard(service)


# A stored key its service refused is remembered until a call with it works again or a new key
# is saved, so the app can say the key stopped working.
def _refused_setting(service: str) -> str:
    return f"key_refused_{service}"


def note_key_answers(settings: Settings, *, refused: set[str], worked: set[str]) -> None:
    for service in KEY_SERVICES:
        if service in refused:
            settings.set_internal(_refused_setting(service), "1")
        elif service in worked:
            forget_key_refusal(settings, service)


def forget_key_refusal(settings: Settings, service: str) -> None:
    if settings.get(_refused_setting(service)):
        settings.set_internal(_refused_setting(service), "")


def refused_keys(settings: Settings) -> list[str]:
    return [s for s in KEY_SERVICES if settings.get(_refused_setting(s))]


# --- Run limits (Technical Plan §3, item 8) ----------------------------------

# 60 (was 50): the most a run can need is about 56 (14 filing sections, 2 more parts, 15
# articles, and 4 calls per section with a rewrite in every one), and 5 runs used 35-44.
CALL_BUDGET = 60
# A Dig deeper take: its draft, the skeptic, one rewrite and its re-check, with room for retries.
TAKE_CALL_BUDGET = 8
# One question in Ask (chat/): what to look up and the answer, the lines sent back and the second
# look (chat/again.py), and with the second check, its rewrite and re-check, with room to retry.
ASK_CALL_BUDGET = {"fast": 4, "depth": 9}
ASK_TIME_LIMIT_S = {"fast": 120, "depth": 300}
ASK_RETRY_WAIT_S = 3
# 5 at a time (was 3): the same calls, finishing about a minute sooner per report (7 Nov 2026).
AI_CALLS_IN_PARALLEL = 5
# The line's reports written side by side (batch.py; one at a time until 30 Dec 2026), and the
# AI calls under way in all of them together. One report alone still makes 5 at a time.
REPORTS_IN_PARALLEL = 6
AI_CALLS_IN_PARALLEL_ALL = 20
AI_CALL_TIME_LIMIT_S = 300
AI_RETRY_WAIT_S = 30
TOOL_VERSION_TIME_LIMIT_S = 5

# The model for each step on Claude Code: the smaller model reads, the larger one writes.
# Confirmed in Phase 0 (believed: the program accepts these aliases).
CLAUDE_MODELS = {
    "extract": "haiku",
    "narrate": "sonnet",
    "skeptic": "sonnet",
    "link_search": "sonnet",
    "dig_take": "sonnet",
    "chat_plan": "haiku",
    "chat_write": "sonnet",
    "chat_talk": "sonnet",
    "chat_check": "sonnet",
}
# The model for each step on Codex. Empty means Codex's own default model for the user's
# plan; the live lock-down check records which model that is (docs/phase0-results.md), and a
# smaller model for extraction can be named here once it is confirmed.
CODEX_MODELS: dict[str, str] = {}

# --- Raw-data folder (Technical Plan §6) -------------------------------------

RAW_CAP_BYTES = 5 * 1024**3
RAW_CAP_WARN_SHARE = 0.9

# --- Outside services (item 4) -----------------------------------------------

SEC_REQUESTS_PER_SECOND = 8
# Massive's free plan. Confirmed in Phase 0.
MASSIVE_CALLS_PER_MINUTE = 5
MASSIVE_HISTORY_YEARS = (
    2  # the plan page says 2 (2026-11-05); the API served 5, which is not promised
)
ALPHAVANTAGE_CALLS_PER_DAY = 25
# Seen in Phase 0 (2026-11-05): two calls in the same second got "1 request per second".
ALPHAVANTAGE_REQUESTS_PER_SECOND = 1

# Massive's address and endpoints, believed to be Polygon's paths. Confirmed in Phase 0;
# they move to data/prices.py in Phase 1.
MASSIVE_BASE_URL = "https://api.massive.com"
MASSIVE_DAILY_BARS = "/v2/aggs/ticker/{ticker}/range/1/day/{start}/{end}"
MASSIVE_DIVIDENDS = "/v3/reference/dividends"
MASSIVE_SPLITS = "/v3/reference/splits"
MASSIVE_DAILY_SUMMARY = "/v2/aggs/grouped/locale/us/market/stocks/{day}"
# Ticker news with per-ticker tone (`insights`), for Dig deeper. Polygon's path; whether the
# plan includes it is checked by scripts/phase0/massive_news.py.
MASSIVE_NEWS = "/v2/reference/news"
# Analyst ratings, from Massive's paid analyst add-on (data/analyst_massive.py): the counts and
# price targets, and the latest changes. Documented, and seen only refusing a plan without the
# add-on (scripts/phase0/massive_analysts.py).
MASSIVE_ANALYST_COUNTS = "/benzinga/v1/consensus-ratings/{ticker}"
MASSIVE_ANALYST_CHANGES = "/benzinga/v1/ratings"
# Massive's largest page for dividends and splits.
MASSIVE_PAGE_LIMIT = 1000
# Whole-market dividends a session, for planning: on 7 Nov 2026 the free key returned 3 pages
# of 1,000 for 10-15 Aug 2026 with more to come (funds pay often), so about 500-600 a session.
MARKET_DIVIDENDS_PER_DAY = 600
# A whole-market summary smaller than this was asked for before Massive had built it (4-6 Nov
# 2026 had 12,561-12,593 rows): it is neither used nor reused.
MARKET_SUMMARY_MIN_ROWS = 5000


# --- Settings ----------------------------------------------------------------


class SettingMissing(Exception):
    """A setting the user must enter once is not set. The message says how to set it."""


_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _email(value: str) -> str:
    if not _EMAIL.match(value):
        raise ValueError("That doesn't look like an email address.")
    return value


def _choice(*options: str) -> Callable[[str], str]:
    def check(value: str) -> str:
        if value not in options:
            raise ValueError(f"Choose one of: {', '.join(options)}.")
        return value

    return check


def _positive_number(value: str) -> str:
    try:
        number = float(value)
    except ValueError:
        raise ValueError("Enter a number.") from None
    if number <= 0:
        raise ValueError("Enter a number above zero.")
    return value


def home_folder() -> Path:
    """The user's home folder (a function, so tests can move it)."""
    return Path.home()


def _folder(value: str) -> str:
    path = Path(value).expanduser()
    if not path.is_absolute():
        raise ValueError("Give the backup folder as a full path, such as ~/Tearsheet Backups.")
    home = home_folder().resolve()
    resolved = path.resolve()
    if resolved == home or not resolved.is_relative_to(home):
        raise ValueError(
            "Pick a folder inside your home folder for backups, such as ~/Tearsheet Backups."
        )
    return str(path)


def backup_folder(settings: Settings) -> Path:
    """Where database backups go. The stored setting is checked again on reading, so a folder
    saved before the home-folder rule falls back to the default."""
    value = settings.get("backup_dir")
    if value:
        try:
            return Path(_folder(value))
        except ValueError:
            log.warning("The backup folder setting is outside the home folder; using the default.")
    return DEFAULT_BACKUP_DIR


@dataclass(frozen=True)
class SettingSpec:
    description: str
    check: Callable[[str], str]


# Where analyst ratings come from (data/analyst_sources.py).
ANALYST_SOURCES = ("off", "helper", "massive")
# An internal value: the day Tearsheet asks Massive for analyst ratings again, after it said the
# plan doesn't include them (data/analyst_massive.py).
ANALYST_WAIT = "analyst_wait_until"

# The settings a user may change with `set-setting`. Internal values (such as the
# Alpha Vantage day count) share the settings table but are not listed here.
SETTINGS: dict[str, SettingSpec] = {
    "sec_contact_email": SettingSpec(
        "The contact email SEC sees on every request (SEC asks every program for one).", _email
    ),
    "primary_tool": SettingSpec(
        "The AI tool that runs reports: claude or codex.", _choice("claude", "codex")
    ),
    "claude_mode": SettingSpec(
        "How the engine runs Claude Code: sdk (the Agent SDK) or cli (the program directly).",
        _choice("sdk", "cli"),
    ),
    "claude_billing": SettingSpec(
        "subscription (the default) or api. Only api passes ANTHROPIC_API_KEY to Claude Code.",
        _choice("subscription", "api"),
    ),
    "raw_cap_gb": SettingSpec(
        "The raw-data folder's size cap, in GB (default 5).", _positive_number
    ),
    "massive_calls_per_minute": SettingSpec(
        "Massive's call limit per minute (default 5, the free plan).", _positive_number
    ),
    "backup_dir": SettingSpec(
        "The folder for database backups (default ~/Tearsheet Backups/, which iCloud doesn't sync).",
        _folder,
    ),
    "setup_done": SettingSpec(
        "1 once first-time setup is finished, otherwise 0.", _choice("0", "1")
    ),
    "fred_skipped": SettingSpec(
        "1 if the FRED key step was skipped during setup, otherwise 0.", _choice("0", "1")
    ),
    "prices_backfill": SettingSpec(
        "on (the default) or off: the app's one-time background download of 14 months of prices "
        "for every S&P 500 company, which pauses while a report or grading runs.",
        _choice("on", "off"),
    ),
    "news_articles": SettingSpec(
        "off (the default) or on. Off: section 7 reads the company's press releases from SEC "
        "and lists other news coverage as links, without downloading those pages, because most "
        "news sites' terms forbid automated reading. On: the allowlisted sites' article pages "
        "are downloaded and read too; turn it on only where their terms allow it.",
        _choice("off", "on"),
    ),
    "goal1_round": SettingSpec(
        "The Goal 1 round new full reports count toward (default 1). Raise it to restart the test after a fix.",
        _positive_number,
    ),
    "watch_notifications": SettingSpec(
        "on (the default) or off: a Mac notification when a watchlist alert fires.",
        _choice("on", "off"),
    ),
    "analyst_source": SettingSpec(
        "off (the default), helper or massive: where analyst ratings come from. Off asks "
        "nothing. helper asks a program of your own at 127.0.0.1:8765 on this Mac; Tearsheet "
        "doesn't come with one. massive uses your Massive key and needs Massive's paid analyst "
        f"add-on. {ANALYSTS_UNTESTED}",
        _choice(*ANALYST_SOURCES),
    ),
    "author_tools": SettingSpec(
        "off (the default) or on. On shows the parts of Settings meant only for Tearsheet's "
        "author: the Goal 1 round and the Alpha Vantage key row.",
        _choice("off", "on"),
    ),
}


class Settings:
    """Reads and writes the `settings` table. The engine is its only writer."""

    def __init__(self, conn: sqlite3.Connection):
        self._conn = conn

    def get(self, key: str, default: str | None = None) -> str | None:
        row = self._conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row[0] if row else default

    def set(self, key: str, value: str) -> str:
        """Set a user setting after checking it. Returns the stored value."""
        spec = SETTINGS.get(key)
        if spec is None:
            raise ValueError(f"Unknown setting '{key}'. Settings are: {', '.join(SETTINGS)}.")
        stored = spec.check(value.strip())
        self.set_internal(key, stored)
        if key == "analyst_source":  # choosing a source again asks it again
            self.set_internal(ANALYST_WAIT, "")
        return stored

    def set_internal(self, key: str, value: str) -> None:
        with self._conn:
            self._conn.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )

    def number(self, key: str, default: float) -> float:
        value = self.get(key)
        return float(value) if value is not None else default


def sec_user_agent(settings: Settings) -> str:
    """`Tearsheet/<version> <email>`. No email is built in."""
    email = settings.get("sec_contact_email")
    if not email:
        raise SettingMissing(
            "SEC asks every program for a contact email. Set yours once with: "
            "tearsheet-engine set-setting sec_contact_email you@example.com"
        )
    return f"Tearsheet/{ENGINE_VERSION} {email}"


# --- AI tools ------------------------------------------------------------------

CLAUDE_BIN_ENV = "TEARSHEET_CLAUDE_BIN"
CODEX_BIN_ENV = "TEARSHEET_CODEX_BIN"
PATH_ENV = "TEARSHEET_PATH"
_PROGRAM_ENV = {"claude": CLAUDE_BIN_ENV, "codex": CODEX_BIN_ENV}
# The test folder a test copy runs from (first-run design §6): its stand-in tools and the
# state file. Set only by scripts/try-new-user.sh.
TEST_TOOLS_ENV = "TEARSHEET_TEST_TOOLS"


def tool_search_path() -> str:
    """The PATH passed in by the app, or this process's PATH in terminal mode."""
    return os.environ.get(PATH_ENV) or os.environ.get("PATH", "")


def find_program(tool: str) -> Path | None:
    """The app passes each program's path; in terminal mode it is looked up on PATH.

    A passed path is final: it is used only if it is there and can run, and otherwise the tool
    counts as not found, with no look on PATH. So a test copy never finds the real tools."""
    passed = os.environ.get(_PROGRAM_ENV[tool])
    if passed:
        path = Path(passed).expanduser()
        return path if path.is_file() and os.access(path, os.X_OK) else None
    found = shutil.which(tool, path=tool_search_path())
    return Path(found) if found else None


def test_mode() -> bool:
    """A test copy (first-run design §6): only when `TEARSHEET_TEST_TOOLS` is set. A program
    path alone doesn't turn it on. The safety check is then a canned one, and reports, grading
    and the price download are off."""
    return bool(os.environ.get(TEST_TOOLS_ENV))


def test_state() -> dict[str, str]:
    """The test folder's state file (`<TEARSHEET_TEST_TOOLS>/state`, one `key=value` per
    line). Empty outside test mode or when the file can't be read."""
    folder = os.environ.get(TEST_TOOLS_ENV)
    if not folder:
        return {}
    try:
        text = (Path(folder).expanduser() / "state").read_text("utf-8")
    except OSError:
        return {}
    state: dict[str, str] = {}
    for line in text.splitlines():
        key, sep, value = line.partition("=")
        if sep and key.strip():
            state[key.strip()] = value.strip()
    return state
