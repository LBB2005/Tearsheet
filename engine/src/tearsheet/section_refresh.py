"""The rules for a section refresh (an updated version of a report): which version each AI
section is carried from, and when a carried section is out of date. Everything here is a pure
read of the stored records and of today's filing list; the update run (pipeline.py) and the
line's plan checks call it. Nothing here may import pipeline.py.

The spec's "When a section is out of date": news after 7 days; trends after 90 days or a newer
10-K from the company or a trend peer; business on a newer 10-K; risks and what to watch on a
newer 10-K or 10-Q; recent results on a newer 10-K, 10-Q or earnings 8-K; any section when a
prompt behind it has a newer version. A change of METHOD_CODE_VERSION alone dates nothing."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import TYPE_CHECKING, Any

from tearsheet import goal1, wording
from tearsheet.ai.schemas import SectionKey
from tearsheet.data.membership import Holdings
from tearsheet.methodology import Methodology
from tearsheet.peers import build_peer_group
from tearsheet.prompts import load_prompt
from tearsheet.render import PLACEHOLDER, PlaceholderValue

if TYPE_CHECKING:
    from tearsheet.sources import DataSource

# The prompts every run records the version of (runs.prompt_versions_json).
RECORDED_PROMPTS = ("narrate", "extract", "skeptic", "news_search")
NEWS_DAYS = 7
TRENDS_DAYS = 90
NUMBER_MOVE = 0.10
REPORT_ORDER = (
    SectionKey.BUSINESS,
    SectionKey.RISKS,
    SectionKey.RESULTS,
    SectionKey.NEWS,
    SectionKey.TRENDS,
    SectionKey.WATCH,
)
# The sections' titles as the report prints them, for the app's live progress.
SECTION_TITLES = {
    SectionKey.BUSINESS: "The business",
    SectionKey.RISKS: "Risks",
    SectionKey.RESULTS: "Recent results",
    SectionKey.NEWS: "News and views",
    SectionKey.TRENDS: "Industry trends",
    SectionKey.WATCH: "What to watch",
}
# The filing roles a section reads: a newer filing in any of them dates it. Roles aren't stored,
# so `check` is given today's chosen accession for each role.
SECTION_ROLES: dict[SectionKey, tuple[str, ...]] = {
    SectionKey.BUSINESS: ("10-K",),
    SectionKey.RISKS: ("10-K", "10-Q"),
    SectionKey.RESULTS: ("10-K", "10-Q", "earnings 8-K"),
    SectionKey.NEWS: (),
    SectionKey.TRENDS: ("10-K", "peer"),
    SectionKey.WATCH: ("10-K", "10-Q"),
}
# The prompts that write a section. The skeptic isn't here: it checks, it doesn't write.
SECTION_PROMPTS: dict[SectionKey, tuple[str, ...]] = {
    SectionKey.BUSINESS: ("narrate", "extract"),
    SectionKey.RISKS: ("narrate", "extract"),
    SectionKey.RESULTS: ("narrate", "extract"),
    SectionKey.NEWS: ("narrate", "news_search", "extract"),
    SectionKey.TRENDS: ("narrate", "extract"),
    SectionKey.WATCH: ("narrate", "extract"),
}
_LABELS = {
    "10-K": "10-K",
    "10-Q": "10-Q",
    "earnings 8-K": "earnings release",
    "peer": "peer 10-K",
}
_NUMERIC_KINDS = {"percent", "ratio", "price", "amount", "count"}
# The sections a run can write complete with no sentence, because it had nothing to write them
# from: News with no company press release and no readable article (with article reading off,
# the default, it lists links only), and Industry trends with no trend peer's 10-K. Such a
# version is still the section's newest (_written_empty): it dates the section, so the 7-day
# and 90-day rules run from it, and an update carries it whole, as that version shows it.
_MAY_BE_EMPTY = {
    SectionKey.NEWS: wording.NOTHING_FOR_NEWS,
    SectionKey.TRENDS: wording.NOTHING_FOR_TRENDS,
}


@dataclass(frozen=True)
class SourceDoc:
    accession: str
    filed: date


@dataclass(frozen=True)
class UpdatePlan:
    ticked: frozenset[SectionKey] | None = None  # None: whatever is out of date at its turn
    # When the refresh was confirmed. A section left unticked is late only when a filing of its
    # came out after this day, or its figures moved. None (the CLI): nothing is late by filing.
    confirmed_at: datetime | None = None


@dataclass(frozen=True)
class CarrySource:
    key: SectionKey
    report_id: str  # the version it is copied from
    written_report_id: str  # the version whose run wrote it
    written_at: datetime
    section: dict[str, Any]  # the stored section JSON
    claims: list[sqlite3.Row]  # its claims rows (kept and removed)
    removed: list[dict]  # the report JSON's "removed" entries for this key
    filings: frozenset[str]  # accessions of the writing run
    prompts: dict[str, str]  # the writing run's prompt versions ("<name>-1" when not recorded)
    checked_rating: str | None
    templates: dict[str, Any] | None


class CarrySources(dict[SectionKey, CarrySource]):
    """The carry sources by section. `stopped` is the sections a confirmed error stopped."""

    stopped: frozenset[SectionKey] = frozenset()


@dataclass(frozen=True)
class Status:
    key: SectionKey
    out_of_date: bool
    why: str  # "No new 10-K", "New 10-Q on 30 Oct", "21 days old", ...
    written_at: datetime | None
    from_report_id: str | None
    new_docs: tuple[str, ...]  # roles whose accession is new, for the estimate


def _aware(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _parse_time(text: str) -> datetime:
    return _aware(datetime.fromisoformat(text))


def _json(text: str | None) -> Any:
    try:
        return json.loads(text) if text else None
    except ValueError:
        return None


def _prompt_version(versions: dict[str, str], name: str) -> str:
    return versions.get(name) or f"{name}-1"


# --- Confirmed errors and open flags -----------------------------------------------------------


def confirmed_errors(conn: sqlite3.Connection, report_id: str) -> set[str]:
    """The claim IDs of this version with a confirmed error (goal1's rule)."""
    rows = conn.execute(
        "SELECT * FROM claim_reviews WHERE report_id = ? AND claim_id IS NOT NULL", (report_id,)
    ).fetchall()
    return goal1.confirmed_claim_ids(rows)


def open_flags(conn: sqlite3.Connection, report_id: str) -> list[sqlite3.Row]:
    """The reader flags on this version that nobody has resolved yet."""
    return conn.execute(
        "SELECT * FROM claim_reviews f WHERE f.report_id = ? AND f.origin = 'reader_flag'"
        " AND f.label = 'open' AND NOT EXISTS ("
        "   SELECT 1 FROM claim_reviews r WHERE r.origin = 'reader_flag'"
        "   AND r.resolves_review_id = f.review_id)"
        " ORDER BY f.created_at, f.review_id",
        (report_id,),
    ).fetchall()


def _errored_sections(conn: sqlite3.Connection, report_id: str) -> set[str]:
    errors = confirmed_errors(conn, report_id)
    if not errors:
        return set()
    return {
        section
        for claim_id, section in conn.execute(
            "SELECT claim_id, section FROM claims WHERE report_id = ?", (report_id,)
        )
        if claim_id in errors
    }


# --- Which version each section is carried from ------------------------------------------------


def _run_filings(conn: sqlite3.Connection, report_id: str) -> frozenset[str]:
    """The accessions the run behind this report used."""
    report = conn.execute(
        "SELECT json FROM sections WHERE report_id = ? AND key = 'report'", (report_id,)
    ).fetchone()
    if not report:
        return frozenset()
    return frozenset(
        f["accession"] for f in (_json(report[0]) or {}).get("filings", []) if f.get("accession")
    )


def _run_prompts(conn: sqlite3.Connection, report_id: str) -> dict[str, str]:
    """The prompt versions the run behind this report recorded."""
    run = conn.execute(
        "SELECT u.prompt_versions_json FROM reports r JOIN runs u ON u.run_id = r.run_id"
        " WHERE r.report_id = ?",
        (report_id,),
    ).fetchone()
    versions = _json(run[0]) if run else None
    return dict(versions) if isinstance(versions, dict) else {}


def _rating_of(conn: sqlite3.Connection, report_id: str) -> str | None:
    row = conn.execute(
        "SELECT s.json FROM reports r JOIN step_outputs s ON s.run_id = r.run_id AND s.step = 'rate'"
        " WHERE r.report_id = ?",
        (report_id,),
    ).fetchone()
    data = _json(row[0]) if row else None
    return data.get("rating") if isinstance(data, dict) else None


def _templates_of(conn: sqlite3.Connection, report_id: str, key: SectionKey) -> dict | None:
    row = conn.execute(
        "SELECT s.json FROM reports r JOIN step_outputs s ON s.run_id = r.run_id"
        " AND s.step = 'templates' WHERE r.report_id = ?",
        (report_id,),
    ).fetchone()
    data = _json(row[0]) if row else None
    entry = data.get(key.value) if isinstance(data, dict) else None
    return entry if isinstance(entry, dict) else None


# A company's versions of the full report that aren't hidden, newest first.
_VISIBLE_VERSIONS = (
    "SELECT r.report_id, r.created_at, r.narrative_complete FROM reports r"
    " JOIN runs u ON u.run_id = r.run_id"
    " WHERE u.cik = ? AND u.mode = 'full'"
    " AND r.report_id NOT IN (SELECT report_id FROM hidden_reports)"
    " ORDER BY r.created_at DESC, r.report_id DESC"
)


def visible_versions(conn: sqlite3.Connection) -> dict[int, list[tuple[Any, ...]]]:
    """Every company's versions as _VISIBLE_VERSIONS gives one's, by CIK, in one read: asked one
    company at a time, each read goes through every run."""
    out: dict[int, list[tuple[Any, ...]]] = {}
    for *version, cik in conn.execute(
        "SELECT r.report_id, r.created_at, r.narrative_complete, u.cik FROM reports r"
        " JOIN runs u ON u.run_id = r.run_id"
        " WHERE u.mode = 'full' AND r.report_id NOT IN (SELECT report_id FROM hidden_reports)"
        " ORDER BY r.created_at DESC, r.report_id DESC"
    ):
        out.setdefault(cik, []).append(tuple(version))
    return out


def newest_version(conn: sqlite3.Connection, cik: int) -> str | None:
    """The company's newest version that isn't hidden: the report an update is an update of."""
    row = conn.execute(_VISIBLE_VERSIONS, (cik,)).fetchone()
    return row[0] if row else None


def _written_empty(key: SectionKey, section: dict[str, Any], complete: bool) -> bool:
    """Whether a version wrote this section complete with no sentence, having nothing to write
    it from (_MAY_BE_EMPTY): News or Industry trends, in a version whose narrative is complete
    (its run didn't stop, and wrote every section it had something for), showing what it found
    instead: News's paragraph and links, the trends' paragraph. A section cut, or one a run
    that stopped never wrote, is not: an earlier version may still have it."""
    return (
        key in _MAY_BE_EMPTY
        and complete
        and bool(section.get("paragraphs") or section.get("links"))
    )


def _version_source(
    conn: sqlite3.Connection,
    report_id: str,
    created_at: str,
    key: SectionKey,
    errored: set[str],
    *,
    light: bool = False,
    complete: bool = True,
) -> tuple[CarrySource | None, bool]:
    """This version's copy of a section as a carry source, with whether a confirmed error stops
    it: one in this version (`errored`, its errored sections) or in the version that first wrote
    the text. (None, False) when the version didn't write the section complete (it was cut,
    left empty or never written here), so an earlier version may have it; but a News or trends
    section written with nothing to write it from is a source, with no sentence
    (_written_empty). `complete` is the version's narrative_complete. `light`: see
    carry_sources."""
    row = conn.execute(
        "SELECT json FROM sections WHERE report_id = ? AND key = ?", (report_id, key.value)
    ).fetchone()
    section = _json(row[0]) if row else None
    if not isinstance(section, dict):
        return None, False
    if not section.get("sentences") and not _written_empty(key, section, complete):
        return None, False
    origin = conn.execute(
        "SELECT written_at, written_report_id, checked_rating, written_filings"
        " FROM section_origins WHERE report_id = ? AND key = ?",
        (report_id, key.value),
    ).fetchone()
    kept_filings = None
    if origin:
        written_at, written_report_id, checked = _parse_time(origin[0]), origin[1], origin[2]
        kept_filings = _json(origin[3])
    else:
        written_at, written_report_id = _parse_time(created_at), report_id
        checked = None if light else _rating_of(conn, report_id)
    if key.value in errored or (
        written_report_id != report_id and key.value in _errored_sections(conn, written_report_id)
    ):
        return None, True
    recorded = _run_prompts(conn, written_report_id)
    claims: list[sqlite3.Row] = []
    removed: list[dict] = []
    filings: frozenset[str] = frozenset()
    templates = None
    if not light:
        # The writing run's filings, from its report; once that report is erased, from what
        # this version's origin row kept of them (an update saves them on every row).
        filings = _run_filings(conn, written_report_id) or frozenset(
            a for a in (kept_filings or []) if isinstance(a, str)
        )
        claims = conn.execute(
            "SELECT * FROM claims WHERE report_id = ? AND section = ? ORDER BY claim_id",
            (report_id, key.value),
        ).fetchall()
        gone = {c["sentence_id"] for c in claims if c["removed"]}
        report = conn.execute(
            "SELECT json FROM sections WHERE report_id = ? AND key = 'report'", (report_id,)
        ).fetchone()
        removed = (
            [e for e in (_json(report[0]) or {}).get("removed", []) if e.get("id") in gone]
            if report
            else []
        )
        templates = _templates_of(conn, report_id, key)
    source = CarrySource(
        key=key,
        report_id=report_id,
        written_report_id=written_report_id,
        written_at=written_at,
        section=section,
        claims=claims,
        removed=removed,
        filings=filings,
        prompts={name: _prompt_version(recorded, name) for name in _every_prompt(recorded)},
        checked_rating=checked,
        templates=templates,
    )
    return source, False


def carry_sources(
    conn: sqlite3.Connection,
    cik: int,
    *,
    light: bool = False,
    keys: Sequence[SectionKey] = REPORT_ORDER,
    versions: Sequence[Sequence[Any]] | None = None,
) -> CarrySources:
    """For each AI section, the newest version that isn't hidden and wrote it complete, with
    where its text was first written (News and trends may have been written complete with no
    sentence, having nothing to write from: _written_empty). A section that a confirmed error
    stops, or that no version wrote complete, is left out. `light` reads only what `check` needs with no filing
    list (where and when each section was written, and with which prompts), not its claims,
    filings, templates or rating, for counting what is out of date without asking SEC
    (out_of_date_on_record): a light source is never carried. `keys`: only these sections; what
    is found for one doesn't depend on the others. `versions`: the company's from
    visible_versions, when they are read already."""
    reports = conn.execute(_VISIBLE_VERSIONS, (cik,)).fetchall() if versions is None else versions
    found: dict[SectionKey, CarrySource] = {}
    stopped: set[SectionKey] = set()
    for report_id, created_at, complete in reports:
        wanted = [k for k in keys if k not in found and k not in stopped]
        if not wanted:
            break
        errored = _errored_sections(conn, report_id)
        for key in wanted:
            source, stop = _version_source(
                conn, report_id, created_at, key, errored, light=light, complete=bool(complete)
            )
            if stop:
                stopped.add(key)
            elif source is not None:
                found[key] = source
    result = CarrySources((k, found[k]) for k in REPORT_ORDER if k in found)
    result.stopped = frozenset(k for k in stopped if k not in found)
    return result


def chosen_sources(
    conn: sqlite3.Connection, cik: int, chosen: dict[SectionKey, str]
) -> CarrySources:
    """The carry sources an update chose when it started (its `update` step output: section →
    report ID), rebuilt for a resume. Each section comes from exactly the version chosen, even
    when a newer one has been written since (a quit mid-update, then a reopen). A chosen version
    hidden or erased since gives nothing, and one with a confirmed error found since stops its
    section, as at any start. For the sections none was chosen for, `stopped` says, as
    `carry_sources` finds it now, whether a confirmed error is why."""
    hidden = {r[0] for r in conn.execute("SELECT report_id FROM hidden_reports")}
    found: dict[SectionKey, CarrySource] = {}
    stopped: set[SectionKey] = set()
    for key in REPORT_ORDER:
        report_id = chosen.get(key)
        row = (
            conn.execute(
                "SELECT created_at, narrative_complete FROM reports WHERE report_id = ?",
                (report_id,),
            ).fetchone()
            if report_id is not None and report_id not in hidden
            else None
        )
        if row is None:
            continue
        source, stop = _version_source(
            conn,
            report_id,
            row[0],
            key,
            _errored_sections(conn, report_id),
            complete=bool(row[1]),
        )
        if stop:
            stopped.add(key)
        elif source is not None:
            found[key] = source
    unchosen = carry_sources(conn, cik).stopped - set(chosen)
    result = CarrySources((k, found[k]) for k in REPORT_ORDER if k in found)
    result.stopped = frozenset(stopped | unchosen)
    return result


def _every_prompt(recorded: dict[str, str]) -> list[str]:
    names = {p for ps in SECTION_PROMPTS.values() for p in ps} | {"skeptic"}
    return sorted(names | set(recorded))


# --- When a section is out of date -------------------------------------------------------------


def _new_docs(
    key: SectionKey, source: CarrySource, current: dict[str, SourceDoc]
) -> list[tuple[str, SourceDoc]]:
    """(role, today's document) for each role of this section whose accession the writing run
    didn't use."""
    new: list[tuple[str, SourceDoc]] = []
    for role in SECTION_ROLES[key]:
        roles = [r for r in sorted(current) if r.startswith("peer")] if role == "peer" else [role]
        for name in roles:
            doc = current.get(name)
            if doc is not None and doc.accession not in source.filings:
                new.append((name, doc))
    return new


def role_label(role: str) -> str:
    """A filing role as a section's why names it ("10-Q", "earnings release", "peer 10-K")."""
    return _LABELS["peer" if role.startswith("peer") else role]


def _no_new(key: SectionKey) -> str:
    roles = SECTION_ROLES[key]
    if key is SectionKey.TRENDS:
        return "No new peer 10-K"
    labels = [_LABELS[r] for r in roles]
    if not labels:
        return ""
    if len(labels) == 1:
        return f"No new {labels[0]}"
    return f"No new {', '.join(labels[:-1])} or {labels[-1]}"


def check(
    sources: dict[SectionKey, CarrySource],
    current: dict[str, SourceDoc],
    *,
    now: datetime,
    prompts: dict[str, str],
    keys: Sequence[SectionKey] = REPORT_ORDER,
) -> dict[SectionKey, Status]:
    """Which carried sections are out of date, and why. `current` is today's chosen document
    for each filing role ("10-K", "10-Q", "earnings 8-K", "peer <cik>"); `prompts` the current
    version of every prompt. A News or trends source written with nothing to write it from
    (_written_empty) is dated as any other; while it is current, its why says so. `keys`: only
    these sections."""
    now = _aware(now)
    result: dict[SectionKey, Status] = {}
    for key in keys:
        source = sources.get(key)
        if source is None:
            why = (
                "An error was confirmed in it"
                if key in getattr(sources, "stopped", frozenset())
                else "Not written in any version yet"
            )
            result[key] = Status(key, True, why, None, None, ())
            continue
        new = _new_docs(key, source, current)
        new_roles = tuple(role for role, _ in new)
        age = now - _aware(source.written_at)
        days = age.days
        # Written with nothing to write it from: what it says while it is current.
        nothing = None if source.section.get("sentences") else _MAY_BE_EMPTY.get(key)

        if any(
            _prompt_version(source.prompts, name) != _prompt_version(prompts, name)
            for name in SECTION_PROMPTS[key]
        ):
            out, why = True, "Written with an older prompt"
        elif key is SectionKey.NEWS:
            out = age > timedelta(days=NEWS_DAYS)
            why = f"{days} days old" if out or nothing is None else nothing
        elif new:
            out = True
            why = "; ".join(f"New {role_label(role)} on {doc.filed:%-d %b}" for role, doc in new)
        elif key is SectionKey.TRENDS and age > timedelta(days=TRENDS_DAYS):
            out, why = True, f"{days} days old"
        else:
            out, why = False, nothing or _no_new(key)
        result[key] = Status(key, out, why, source.written_at, source.report_id, new_roles)
    return result


async def check_company(
    conn: sqlite3.Connection,
    data: DataSource,
    cik: int,
    *,
    method: Methodology,
    holdings: Holdings,
    now: datetime,
) -> dict[SectionKey, Status]:
    """Which of the company's carried sections are out of date today. It asks SEC for filing
    lists only (reused the same day), downloads no document and makes no AI call."""
    peers = build_peer_group(
        holdings,
        cik,
        cap=int(method.peers["peer_cap"]),
        trend=int(method.peers["trend_peers"]),
    ).trend_peers
    predecessors = {
        int(k): tuple(int(c) for c in (v or ()))
        for k, v in (method.aliases.get("predecessors") or {}).items()
    }
    current = await data.current_sources(
        cik,
        today=_aware(now).astimezone(UTC).date(),
        trend_peers=peers,
        predecessors=predecessors or None,
    )
    return check(carry_sources(conn, cik), current, now=now, prompts=current_prompts())


def current_prompts() -> dict[str, str]:
    """Today's version of every prompt a run records."""
    return {name: load_prompt(name).version for name in RECORDED_PROMPTS}


def out_of_date_on_record(
    conn: sqlite3.Connection,
    cik: int,
    *,
    now: datetime,
    prompts: dict[str, str],
    versions: Sequence[Sequence[Any]] | None = None,
) -> bool:
    """Whether any of the company's sections is out of date by its stored reports alone, with
    no filing list (the line's "Out of date" count, server.m_line_groups): past its age (News
    NEWS_DAYS, Industry trends TRENDS_DAYS), written with an older prompt, written complete in
    no version, or stopped by a confirmed error. `check` is given no current filing, so no
    filing role can fire (a role with no document today is never new): a newer filing needs
    SEC's list, which the plan's check asks for. News is looked at first and alone: it goes out
    of date soonest, and one section is enough, so most companies need no more.
    `versions`: as carry_sources."""
    rest = tuple(k for k in REPORT_ORDER if k is not SectionKey.NEWS)
    for keys in ((SectionKey.NEWS,), rest):
        sources = carry_sources(conn, cik, light=True, keys=keys, versions=versions)
        statuses = check(sources, {}, now=now, prompts=prompts, keys=keys)
        if any(s.out_of_date for s in statuses.values()):
            return True
    return False


# --- The numbers check -------------------------------------------------------------------------


def numbers_moved(
    templates: dict[str, Any] | None, now_values: dict[str, PlaceholderValue]
) -> bool:
    """True when a number the section quotes would now read more than NUMBER_MOVE different,
    or on the other side of zero. `templates` is the section's entry of the `templates` step
    output: {"sentences": {sentence id: template}, "values": {placeholder: [kind, value]}}.
    Only placeholders some sentence uses count. With no templates (an older report) it is False."""
    if not templates:
        return False
    used = {
        key
        for template in (templates.get("sentences") or {}).values()
        for key in PLACEHOLDER.findall(template)
    }
    for key, then in (templates.get("values") or {}).items():
        now = now_values.get(key)
        if key not in used or now is None:
            continue
        kind, old = then
        new = now.value
        if kind not in _NUMERIC_KINDS or now.kind not in _NUMERIC_KINDS:
            continue
        if not isinstance(old, int | float) or not isinstance(new, int | float):
            continue
        if old == 0:
            if new != 0:
                return True
        elif old * new < 0 or abs(new - old) > NUMBER_MOVE * abs(old):
            return True
    return False
