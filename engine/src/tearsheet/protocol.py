"""App ↔ engine messages (design item 37, Technical Plan §2).

JSON-RPC 2.0, one JSON object per line. Standard output carries protocol messages only. These
Pydantic models are the one definition of every message; `scripts/gen-types.sh` turns them
into the app's TypeScript types (item 46).
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from tearsheet import PROTOCOL_VERSION

ERROR_CODES = (
    "NOT_COVERED",
    "RUN_IN_PROGRESS",
    "NO_TOOL",
    "NOT_RESUMABLE",
    "USAGE_LIMIT",
    "AUTH_EXPIRED",
    "LOCKDOWN_FAILED",
    "AI_UNAVAILABLE",
    "BUDGET_EXHAUSTED",
    "SEC_BLOCKED",
    # Dig deeper needs a report or an official prediction to dig from.
    "NO_REPORT",
    # Tearsheet is writing a Dig deeper take: a report (or the safety check) waits for it.
    "TAKE_IN_PROGRESS",
    # Ask is answering a question: one at a time.
    "ASK_IN_PROGRESS",
    # The pasted text can't be a key, so it was neither sent nor saved.
    "KEY_MALFORMED",
    # The check was cancelled, or a newer key was pasted: this one wasn't saved.
    "KEY_CANCELLED",
    # The Keychain didn't take a pasted key; the one it had is still there.
    "KEY_NOT_SAVED",
    # As above, but the one it had couldn't be put back.
    "KEY_LOST",
    "ENGINE_ERROR",
)
ENGINE_ERROR_CODE = -32000
PARSE_ERROR, INVALID_REQUEST, METHOD_NOT_FOUND, INVALID_PARAMS = -32700, -32600, -32601, -32602


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# A report's six AI-written sections, as an updated version names them (section_refresh.py).
SectionName = Literal["business", "risks", "results", "news", "trends", "watch"]


# --- request parameters ----------------------------------------------------------------------


class RunReportParams(Strict):
    query: str
    tool: Literal["claude", "codex"] | None = None


class RunIdParams(Strict):
    run_id: str


class GetReportParams(Strict):
    report_id: str
    view: Literal["summary", "full"] = "summary"
    # "auto" lays the report out by the frame's width (render.TWO_COLUMNS_MIN), so the app can
    # open, close and resize the chart without loading it again.
    column: Literal["both", "numbers", "text", "auto"] = "both"
    # A narrow window: the text alone, with a row of five key-number tiles above it.
    narrow: bool = False
    # With column "auto", the one column kept below TWO_COLUMNS_MIN.
    side: Literal["text", "numbers"] = "text"
    # False for a frame loaded after the report was already on show: no entrance motion.
    motion: bool = True


class SearchParams(Strict):
    query: str
    limit: int = 5


class ChartParams(Strict):
    report_id: str


class PredictionPricesParams(Strict):
    """The prediction log's compare chart: these companies' and SPY's closes from `since`."""

    ciks: list[int] = Field(max_length=12)
    since: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")


class HistoryParams(Strict):
    report_id: str


class NumbersParams(Strict):
    report_id: str


class AnalystsParams(Strict):
    report_id: str


class ExportParams(Strict):
    # A download of a saved report (export/): the PDF's print page, the deck or the workbook.
    report_id: str
    kind: Literal["pdf", "pptx", "xlsx"]


class ExportAllParams(Strict):
    # Export all data (export/all_data.py): one Excel file of every company. The app's version,
    # for the file's About tab.
    app_version: str | None = Field(default=None, max_length=40)


class ListReportsParams(Strict):
    limit: int = 50
    offset: int = 0
    # True: only the reports hidden from the sidebar (report_marks.py), for its Hidden group.
    hidden: bool = False
    # One company's reports (every non-hidden one, newest first), for the report page's date menu.
    # With a cik, an unstated `limit` means no limit; without one, nothing changes.
    cik: int | None = None


class NoParams(Strict):
    pass


class FlagClaimParams(Strict):
    claim_id: str
    note: str | None = None


class RereadFilingParams(Strict):
    accession: str


class SetKeyParams(Strict):
    service: Literal["massive", "fred", "alphavantage"]
    key: str


class SetSettingParams(Strict):
    key: Literal[
        "raw_cap",
        "backup_dir",
        "primary_tool",
        "sec_contact_email",
        "goal1_round",
        "setup_done",
        "fred_skipped",
        "watch_notifications",
        "analyst_source",
    ]
    value: str


class CheckKeyParams(Strict):
    service: Literal["massive", "fred"]
    key: str


class CancelKeyCheckParams(Strict):
    service: Literal["massive", "fred"]


class SafetyParams(Strict):
    tool: Literal["claude", "codex"]


class ReportIdsParams(Strict):
    report_ids: list[str] = Field(min_length=1, max_length=1000)


class PinParams(Strict):
    cik: int
    pinned: bool


class DigParams(Strict):
    """Dig deeper's company."""

    cik: int


class TakeParams(Strict):
    """Dig deeper's AI take on one company, on the chosen AI tool (else the usual one)."""

    cik: int
    tool: Literal["claude", "codex"] | None = None


class TakeLineParams(Strict):
    """Write takes: the Watchlist's companies on show, in its order."""

    ciks: list[int] = Field(min_length=1, max_length=1000)


class QueriesParams(Strict):
    # Tickers or names, one company each (the line: batch.py); spaces may separate tickers.
    queries: list[str] = Field(default_factory=list)
    # A quick add, before the queries: the whole S&P 500, one sector (`sector`), the rest
    # (every company without a finished report yet), the watchlist's companies, the peers of
    # the companies with a report that have none themselves, or what is out of date (every
    # company with a finished report, planned as updates: those SEC's filing list finds
    # something out of date in, or whose official slot is open, oldest first; the others are
    # up to date).
    group: Literal["all", "sector", "rest", "watchlist", "peers", "out_of_date"] | None = None
    # Its own title, so the generated TypeScript names of the other `sector` fields stay put.
    sector: str | None = Field(default=None, title="LineSector")
    # A company that already has a finished report: a full report again ("full"), an updated
    # version that rewrites only what is out of date ("update"), checked with SEC's filing list
    # before the plan answers (plan_progress notes say how far it has got), or left out
    # ("leave"). An update with nothing out of date is the numbers only when its official slot
    # is open, and otherwise left out as up to date. The out_of_date group always updates.
    existing: Literal["full", "update", "leave"] = "full"
    # With one query and existing "update": exactly these sections are rewritten ([] = the
    # numbers only). None, or more than one company: whatever is out of date at its turn.
    sections: list[SectionName] | None = None
    # add_to_line: when the line starts (ISO with its zone), for a line that isn't going yet. It
    # waits as a SCHEDULED pause until then, also after Tearsheet closes and opens again; a time
    # already past starts it now. None on a line already set to start later keeps its time; a
    # line being written takes the companies at once, and a pause for a problem stays.
    start_at: AwareDatetime | None = Field(default=None, title="LineStartAt")


class TickerParams(Strict):
    # Its own title, so the generated TypeScript names of the other `ticker` fields stay put.
    ticker: str = Field(title="LineTicker")


# --- the watchlist (watchlist.py) ---------------------------------------------------------------


class WatchEventsParams(Strict):
    cik: int | None = None
    limit: int = Field(default=50, ge=1, le=500)


class WatchPricesParams(Strict):
    """Stored closes of one watched company, for a company with no report on show."""

    cik: int
    since: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")


class WatchNameParams(Strict):
    name: str = Field(min_length=1, max_length=60, title="WatchName")


class WatchRenameParams(Strict):
    list_id: int
    name: str = Field(min_length=1, max_length=60, title="WatchName")


class WatchListIdParams(Strict):
    list_id: int


class WatchOrderParams(Strict):
    list_ids: list[int] = Field(min_length=1, max_length=200)


class WatchAddParams(Strict):
    # None: the first live list, made ("Watchlist") if there is none.
    list_id: int | None = None
    # Tickers or names, as the line takes them; spaces may separate tickers.
    queries: list[str] = Field(min_length=1, max_length=1000)


class WatchCiksParams(Strict):
    list_id: int
    ciks: list[int] = Field(min_length=1, max_length=1000)


class WatchItemBack(Strict):
    cik: int
    position: int
    added_at: str
    added_as: str


class WatchRestoreParams(Strict):
    list_id: int
    items: list[WatchItemBack] = Field(min_length=1, max_length=1000)


class WatchNoteParams(Strict):
    cik: int
    note: str = Field(max_length=10000)


class WatchAlertsParams(Strict):
    ciks: list[int] = Field(min_length=1, max_length=1000)
    # A field left out is unchanged.
    range: bool | None = None
    trigger: bool | None = None
    # The move from the report's price that alerts, as a fraction (0.1 is 10%); 0 turns it off.
    move: float | None = Field(default=None, ge=0, lt=10)
    age: bool | None = None


class WatchSeenParams(Strict):
    # None marks every company's alerts seen.
    ciks: list[int] | None = Field(default=None, max_length=1000)


AskMode = Literal["fast", "depth"]


class AskParams(Strict):
    """A question for Ask (chat/). A skill's question is its subject, which may be empty."""

    question: str = Field(default="", max_length=2000)
    mode: AskMode = "fast"
    # None starts a new chat.
    chat_id: str | None = None
    skill: str | None = None
    # The companies chosen for a skill.
    ciks: list[int] = Field(default_factory=list, max_length=25)
    # The company whose page the question was asked from: what "it" means.
    cik: int | None = None
    tool: Literal["claude", "codex"] | None = None


class ChatIdParams(Strict):
    chat_id: str


class RenameChatParams(Strict):
    chat_id: str
    title: str = Field(max_length=500)


class PinChatParams(Strict):
    chat_id: str
    pinned: bool


METHODS: dict[str, type[Strict]] = {
    "run_report": RunReportParams,
    "cancel": RunIdParams,
    "resume": RunIdParams,
    "get_report": GetReportParams,
    "list_reports": ListReportsParams,
    "list_predictions": NoParams,
    "get_log_totals": NoParams,
    "flag_claim": FlagClaimParams,
    "reread_filing": RereadFilingParams,
    "set_key": SetKeyParams,
    "get_settings": NoParams,
    "set_setting": SetSettingParams,
    "check_key": CheckKeyParams,
    "cancel_key_check": CancelKeyCheckParams,
    "run_safety_check": SafetyParams,
    "cancel_safety_check": NoParams,
    "grade_due": NoParams,
    "list_companies": NoParams,
    "search_companies": SearchParams,
    "get_chart": ChartParams,
    "prediction_prices": PredictionPricesParams,
    "fetch_history": HistoryParams,
    "get_report_numbers": NumbersParams,
    "get_analysts": AnalystsParams,
    "export_report": ExportParams,
    "export_all": ExportAllParams,
    "hide_reports": ReportIdsParams,
    "show_reports": ReportIdsParams,
    "erase_reports": ReportIdsParams,
    "pin_company": PinParams,
    # The line: several reports, one after another (batch.py).
    "plan_line": QueriesParams,
    "add_to_line": QueriesParams,
    "get_line": NoParams,
    "remove_from_line": TickerParams,
    "clear_line": NoParams,
    "carry_on_line": NoParams,
    "line_groups": NoParams,
    # The watchlist (watchlist.py).
    "get_watchlist": NoParams,
    "watch_counts": NoParams,
    "watch_events": WatchEventsParams,
    "watch_prices": WatchPricesParams,
    "create_watchlist": WatchNameParams,
    "rename_watchlist": WatchRenameParams,
    "order_watchlists": WatchOrderParams,
    "delete_watchlist": WatchListIdParams,
    "restore_watchlist": WatchListIdParams,
    "erase_watchlist": WatchListIdParams,
    "add_to_watchlist": WatchAddParams,
    "remove_from_watchlist": WatchCiksParams,
    "restore_watch_items": WatchRestoreParams,
    "order_watchlist": WatchCiksParams,
    "set_watch_note": WatchNoteParams,
    "set_watch_alerts": WatchAlertsParams,
    "mark_watch_seen": WatchSeenParams,
    # Dig deeper (dig/): today's picture of one stock beside its newest report.
    "get_dig_deeper": DigParams,
    "refresh_dig_deeper": DigParams,
    # Dig deeper's AI take (dig/take.py): one at a time, never beside a report.
    "write_take": TakeParams,
    "cancel_take": DigParams,
    "list_takes": DigParams,
    # The Watchlist's Write takes (dig/take_line.py): one take after another, as the line.
    "start_take_line": TakeLineParams,
    "get_take_line": NoParams,
    "carry_on_take_line": NoParams,
    "clear_take_line": NoParams,
    "remove_from_take_line": TickerParams,
    # Ask (chat/): one question at a time; ask_step, ask_line, ask_struck, ask_cleared and
    # ask_done notes follow. Saved chats open as they were.
    "ask": AskParams,
    "stop_ask": NoParams,
    "get_ask": NoParams,
    "list_chats": NoParams,
    "get_chat": ChatIdParams,
    "delete_chat": ChatIdParams,
    "rename_chat": RenameChatParams,
    "pin_chat": PinChatParams,
}


# --- results ------------------------------------------------------------------------------------


class Candidate(Strict):
    cik: int
    name: str
    ticker: str


class RunStarted(Strict):
    run_id: str
    # The company step 1 resolved (run_report waits for it), so the app names the run by it;
    # None if the run stopped before step 1 finished.
    ticker: str | None
    name: str | None


class Ok(Strict):
    ok: bool


class PriceRange(Strict):
    bear: float
    base: float
    bull: float


class ReportBar(Strict):
    """The report page's top bar: the last close Tearsheet has, with the close before it, and the
    report's call. Every price is in the last close's shares (a split since the report divides
    the report's range, as on the chart). A part that can't be read is None."""

    close: float | None
    # ISO date of that close.
    close_date: str | None
    # The previous session's close, for the day's change; None when it isn't stored.
    previous_close: float | None
    rating: Literal["Buy", "Hold", "Sell"] | None
    # Held at Hold by a red flag; `red_flags` names them ("Risk-factor change").
    capped: bool
    red_flags: list[str]
    range: PriceRange | None
    # The score's percentile in the peer group, and how many peers that group has.
    percentile: int | None
    peers: int | None
    # The move since this report in a sentence, for the line above the report (move_note.py):
    # "Up 23.1% in the 4 days since this report, …". None without both closes, or when the last
    # close is the one the report was priced at.
    move_note: str | None = None


class KeyRow(Strict):
    """One number in the Key numbers table (key_numbers.py), written as the table shows it."""

    key: str
    label: str
    # The company's value ("19.6×", "$175.8B"); None when it can't be filled, and `note` says
    # why in a few words ("not for banks").
    text: str | None
    # The peer median, written the same way; None where the report has none.
    peer_text: str | None
    note: str | None
    # A move or return colours up or down; the rest have no tone.
    tone: Literal["up", "down"] | None
    # The number's working in plain words, from the stored inputs; or why it is missing.
    working: str


class KeyGroup(Strict):
    key: Literal["trading", "value", "profit", "debt"]
    name: str
    # A one-line summary written by fixed rules from the rows ("Cheaper than peers on 3 of 3").
    summary: str
    rows: list[KeyRow]


class KeyNumbers(Strict):
    """The Key numbers under the price chart, and on page 1 of the PDF: four groups. Prices are
    the last close Tearsheet has, as in the top bar; the rest are the report's."""

    # ISO date of the last close, and the report's price date.
    close_date: str | None
    report_date: str | None
    peers: int | None
    groups: list[KeyGroup]
    # The line under the table: where the numbers come from.
    source: str


class ReportResult(Strict):
    report_id: str
    run_id: str
    ticker: str
    # The company, for the toolbar's title and its other reports (list_reports' cik).
    cik: int | None
    name: str | None
    created_at: str
    narrative_complete: bool
    # Claims that passed the checks, for the toolbar's subtitle; None when not stored.
    kept: int | None
    # The top bar's numbers; None when the report's numbers can't be read.
    bar: ReportBar | None
    # The Key numbers under the chart; None when the report's numbers can't be read.
    key_numbers: KeyNumbers | None
    html: str


class CompanyRow(Strict):
    cik: int
    ticker: str
    name: str
    # The company's newest report on show; hidden reports are left out of every field.
    report_id: str
    report_date: str
    created_at: str
    reports: int
    # Every report on show, newest first, for deleting the row.
    report_ids: list[str]
    price: float | None
    price_date: str | None
    # The move from the close the report was priced at to `price` (0.05 is 5% up), splits
    # taken out; None without both closes.
    since_report: float | None
    # That move in a sentence, for the row's hover (move_note.py); None without both closes.
    move_note: str | None
    rating: str | None
    # The report is an official prediction's (predictions.py).
    official: bool
    sector: str | None
    pinned: bool


class SearchHit(Strict):
    ticker: str
    name: str
    sector: str | None
    cik: int
    report_id: str | None
    report_date: str | None
    # The peer-group rule in plain words ("Compared with the 40 largest other S&P 500
    # Information Technology companies, by index weight"); None with no sector.
    peer_rule: str | None = None


class FilingMark(Strict):
    date: str
    form: str


class ChartSeries(Strict):
    dates: list[str]
    # Split-adjusted: in today's shares, so the last close is the real one.
    close: list[float]
    volume: list[int]
    # Total-return indexes from 100: the company, its equal-weighted peers and SPY.
    total: list[float | None]
    peers: list[float | None]
    spy: list[float | None]
    filings: list[FilingMark]
    trigger: float | None
    range: PriceRange | None
    first_date: str


class FetchHistoryResult(Strict):
    first_date: str
    days: int


# --- the report's numbers, for the panel's bigger views (report_views.views_for) -------------
# Each item carries its readout, written by readouts.py, so the panel says what the report says.


class FactorItem(Strict):
    name: str
    percentile: int
    # A fraction: 0.3 counts for 30% of the score.
    weight: float
    readout: str


class PeerValue(Strict):
    ticker: str
    value: float
    text: str
    readout: str


class MetricItem(Strict):
    name: str
    label: str
    value: float
    # The value written as the report writes it ("65.2%", "425.8×").
    text: str
    peer_median: float | None
    median_text: str | None
    percentile: int | None
    # Each peer's stored value, highest first.
    peers: list[PeerValue]
    readout: str


class MethodItem(Strict):
    method: str
    label: str
    value: float
    readout: str


class Mark(Strict):
    value: float
    readout: str


class Band(Strict):
    bear: float
    base: float
    bull: float
    readout: str


class ReturnRow(Strict):
    name: str
    # In percent, to one decimal (-3.0 is down 3%); None when it can't be worked out.
    value: float | None
    readout: str


class ReturnSpan(Strict):
    years: Literal[1, 3, 5]
    company: ReturnRow
    # The peer group and each peer are given for 1 year only: peers' prices are stored for
    # about 14 months. `each_peer` is highest first, with None last, and empty otherwise.
    peers: ReturnRow | None
    spy: ReturnRow
    each_peer: list[ReturnRow]


class RedFlagItem(Strict):
    code: str
    label: str
    found: bool
    readout: str


class EconomyItem(Strict):
    series: str
    label: str
    value: str
    date: str
    readout: str


class Slice(Strict):
    key: Literal["buy", "hold", "sell", "kept", "removed"]
    label: str
    count: int
    readout: str
    # One line per item in the slice; None when the run didn't keep the list (a run keeps only
    # the count of each peer rating).
    items: list[str] | None


class Ring(Strict):
    total: int
    slices: list[Slice]


class ReportTable(Strict):
    # The section's key and title.
    key: str
    title: str
    # The stored text of each cell; the first row is the header.
    rows: list[list[str]]


class ReportNumbers(Strict):
    """The report's numbers as data, with what can be worked out from stored data: each peer's
    metric values and 12-month return, and 3- and 5-year total returns where the history is
    stored. A part that isn't stored, or can't be read, is None."""

    report_id: str
    ticker: str
    score_readout: str | None
    factors: list[FactorItem] | None
    metrics: list[MetricItem] | None
    methods: list[MethodItem] | None
    price: Mark | None
    estimate: Mark | None
    range: Band | None
    # 1 year first, then 3 and 5 where both the company's and SPY's history reach back.
    returns: list[ReturnSpan] | None
    red_flags: list[RedFlagItem] | None
    red_flags_readout: str | None
    economy: list[EconomyItem] | None
    peer_ratings: Ring | None
    claims: Ring | None
    # Every table the Full report shows, in its order.
    tables: list[ReportTable]


# --- analyst ratings, from analystdb (data/analystdb.py) -------------------------------------
# Each figure comes with its text as the side panel shows it, worked out by the engine, so the
# panel and the report never round a number differently.


class AnalystSides(Strict):
    buy: int
    hold: int
    sell: int


class AnalystTargets(Strict):
    mean: float | None
    median: float | None
    high: float | None
    low: float | None
    # How many firms have a target.
    n: int


class AnalystFirm(Strict):
    firm: str
    firm_slug: str
    # The firm's own word for its rating ("Overweight"), and the side it counts on.
    label: str
    side: Literal["buy", "hold", "sell"] | None
    target: float | None
    target_text: str
    date: str
    date_text: str
    # Its place among the firms analystdb ranks by track record; None when not ranked.
    rank: int | None
    rank_text: str
    # The average return of its rating calls over the S&P 500; None when too few calls to judge.
    avg_excess: float | None
    excess_text: str
    readout: str


class AnalystChange(Strict):
    date: str
    date_text: str
    firm: str
    # up, down, init, main (maintained) or reit (reiterated).
    action: str
    action_label: str
    from_label: str | None
    to_label: str | None
    rating_text: str
    target_prior: float | None
    target_current: float | None
    target_text: str
    readout: str


class AnalystCheckRow(Strict):
    measure: str
    label: str
    # In dollars, or a count of firms.
    money: bool
    ours: float | None
    theirs: float
    ours_text: str
    theirs_text: str
    diff_fraction: float | None
    gap_text: str
    within_tolerance: bool
    # The tolerance as words: "3%", "3-firm".
    tolerance_text: str
    readout: str


class AnalystCheck(Strict):
    supplier: str
    fetched: str
    fetched_text: str
    rows: list[AnalystCheckRow]


class ExportResult(Strict):
    """export_report's answer: the file's name, and either the print page (pdf: the app prints
    it to PDF, with `footer` on every page) or the finished file in base64 (pptx, xlsx)."""

    report_id: str
    kind: Literal["pdf", "pptx", "xlsx"]
    file_name: str
    html: str | None
    data_base64: str | None
    footer: str


class ExportAllResult(Strict):
    """export_all's answer: the Excel file of all data in base64, and each tab's row count
    (not counting its header row)."""

    file_name: str
    data_base64: str
    rows: dict[str, int]


class ReportAnalysts(Strict):
    """analystdb's view of a report's company as of its price date, for the side panel: the
    panel's figures, every firm with its track record, the recent changes and the trust check.
    `state` "down" (analystdb didn't answer) or "missing" (it has nothing for the company) comes
    with the quiet `note` and no parts. A part that failed on its own is None, with its note."""

    report_id: str
    ticker: str
    state: Literal["ok", "down", "missing"]
    note: str | None
    asof: str
    asof_text: str
    rebuilt: bool
    # The data sources that missed analystdb's last evening run.
    stale: list[str]
    n_firms: int | None
    sides: AnalystSides | None
    target: AnalystTargets | None
    firms: list[AnalystFirm] | None
    firms_note: str | None
    ranked_of: int | None
    tracks_asof_text: str | None
    changes: list[AnalystChange] | None
    changes_note: str | None
    check: AnalystCheck | None
    check_note: str | None


class AnalystSummaryRow(Strict):
    label: str
    text: str
    readout: str


class AnalystsView(ReportAnalysts):
    """The side view's answer (get_analysts). It is a model of its own because Dig deeper stores
    ReportAnalysts, and the replay compares every field of a stored page with a rebuilt one: a
    field added there would fail every page already stored. `state` "off" (no source is chosen, or
    Massive has nothing to ask with: data/analyst_sources.py, data/analyst_massive.py) comes with
    its line and no figures."""

    state: Literal["ok", "down", "missing", "off"]
    # Whose view it is. "helper" with no source chosen, too.
    source: Literal["helper", "massive"]
    # Massive's figures, one row each. They travel only here, already written as text: the count
    # fields above are whole numbers, where a missing one could turn into a 0.
    summary: list[AnalystSummaryRow] | None
    # The lines under the summary, and the one above the changes when a split hid a target.
    summary_notes: list[str]
    changes_line: str | None


class Updated(Strict):
    """How much of an updated version was rewritten: `rewritten` of its `sections` (the rest
    were carried from an earlier version)."""

    rewritten: int
    # Its own title, so the generated TypeScript name doesn't read as a list of sections.
    sections: int = Field(title="SectionCount")


class ReportSummary(Strict):
    report_id: str
    run_id: str
    cik: int | None
    ticker: str | None
    name: str | None
    created_at: str
    rating: str | None
    narrative_complete: bool
    # Why the report can only be hidden, never erased (report_marks.py); None when it can be.
    kept_because: Literal["official", "reviewed"] | None
    # An updated version: how many of its sections it rewrote. None for a full report.
    updated: Updated | None = None


class HideResult(Strict):
    hidden: list[str]
    # Those of them that may be erased once the undo has passed.
    erasable: list[str]


class ShowResult(Strict):
    shown: list[str]


class EraseResult(Strict):
    erased: list[str]
    # Asked for, but left as they are: official, reviewed or not hidden.
    kept: list[str]


class Grade(Strict):
    """One horizon's grade under one version of the grading rules (item 48)."""

    horizon_months: int
    graded_at: str
    grading_version: int
    start_price: float | None
    hit: bool | None
    excess: float | None
    company_return: float | None
    end_date: str | None
    inside_range: bool | None


class PredictionSummary(Strict):
    prediction_id: str
    cik: int
    ticker: str
    run_at: str
    rating: str
    bear: float | None
    base: float | None
    bull: float | None
    grades: list[Grade]
    # For the log's filters and good-pick checks (docs/superpowers/specs/
    # 2026-11-08-prediction-log-page-design.md). `price` is the newest stored close in the
    # prediction's shares (a split since is undone), so it compares with bear, base and bull.
    name: str | None = None
    sector: str | None = None
    share_class: str = ""
    score: float | None = None
    probability: float | None = None
    uncertainty: str | None = None
    report_id: str | None = None
    price: float | None = None
    price_date: str | None = None
    # The close the report was priced at (companies.report_close), also in the prediction's
    # shares, and its day: the log's move since the report is `price` over this, less one.
    report_price: float | None = None
    report_price_date: str | None = None
    # It could not be graded at 12 months, and its batch is judged without it
    # (grading.is_left_out). Worked out each time, never stored.
    left_out: bool = False


class Margin(Strict):
    """A figure with the low and high end of its 95% margin of error. All are fractions."""

    value: float
    low: float
    high: float


class LogSpan(Strict):
    """One batch's totals at 3, 6 or 12 months. A figure with nothing behind it is None."""

    months: int
    graded: int
    hit_rate: Margin | None
    # What random ratings and "always Hold" scored on the same grades. They have no margin.
    random_ratings: float | None
    always_hold: float | None
    # The average gap to the peers, and to the S&P 500 fund.
    buys_vs_peers: Margin | None
    sells_vs_peers: Margin | None
    buys_minus_sells: Margin | None
    buys_vs_fund: Margin | None
    sells_vs_fund: Margin | None
    # How often the price ended inside the report's range, and how often it aims to.
    range_coverage: Margin | None
    range_aim: float
    # At 12 months only: whether that share is within its mark.
    range_in_band: bool | None


class LogBatch(Strict):
    """The predictions made under one method version in one half-year, each company's first."""

    method_code_version: int
    half_year: str
    start_date: str
    predictions: int
    # How many of its Buys and Sells have a 12-month gap to peers.
    buys: int
    sells: int
    left_out: int
    result: Literal["Pending", "Not judged", "Passes", "Fails", "Unclear"]
    line: str
    note: str | None
    spans: list[LogSpan]


class LogTotals(Strict):
    """The prediction log's label and each batch's result and totals, newest batch first."""

    label: Literal[
        "Too early to tell",
        "Works so far",
        "Works so far, after a failed batch",
        "Does not work",
        "Cannot tell yet",
    ]
    why: str
    batches: list[LogBatch]


class PriceLine(Strict):
    cik: int
    # Total-return index from 100 on `dates` (None before its first close).
    total: list[float | None]


class PredictionPrices(Strict):
    dates: list[str]
    spy: list[float | None]
    series: list[PriceLine]


class ReviewResult(Strict):
    review_id: str


class RereadResult(Strict):
    deleted: int


class GradeResult(Strict):
    graded: int
    note: str | None = None


class CancelSafetyCheckResult(Strict):
    """cancel_safety_check's answer: True when a check was running, and stops after the call in
    progress."""

    stopping: bool


class Service(Strict):
    name: str
    key: str
    cost: str
    sent: str


class LockdownState(Strict):
    """One AI tool's last lock-down check (Technical Plan §4)."""

    version: str | None
    passed: bool
    form: str | None
    checked_at: str | None
    blocked_reason: str | None


class PriceDownload(Strict):
    """The one-time background download of 14 months of prices for every S&P 500 company
    (server._prices_job), as Settings shows it.

    - no_key: it starts once a Massive key is saved.
    - downloading: under way; `days_done` of `days_total` trading days so far, when known.
    - paused: it waits while `paused_for` runs (a report, grading, a full price history
      download, or a safety check), then goes on.
    - stopped: it stopped (`stopped_because`, in plain words) and starts again the next time
      the app opens.
    - off: switched off with `set-setting prices_backfill off`.
    - waiting: not running now; it starts the next time the app opens.
    - done: finished; `companies_ready` of `companies` have the whole 14 months.
    """

    # Titled, so the generated TypeScript keeps `State` for a run's progress.
    state: Literal["no_key", "downloading", "paused", "stopped", "off", "waiting", "done"] = Field(
        title="DownloadState"
    )
    days_done: int | None = None
    days_total: int | None = None
    paused_for: Literal["report", "grading", "history", "safety"] | None = None
    stopped_because: str | None = None
    # S&P 500 companies (SPY isn't counted) with 14 months up to the newest stored session.
    companies_ready: int
    companies: int


class SafetyRunning(Strict):
    """The safety check under way (get_settings), so a window that reloads mid-check shows the
    real count: `n` of `total` calls done, since `started_at`."""

    # Titled, so the generated TypeScript names of the safety notes' fields stay put.
    tool: Literal["claude", "codex"] = Field(title="RunningTool")
    n: int = Field(title="RunningN")
    total: int = Field(title="RunningTotal")
    started_at: str


class SettingsResult(Strict):
    # "locked": macOS wouldn't hand the stored key over this session (its Keychain question was
    # answered no, or the Keychain is locked).
    keys: dict[str, Literal["set", "missing", "locked"]]
    # Stored keys their service refused on the last call that used them (Settings, home).
    rejected_keys: list[str]
    raw_bytes: int
    raw_cap: float
    backup_dir: str
    backup_in_icloud: bool
    primary_tool: str | None
    sec_contact_email: str | None
    goal1_round: int
    # The `author_tools` setting: on shows the Goal 1 round and the Alpha Vantage key row, parts
    # of Settings meant only for Tearsheet's author (launch-readiness S3). Off for everyone else.
    author_tools: bool = False
    setup_done: bool
    fred_skipped: bool
    services: list[Service]
    price_download: PriceDownload
    lockdown: dict[str, LockdownState] = {}
    # Set while a safety check runs, None otherwise.
    safety_running: SafetyRunning | None = None
    # Mac notifications for watchlist alerts.
    watch_notifications: bool = True
    # Where analyst ratings come from; off until one is chosen.
    analyst_source: Literal["off", "helper", "massive"] = "off"


# --- the watchlist's results (watchlist.py) -----------------------------------------------------


class WatchList(Strict):
    list_id: int
    name: str = Field(title="WatchName")
    position: int
    # Companies in it.
    count: int
    # Its companies, by CIK, in their saved order.
    ciks: list[int]


class WatchAlertSettings(Strict):
    range: bool
    trigger: bool
    # A fraction (0.1 is 10%); None is off.
    move: float | None
    age: bool


class WatchLevels(Strict):
    """The company's newest report on show (hidden reports left out, as in the sidebar), every
    price in the last close's shares: a split since the report divides them."""

    # None when the levels come from an official prediction with no report on show.
    report_id: str | None
    report_date: str
    # The close the report was priced at.
    price_date: str
    official: bool
    rating: Literal["Buy", "Hold", "Sell"] | None
    # A red flag holds the rating at Hold.
    capped: bool
    report_price: float | None
    bear: float | None
    base: float | None
    bull: float | None
    buy_trigger: float | None
    sell_trigger: float | None
    # False: "not reachable by price alone"; None: no trigger (rating withheld, no valuation).
    buy_reachable: bool | None
    sell_reachable: bool | None
    score_percentile: int | None
    uncertainty: str | None
    source: Literal["run", "parsed", "prediction"]


class WatchReason(Strict):
    """Why a row is worth a look now, in a sentence the engine writes."""

    kind: Literal[
        "outside",
        "trigger",
        "near_trigger",
        "moved",
        "slot_open",
        "no_report",
        "stale",
        "left_index",
    ]
    text: str


class WatchRow(Strict):
    cik: int
    ticker: str = Field(title="WatchTicker")
    name: str = Field(title="WatchCompany")
    sector: str | None = Field(default=None, title="WatchSector")
    # The live lists it is in, by list_id.
    lists: list[int]
    added_at: str
    # In the bundled S&P 500 list.
    in_index: bool
    price: float | None
    price_date: str | None
    # Only when it is the session just before `price_date`.
    previous_close: float | None
    # The price is older than the session before the last completed one.
    stale: bool
    levels: WatchLevels | None
    # 0.05 is 5% up from the close the report was priced at, splits taken out.
    since_report: float | None
    # The move in a sentence (move_note.py): "Up 23.1% in the 4 days since the 7 Nov 2026
    # report, 19.8 points ahead of the S&P 500. The move is in line with its Buy rating."
    move_note: str | None
    # The move since the report at each close from it, 0 first: at most 40 points.
    since_path: list[float]
    # base / price - 1.
    to_base: float | None
    # (price - bear) / (bull - bear): below 0 or above 1 is outside the range.
    range_position: float | None
    outside: Literal["below", "above"] | None
    # The rating-change price the price is past now, if any.
    trigger_side: Literal["buy", "sell"] | None
    # When a new report would be an official prediction (ISO, UTC); None with no prediction.
    official_from: str | None
    slot_open: bool
    report_age_days: int | None
    # In the report line now.
    queued: Literal["waiting", "writing"] | None
    # The newest Dig deeper take's time (ISO, UTC), and its place in the take line now.
    take_at: str | None
    take_queued: Literal["waiting", "writing"] | None
    note: str
    alerts: WatchAlertSettings
    # Alerts that fired and haven't been seen.
    unseen: int
    reasons: list[WatchReason]


class WatchCounts(Strict):
    watched: int
    # Companies with alerts not yet seen.
    needs_look: int
    no_report: int


class WatchPage(Strict):
    lists: list[WatchList]
    rows: list[WatchRow]
    counts: WatchCounts
    # The newest stored close (SPY's).
    as_of: str | None
    # A sentence when prices aren't being kept current (no Massive key, the download off).
    prices_note: str | None


class WatchSkip(Strict):
    query: str
    reason: str
    kind: Literal["unknown", "twice", "in_list"]


class WatchAdded(Strict):
    cik: int
    ticker: str = Field(title="WatchTicker")
    name: str = Field(title="WatchCompany")
    # Set when the class typed isn't the rated one: "GOOG is followed as Alphabet, priced as GOOGL."
    note: str | None = None


class WatchAdd(Strict):
    list: WatchList
    added: list[WatchAdded]
    skipped: list[WatchSkip]


class WatchRemoved(Strict):
    removed: list[WatchItemBack]


class WatchDeleted(Strict):
    list_id: int
    # Companies in no other live list, and those of them with a note.
    leaving: list[int]
    with_notes: list[int]


class WatchNoteSaved(Strict):
    cik: int
    note_at: str


class WatchEvent(Strict):
    event_id: int
    cik: int
    ticker: str = Field(title="WatchTicker")
    kind: Literal["range", "trigger_buy", "trigger_sell", "move", "age"]
    side: str
    close_date: str
    price: float | None
    level: float | None
    # Written by the engine, so the page, the history and the Mac notification say the same.
    text: str
    created_at: str
    seen: bool


class WatchPrices(Strict):
    dates: list[str]
    # In today's shares.
    close: list[float]


# --- notifications ----------------------------------------------------------------------------


class Hello(Strict):
    engine_version: str
    protocol_version: int = PROTOCOL_VERSION
    methodology_hash: str
    method_code_version: int


class KeyChecked(Strict):
    proof: str


class SafetyStarted(Strict):
    started: bool


class SafetyProgress(Strict):
    tool: Literal["claude", "codex"]
    n: int
    total: int
    name: str
    ok: bool


class SafetyDone(Strict):
    tool: Literal["claude", "codex"]
    passed: bool
    reason: str | None = None
    # False when the check stopped part way (a usage limit, a sign-out, a crash) and so gave
    # no verdict: the app shows it as not finished, not as failed.
    finished: bool = True


class Progress(Strict):
    run_id: str
    step: int
    step_name: str
    state: Literal["started", "done", "skipped", "retrying", "failed"]


class Tally(Strict):
    """A run's live counts, for the app's progress screen while a report is written. A field
    stays empty until the run gets to it; each note carries the whole tally so far."""

    # Each step's usual time in seconds, from the last few finished runs (empty before the
    # first); the app paces its progress bars and time left by them.
    typical: dict[str, float] | None = None
    # The AI tool that writes the sections, and the other tool that checks them (empty when
    # only one is connected: the writer then checks itself, in a fresh session).
    writer: str | None = None
    checker: str | None = None
    # How many AI calls run at a time (config.AI_CALLS_IN_PARALLEL).
    parallel: int | None = None
    # Step 2: the company and its peers, and what is downloading now.
    companies: int | None = None
    fetching: (
        Literal["prices", "facts", "filings", "peer filings", "rates", "insider trades"] | None
    ) = None
    prices: bool | None = None
    facts: int | None = None
    filings: int | None = None
    rates: bool | None = None
    insider: int | None = None
    # Steps 6 and 8: the company's peer score (a percentile) and its rating.
    score: float | None = None
    rating: str | None = None
    # Step 9: articles downloaded.
    articles: int | None = None
    # Steps 10, 11 and 13: the AI calls done out of all, 5 at a time, and the evidence and
    # claims they found or kept. Step 10's reads start in step 2, as each filing arrives.
    reads_done: int | None = None
    reads_total: int | None = None
    evidence: int | None = None
    sections_done: int | None = None
    sections_total: int | None = None
    checks_done: int | None = None
    checks_total: int | None = None
    claims_kept: int | None = None
    claims_removed: int | None = None
    # The sources, sections or checks under way now, by name.
    now: list[str] | None = None


class RunTally(Strict):
    run_id: str
    tally: Tally


class ReportReady(Strict):
    run_id: str
    report_id: str


class RunFailedNote(Strict):
    run_id: str
    step: str | None
    message: str
    code: Literal[
        "NOT_COVERED",
        "RUN_IN_PROGRESS",
        "NO_TOOL",
        "NOT_RESUMABLE",
        "USAGE_LIMIT",
        "AUTH_EXPIRED",
        "LOCKDOWN_FAILED",
        "AI_UNAVAILABLE",
        "BUDGET_EXHAUSTED",
        "SEC_BLOCKED",
        "ENGINE_ERROR",
        # A test copy's report, which ends before any data or AI call (first-run design §6).
        "TEST_COPY",
    ]
    reset_at: str | None = None
    fix_command: str | None = None
    # Whether Resume can carry the run on: a stopped run can, a failed one (network loss, SEC
    # blocking, any engine error) or a test copy's can't, and starts again instead.
    resumable: bool = False


class SectionStatus(Strict):
    """One section of a company's report, as an update would find it today: when its text was
    written, whether it is out of date and why, the version it would be carried from, and the AI
    calls its rewrite takes (its new filings' reads included)."""

    key: SectionName
    title: str
    written_at: str | None
    out_of_date: bool
    why: str
    from_report_id: str | None
    calls: int


class LineItem(Strict):
    """One company in the line."""

    ticker: str
    name: str
    # Whether a rated report would be its official prediction (none in the last 30 days).
    official: bool
    run_id: str | None = None
    # Once finished: ready, stopped (the report so far was saved), failed or cancelled.
    outcome: Literal["ready", "stopped", "failed", "cancelled"] | None = None
    report_id: str | None = None
    code: str | None = None
    message: str | None = None
    # Once finished: whether Resume can carry its run on (RunFailedNote.resumable).
    resumable: bool | None = None
    # A full report, or an updated version of the company's newest report. Its own title, so
    # the generated TypeScript names of the other `kind` fields stay put.
    kind: Literal["full", "update"] = Field(default="full", title="LineKind")
    # An update's sections to rewrite, exactly ([] = the numbers only); None rewrites whatever
    # is out of date when its turn comes. Its own title, as `kind`'s.
    sections: list[SectionName] | None = Field(default=None, title="LineSections")
    # An update's sections as the plan's SEC check found them, in report order.
    statuses: list[SectionStatus] | None = None
    # About how many AI calls the update takes, and the most it could take: with one skeptic
    # check and a rewrite per carried section, if the rating changes.
    calls: int | None = None
    calls_max: int | None = None


class LineSkip(Strict):
    """A company left out of the line, and why. `kind` groups them: not found, listed twice,
    already in the line, it has a report (Leave out), it is up to date (an update with nothing
    out of date and no official slot open), or SEC's filing list didn't answer for it."""

    query: str
    reason: str
    # The take line's (dig/take_line.py): no_report, it needs a report to dig from; recent, a
    # take from the last few days.
    kind: Literal[
        "unknown",
        "twice",
        "in_line",
        "has_report",
        "up_to_date",
        "unchecked",
        "recent",
        "no_report",
    ]


class LinePause(Strict):
    """Why the line waits: a problem that would stop every report after it, REOPENED when
    Tearsheet opened again with reports waiting, or SCHEDULED until the time Liam chose."""

    code: str
    message: str
    reset_at: str | None = None
    fix_command: str | None = None
    # The stopped report that Resume carries on with, if there is one. A report that failed
    # and can't resume has none: Carry on writes it again first, then the rest.
    run_id: str | None = None
    # When the line carries on by itself (ISO, UTC): a usage limit's reset (USAGE_LIMIT), the
    # plan's 5-hour window past 80% (USAGE_HIGH), or the time Liam chose (SCHEDULED). None: it
    # waits for Liam, as after the weekly window passes 80% (USAGE_WEEK) or Tearsheet opening
    # again.
    wait_until: str | None = None
    # The plan's usage behind a USAGE_HIGH or USAGE_WEEK pause, 0 to 1; None when the AI tool
    # only warned.
    used: float | None = None


class LineTypical(Strict):
    """One of Liam's reports, as his latest finished runs went (their median). `code_seconds`:
    the time of its steps that make no AI call, which an update runs too (None until those runs
    recorded their step times)."""

    seconds: int
    ai_calls: int
    runs: int
    code_seconds: int | None = Field(default=None, title="LineCodeSeconds")


class LineState(Strict):
    """The line now; also the `line_changed` notification."""

    waiting: list[LineItem]
    # The report being written, the first of them; `together` has them all, first started first.
    writing: LineItem | None
    together: list[LineItem] = Field(default_factory=list, title="LineTogether")
    # How many the line writes side by side at most, for the time left.
    side_by_side: int = Field(default=1, title="LineSideBySide")
    # What this line has finished so far, in order, for its Done list.
    finished: list[LineItem]
    paused: LinePause | None
    # How long a report usually takes, for the time left; None until a few have finished.
    typical: LineTypical | None = None
    # When the plan's usage has surely reset (ISO, UTC: a little past the reset the AI tool last
    # gave), for starting a line then. None when the tool hasn't said, or that time has passed.
    # The take line leaves it out.
    usage_resets_at: str | None = Field(default=None, title="LineUsageResetsAt")


class LineGroup(Strict):
    name: str
    count: int


class GroupCompany(Strict):
    """A company in the S&P 500 and the quick adds it is in, for the globe on the New report
    page, which lights up the companies of the list Liam points at."""

    ticker: str = Field(title="GroupCompanyTicker")
    cik: int = Field(title="GroupCompanyCik")
    name: str = Field(title="GroupCompanyName")
    sector: str = Field(title="GroupCompanySector")
    # Its share of the index (its share classes together), for the size of its dot.
    weight: float = Field(title="GroupCompanyWeight")
    # "all" and its sector go without saying, so neither is named here.
    groups: list[Literal["rest", "out_of_date", "watchlist", "peers"]] = Field(
        title="GroupCompanyGroups"
    )


class LineGroups(Strict):
    """The line's quick adds, with how many companies each holds."""

    all: int
    # Companies without a finished report yet.
    rest: int
    sectors: list[LineGroup]
    # Companies with a finished report that something is out of date in, as far as the stored
    # reports say without asking SEC: a section past its age (News 7 days, Industry trends 90),
    # written with an older prompt, written in no version, or with a confirmed error; or an
    # official slot open. A newer filing needs SEC's list: the plan's check gives the exact
    # count. Its own title, so the generated TypeScript names of other fields stay put.
    out_of_date: int = Field(default=0, title="LineOutOfDate")
    # The watchlist's companies, over all its lists.
    watchlist: int = Field(default=0, title="LineWatchlist")
    # Peers (peers.py) of the companies with a finished report that have none themselves.
    peers: int = Field(default=0, title="LinePeers")
    # Every company, largest weight first, with the quick adds it is in.
    companies: list[GroupCompany] = Field(default_factory=list, title="LineCompanies")


class SlotDay(Strict):
    """A day official predictions open again: `count` companies' 30 days end on `day` (ISO, on
    the Mac's calendar)."""

    day: str = Field(title="SlotDayDay")
    count: int = Field(title="SlotDayCount")


class LinePlan(Strict):
    """plan_line's and add_to_line's answer: the companies found, those left out, and the line."""

    items: list[LineItem]
    skipped: list[LineSkip]
    line: LineState
    # When official slots open again for the companies planned that won't be official now
    # (entries and those left out alike), soonest first.
    next_slots: list[SlotDay] = Field(default_factory=list, title="LineNextSlots")


class PlanProgress(Strict):
    """The `plan_progress` notification: plan_line's or add_to_line's SEC check of each
    company with a report, `done` of `total`."""

    done: int
    total: int


class WatchChanged(Strict):
    """After an alert check that changed something: the new alerts and the counts."""

    events: list[WatchEvent]
    counts: WatchCounts
    # Whether the app shows a Mac notification (the watch_notifications setting).
    notify: bool


# --- Dig deeper (dig/) -------------------------------------------------------------------------
# Every part of a snapshot has a state: "ok" (fresh), "stale" (carried from an earlier snapshot,
# since the refresh couldn't reach its source; `as_of` is that snapshot's time), "off" (no key,
# or not on the plan) or "down" (failed, with no earlier copy). `note` says why when not ok.

DigPartState = Literal["ok", "stale", "off", "down"]


class DigHeader(Strict):
    cik: int
    ticker: str
    name: str
    sector: str | None
    close: float | None
    close_date: str | None
    # The move from the close the report (or prediction) was priced at, splits taken out.
    since_report: float | None
    # When the report (or prediction) was made.
    made_at: str | None
    # The report's levels in the last close's shares; from the prediction when no report is on
    # show (no triggers then).
    levels: WatchLevels | None


class DigReturn(Strict):
    """Total return (splits and dividends) over one period to the snapshot's close."""

    period: Literal["1M", "3M", "6M", "12M"]
    stock: float | None
    sector_median: float | None
    spy: float | None


class DigSector(Strict):
    state: DigPartState
    note: str | None
    as_of: str | None
    sector: str | None
    # Members in the equal-weighted line; those without a year of closes are left out of it.
    members: int
    left_out: int
    dates: list[str]
    # Each line is 100 at the first date.
    stock: list[float | None]
    sector_line: list[float | None]
    spy: list[float | None]
    returns: list[DigReturn]
    # The stock's 12-month rank among the members with a 12-month return; 1 is best.
    rank: int | None
    rank_of: int | None


class DigMarket(Strict):
    state: DigPartState
    note: str | None
    as_of: str | None
    spy_12m: float | None
    volatility_percentile: float | None
    # Whether the method's momentum scaling would be on today (methodology item 26).
    scaling_on: bool | None
    scaling_note: str | None


class DigRate(Strict):
    id: str
    label: str
    value: float
    date: str


class DigRates(Strict):
    state: DigPartState
    note: str | None
    as_of: str | None
    rates: list[DigRate]


class DigColumn(Strict):
    key: str
    label: str


class DigPeerRow(Strict):
    cik: int
    ticker: str
    name: str
    is_company: bool
    # The report run's stored numbers, by DigColumn key ("as of the report").
    numbers: dict[str, float | None]
    # The composite percentile in the group, recomputed from the run's stored numbers.
    score: float | None
    # The member's newest official prediction made before the snapshot.
    rating: Literal["Buy", "Hold", "Sell"] | None
    rated_at: str | None
    since_report: float | None
    return_12m: float | None


class DigPeers(Strict):
    state: DigPartState
    note: str | None
    as_of: str | None
    run_id: str | None
    report_date: str | None
    price_date: str | None
    columns: list[DigColumn]
    # The company first, then its peers by score, highest first.
    rows: list[DigPeerRow]
    # The peers' medians, by column key plus score, since_report and return_12m.
    median: dict[str, float | None]
    recomputed_note: str | None


class DigOurs(Strict):
    bear: float | None
    base: float | None
    bull: float | None
    buy_trigger: float | None
    sell_trigger: float | None


class DigAnalysts(Strict):
    state: DigPartState
    note: str | None
    as_of: str | None
    view: ReportAnalysts | None
    ours: DigOurs | None


class DigTradeSide(Strict):
    trades: int
    people: int
    shares: float
    # Shares times price, where a filing gives both.
    value: float


class DigTrade(Strict):
    owner: str
    date: str
    code: Literal["P", "S"]
    shares: float | None
    price: float | None


class DigInsiders(Strict):
    state: DigPartState
    note: str | None
    as_of: str | None
    days: int
    buys: DigTradeSide | None
    sells: DigTradeSide | None
    rows: list[DigTrade]
    # Insiders who bought in the window and don't buy in that month every year.
    routine_free_buyers: list[str]


class DigNewsItem(Strict):
    title: str
    publisher: str
    published: str
    url: str
    # Only https links to sites on the news allowlist open.
    openable: bool
    tone: Literal["positive", "neutral", "negative"] | None
    tone_why: str | None


class DigTone(Strict):
    positive: int
    neutral: int
    negative: int
    unknown: int


class DigNews(Strict):
    state: DigPartState
    note: str | None
    as_of: str | None
    since: str | None
    items: list[DigNewsItem]
    tone: DigTone
    source: str


class DigSource(Strict):
    part: str
    name: str
    state: DigPartState
    as_of: str | None


class DigSnapshot(Strict):
    """One saved snapshot (dig_snapshots.json). Write-once."""

    snapshot_id: str
    cik: int
    created_at: str
    close_date: str | None
    # The report on show and its run (the prediction's run when its report is hidden).
    report_id: str | None
    run_id: str | None
    versions: dict[str, str | int]
    header: DigHeader
    sector: DigSector
    market: DigMarket
    rates: DigRates
    peers: DigPeers
    analysts: DigAnalysts
    insiders: DigInsiders
    news: DigNews
    sources: list[DigSource]


class DigPage(Strict):
    """get_dig_deeper's and refresh_dig_deeper's answer: the newest snapshot, if any."""

    cik: int
    ticker: str
    name: str
    # A report on show or an official prediction to dig from.
    has_report: bool
    snapshot: DigSnapshot | None
    # How many earlier snapshots are saved.
    older: int
    refreshing: bool
    # The newest snapshot was built from an earlier report than the one on show now (a new
    # report since): the app fetches today's numbers again at once.
    report_changed: bool


# --- Dig deeper's AI take (dig/take.py) --------------------------------------------------------
# Five answers to one investor checklist and a Next move. Every sentence passed the code checks
# (and the skeptic, unless `checked_by` is "code"); its figures were filled in by code.


class TakeCitation(Strict):
    id: str
    # "Report source: Item 7", "Tearsheet data: Sector", "News: Example Wire, Nov 16".
    label: str
    text: str
    # A link that opens (an allowlisted news article, a filing); None otherwise.
    url: str | None


class TakeSentence(Strict):
    id: str
    text: str
    stance: Literal["positive", "negative", "neutral"]
    # The skeptic's tone note, shown beside the sentence.
    note: str | None
    citations: list[TakeCitation]


class DigTakeAnswer(Strict):
    key: Literal["business", "price", "risks", "backdrop", "sell"]
    question: str
    # Empty when no sentence on this question passed the checks.
    sentences: list[TakeSentence]


class DigNextMove(Strict):
    # Written by code from the report's numbers: "Our numbers turn Buy at $238.00".
    price_line: str
    close_line: str | None
    check_first: list[TakeSentence]
    proven_wrong: list[TakeSentence]


class DigTakeRemoved(Strict):
    id: str
    text: str
    reasons: list[str]


class DigTake(Strict):
    """One saved take (dig_takes.json). Write-once."""

    take_id: str
    cik: int
    snapshot_id: str
    report_id: str | None
    created_at: str
    # The AI tool that wrote it, by name.
    writer: str
    # "other": the other AI tool checked it (`checker`); "self": a fresh session of the writer;
    # "code": only the code checks ran (the check couldn't).
    checked_by: Literal["other", "self", "code"]
    checker: str | None
    versions: dict[str, str | int]
    answers: list[DigTakeAnswer]
    next_move: DigNextMove
    removed: list[DigTakeRemoved]
    rewritten: bool
    notes: list[str]
    # Removed sentences by the stance the writer gave them.
    direction_split: dict[str, int]


TakeStep = Literal["refreshing", "writing", "checking", "rewriting", "saving"]


class TakeRunning(Strict):
    take_id: str
    cik: int
    ticker: str
    step: TakeStep


class TakeList(Strict):
    """list_takes's answer: the company's takes, newest first, the take being written now (any
    company's), and why a take can't start now (None when it can)."""

    cik: int
    takes: list[DigTake]
    running: TakeRunning | None
    blocked: str | None


class TakeStarted(Strict):
    take_id: str
    cik: int


class TakeProgress(Strict):
    take_id: str
    cik: int
    step: TakeStep


class TakeDone(Strict):
    """The take ended: saved, or not, with the reason (the protocol's error code)."""

    take_id: str
    cik: int
    saved: bool
    code: str | None
    message: str | None
    reset_at: str | None


# --- Ask (chat/) ---------------------------------------------------------------------------------


class AskLink(Strict):
    """A filing passage one of a report section's sentences rests on."""

    id: str
    text: str
    url: str


class AskSource(Strict):
    """What a line of an answer rests on, as it was read then."""

    id: str
    # report: a section of a saved report; figures: numbers code looked up; passage: a filing's.
    kind: Literal["report", "figures", "passage"]
    title: str
    text: str
    url: str | None
    date: str | None
    report_id: str | None
    section: str | None
    links: list[AskLink]


class AskSeries(Strict):
    name: str
    ticker: str | None = None
    # (date, value), oldest first.
    points: list[tuple[str, float]]


class AskMark(Strict):
    """A day marked on a price chart: a report's, with its rating."""

    date: str
    label: str


class AskBar(Strict):
    label: str
    value: float | None
    text: str


class AskRange(Strict):
    """A company's 12-month range beside its price."""

    ticker: str
    name: str
    price: float
    low: float
    middle: float
    high: float


class AskBlock(Strict):
    """A chart, table or filing page in an answer. Code made it; the app draws it."""

    id: str
    # ranges: `ranges`. score_parts: a table whose cells are 0 to 100, higher is better.
    kind: Literal["table", "line", "bars", "ranges", "score_parts", "passage"]
    title: str
    note: str | None
    # How values read: price, percent, amount, ratio or number.
    unit: str | None
    source_ids: list[str]
    columns: list[str]
    rows: list[list[str]]
    series: list[AskSeries]
    marks: list[AskMark]
    bars: list[AskBar]
    # Each row's ticker, for its colour, in a table of companies.
    tickers: list[str]
    ranges: list[AskRange]
    # A filing passage's words.
    text: str | None


class AskLine(Strict):
    """One line of an answer, shown once its checks pass."""

    n: int
    # fact: cites sources. general: an explanation, shown under "General explanation, not from
    # your data". say: ordinary chat, from the AI. missing: something not found. note: the app's own words. show: places `block`.
    # head: a heading. gap: a place kept, only while the answer is made; a later note with the
    # same `n` fills it.
    kind: Literal["fact", "general", "say", "missing", "note", "show", "head", "gap"]
    # **Two stars** round the words in bold.
    text: str
    sources: list[str]
    block: str | None
    # lead: the answer itself. point: one of a list, `label` in bold before it. small: small print.
    style: Literal["lead", "point", "small"] | None
    label: str | None


class AskAnswer(Strict):
    """An answer as it was shown (chat_messages.answer_json)."""

    lines: list[AskLine]
    sources: list[AskSource]
    blocks: list[AskBlock]
    # What was looked through, a sentence each.
    searched: list[str]
    # Lines left out because they didn't pass the checks.
    left_out: int
    # The second check: none (Fast, or code wrote the answer), done, or failed (it couldn't run).
    check: Literal["none", "done", "failed"]
    by_ai: bool
    # chat: ordinary chat. out_of_scope: only in answers saved before there was any.
    kind: Literal["data", "general", "advice", "chat", "out_of_scope"]
    made_at: str
    # Fast couldn't answer from what it read: the app offers In depth.
    offer_depth: bool
    # Questions to ask next.
    next: list[str]
    # Why it ended early, in plain words.
    error: str | None


AskStatus = Literal["running", "done", "stopped", "failed"]


class ChatMessage(Strict):
    message_id: str
    asked_at: str
    question: str
    mode: AskMode
    skill: str | None
    # What was typed with a skill, so "Try again" can ask it the same way.
    subject: str | None
    status: AskStatus
    companies: list[int]
    answer: AskAnswer | None


class Chat(Strict):
    chat_id: str
    title: str
    created_at: str
    updated_at: str
    messages: list[ChatMessage]


class ChatRow(Strict):
    chat_id: str
    title: str
    created_at: str
    updated_at: str
    questions: int
    pinned: bool


class AskStarted(Strict):
    chat_id: str
    message_id: str


class ChatList(Strict):
    """Every chat, the last used first, and the question being answered."""

    chats: list[ChatRow]
    running: AskStarted | None


class AskSkill(Strict):
    """A ready-made question."""

    id: str
    title: str
    about: str
    # How many companies it takes.
    least: int
    most: int
    # What to type with it ("What to search for"), or None.
    subject: str | None


class AskState(Strict):
    """get_ask's answer: what Ask can do now."""

    skills: list[AskSkill]
    running: AskStarted | None
    # Why a question can't be asked now, or None.
    blocked: str | None
    # In depth, past 80% of the plan's 5-hour window: said before it starts.
    usage: str | None
    # Whether every stored filing can be searched yet.
    search_ready: bool


class AskStep(Strict):
    chat_id: str
    message_id: str
    step: Literal["understand", "download", "look", "write", "check"]
    text: str


class AskLineNote(Strict):
    """A new line, with the sources and the block it uses."""

    chat_id: str
    message_id: str
    line: AskLine
    sources: list[AskSource]
    block: AskBlock | None


class AskStruck(Strict):
    """The second check struck a line out. A new line with the same `n` puts it right."""

    chat_id: str
    message_id: str
    n: int
    reason: str


class AskCleared(Strict):
    """Every line is taken back, because the AI's call broke the rules. Code's own are sent again."""

    chat_id: str
    message_id: str


class AskDone(Strict):
    """The question ended. `answer` replaces what was shown."""

    chat_id: str
    message_id: str
    status: Literal["done", "stopped", "failed"]
    code: str | None
    message: str | None
    reset_at: str | None
    answer: AskAnswer


ALL_MODELS: tuple[type[BaseModel], ...] = (
    *METHODS.values(),
    AskSource,
    AskBlock,
    AskLine,
    AskAnswer,
    Chat,
    ChatList,
    AskStarted,
    AskState,
    AskStep,
    AskLineNote,
    AskStruck,
    AskCleared,
    AskDone,
    DigSnapshot,
    DigPage,
    DigTake,
    TakeList,
    TakeStarted,
    TakeProgress,
    TakeDone,
    Candidate,
    RunStarted,
    Ok,
    ReportBar,
    KeyRow,
    KeyGroup,
    KeyNumbers,
    ReportResult,
    CompanyRow,
    SearchHit,
    FilingMark,
    PriceRange,
    ChartSeries,
    FetchHistoryResult,
    FactorItem,
    PeerValue,
    MetricItem,
    MethodItem,
    Mark,
    Band,
    ReturnRow,
    ReturnSpan,
    RedFlagItem,
    EconomyItem,
    Slice,
    Ring,
    ReportTable,
    ReportNumbers,
    AnalystSides,
    AnalystTargets,
    AnalystFirm,
    AnalystChange,
    AnalystCheckRow,
    AnalystCheck,
    ReportAnalysts,
    AnalystSummaryRow,
    AnalystsView,
    ExportResult,
    ExportAllResult,
    ReportSummary,
    Updated,
    HideResult,
    ShowResult,
    EraseResult,
    Grade,
    PredictionSummary,
    Margin,
    LogSpan,
    LogBatch,
    LogTotals,
    PriceLine,
    PredictionPrices,
    ReviewResult,
    RereadResult,
    GradeResult,
    Service,
    CancelSafetyCheckResult,
    LockdownState,
    PriceDownload,
    SafetyRunning,
    SettingsResult,
    KeyChecked,
    SafetyStarted,
    SafetyProgress,
    SafetyDone,
    Hello,
    Progress,
    Tally,
    RunTally,
    ReportReady,
    RunFailedNote,
    SectionStatus,
    LineItem,
    LineSkip,
    LinePause,
    LineState,
    SlotDay,
    LinePlan,
    PlanProgress,
    LineTypical,
    LineGroups,
    WatchList,
    WatchAlertSettings,
    WatchLevels,
    WatchReason,
    WatchRow,
    WatchCounts,
    WatchPage,
    WatchSkip,
    WatchAdded,
    WatchAdd,
    WatchRemoved,
    WatchDeleted,
    WatchNoteSaved,
    WatchEvent,
    WatchPrices,
    WatchChanged,
)


def schema() -> dict[str, Any]:
    """One JSON Schema document with every message, for the TypeScript generator."""
    defs: dict[str, Any] = {}
    for model in ALL_MODELS:
        part = model.model_json_schema(ref_template="#/$defs/{model}")
        defs.update(part.pop("$defs", {}))
        defs[model.__name__] = part
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "TearsheetProtocol",
        "description": f"App-engine protocol, version {PROTOCOL_VERSION}.",
        "$defs": defs,
    }
