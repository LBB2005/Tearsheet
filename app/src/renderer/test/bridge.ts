// A fake of the window's bridge to the engine (preload/index.ts), so the screens can be tested
// without starting the engine. Every call is a vi.fn that answers like the engine would for a
// returning user who has finished setup: two companies with reports, keys added, Claude Code
// signed in with its safety check passed. A test changes what a call answers with the usual
// vi.fn methods (bridge.getSettings.mockResolvedValue(...)), and sends the engine's notes, the
// menu's commands and a report's Flag link with emit, menu and flag.

import type { DownloadNote } from '../../main/downloads'
import { act } from '@testing-library/react'
import { vi, type Mock } from 'vitest'

import type { MenuCommand } from '../../main/menu'
import type { ViewId } from '../../main/navigation'
import type { UpdateStatus } from '../../main/updates'
import type { CallResult, EngineNotification, TearsheetApi, ToolStatus } from '../../preload/api'
import type { InstallProgress, InstallStatus, RunResult } from '../../shared/install'
import type { ChartSeries, CompanyRow, GroupCompany, KeyNumbers, KeyRow, LineGroups, LineItem, LinePlan, LineState, LogBatch, LogSpan, LogTotals, PredictionPrices, PredictionSummary, ReportBar, ReportNumbers, ReportResult, ReportSummary, SearchHit, SettingsResult } from '../../shared/protocol'
import { toolFlags, type ToolCommands, type ToolKind, type ToolState } from '../../shared/tools'
import { analysts } from './analysts'
import { digPage, digSnapshot, takeList } from './dig'
import { WATCH_EVENTS, watchStore } from './watch'

export type FakeBridge = { [K in keyof TearsheetApi]: Mock<TearsheetApi[K]> }

export const ok = <T>(result: T): CallResult<T> => ({ ok: true, result })
export const fail = (message: string, code?: string): CallResult<never> => ({ ok: false, error: { message, code } })

// ---------- what the engine answers with ----------

export const TOOLS: ToolStatus[] = [
  { kind: 'claude', name: 'Claude Code', path: '/Users/test/.local/bin/claude', available: true, version: '2.1.3 (Claude Code)', loggedIn: true, reason: null, state: 'ready', plan: 'max', email: 'liam@example.com' },
  { kind: 'codex', name: 'Codex', path: null, available: false, version: null, loggedIn: null, reason: 'Not found on this Mac', state: 'missing', plan: null, email: null }
]

// A tool as the status read would give it in another state: its state, with `available` and
// `loggedIn` worked out from it as the main process does (shared/tools.ts).
export function inState(tool: ToolStatus, state: ToolState, over: Partial<ToolStatus> = {}): ToolStatus {
  return { ...tool, state, ...toolFlags(state), ...over }
}

// A ToolStatus for each state, for each tool (first-run design item 28): Claude Code at the
// official folder with a Max plan and an email, Codex there too with a ChatGPT sign-in. A missing
// tool has no path or version; a too-old Claude Code is 2.1.300.
function fixtures(kind: ToolKind): Record<ToolState, ToolStatus> {
  const claude = kind === 'claude'
  const base: ToolStatus = {
    kind,
    name: claude ? 'Claude Code' : 'Codex',
    path: `/Users/test/.local/bin/${kind}`,
    version: claude ? '2.1.317 (Claude Code)' : 'codex-cli 0.165.0',
    reason: null,
    plan: claude ? 'max' : null,
    email: claude ? 'you@example.com' : null,
    state: 'ready',
    ...toolFlags('ready')
  }
  const at = (state: ToolState, over: Partial<ToolStatus> = {}): ToolStatus => ({ ...base, state, ...toolFlags(state), ...over })
  return {
    missing: at('missing', { path: null, version: null, plan: null, email: null, reason: 'Not found on this Mac' }),
    too_old: at('too_old', { version: claude ? '2.1.300 (Claude Code)' : 'codex-cli 0.1.0', plan: null, email: null }),
    cant_tell: at('cant_tell', { plan: null, email: null }),
    signed_out: at('signed_out', { plan: null, email: null }),
    api_key: at('api_key', { plan: null, email: null }),
    free_plan: at('free_plan', { plan: 'free' }),
    ready: at('ready')
  }
}

export const CLAUDE: Record<ToolState, ToolStatus> = fixtures('claude')
export const CODEX: Record<ToolState, ToolStatus> = fixtures('codex')
// Both tools at once: a brand-new Mac, and both already set up.
export const NEITHER: ToolStatus[] = [CLAUDE.missing, CODEX.missing]
export const BOTH: ToolStatus[] = [CLAUDE.ready, CODEX.ready]
export const tools = (claude: ToolState, codex: ToolState): ToolStatus[] => [CLAUDE[claude], CODEX[codex]]

// What commandsFor answers for these tools: the sign-in (or the installer, then the sign-in) as
// the main process would build it from TOOLS, joined into one paste command.
export function commands(kinds: ToolKind[]): ToolCommands {
  const steps = kinds.map((tool) => ({ tool, kind: 'signIn' as const, command: tool === 'claude' ? '/Users/test/.local/bin/claude auth login' : '/Users/test/.local/bin/codex login' }))
  return { steps, blocked: [], paste: steps.length ? steps.map((s) => s.command).join(' && ') : null }
}

export function settings(over: Partial<SettingsResult> = {}): SettingsResult {
  return {
    keys: { massive: 'set', fred: 'set', alphavantage: 'missing' },
    rejected_keys: [],
    raw_bytes: 120_000_000,
    raw_cap: 5,
    backup_dir: '/Users/test/Backups/Tearsheet',
    backup_in_icloud: false,
    primary_tool: 'claude',
    sec_contact_email: 'liam@example.com',
    goal1_round: 1,
    setup_done: true,
    fred_skipped: false,
    analyst_source: 'off',
    services: [
      { name: 'SEC EDGAR', key: 'none', cost: 'Free', sent: 'Requests for company filings, with your contact email' },
      { name: 'Massive', key: 'yours', cost: 'Free plan', sent: 'Tickers, for daily prices' }
    ],
    price_download: { state: 'done', companies_ready: 503, companies: 503 },
    lockdown: { claude: { version: '2.1.3', passed: true, form: 'claude -p', checked_at: '2026-11-01T10:00:00Z', blocked_reason: null } },
    ...over
  }
}

// A first-time user: nothing set up yet.
export function freshSettings(over: Partial<SettingsResult> = {}): SettingsResult {
  return settings({ keys: { massive: 'missing', fred: 'missing' }, sec_contact_email: null, primary_tool: null, setup_done: false, lockdown: {}, price_download: { state: 'no_key', companies_ready: 0, companies: 503 }, ...over })
}

// When the fake reports were written: 2 pm on this Mac's clock, so each is on its day ("Nov 5")
// in every time zone the tests run in, as the app shows a report's local day. (A fixed UTC time
// is the next day east of about UTC+10.)
const writtenOn = (month: number, day: number) => new Date(2026, month - 1, day, 14).toISOString()

export const COMPANIES: CompanyRow[] = [
  { cik: 320193, ticker: 'AAPL', name: 'Apple Inc.', report_id: 'r-aapl-2', report_date: '2026-11-05', created_at: writtenOn(11, 5), reports: 2, report_ids: ['r-aapl-2', 'r-aapl-1'], price: 230.1, price_date: '2026-11-06', since_report: 0.012, move_note: 'Up 1.2% in the day since the 5 Nov 2026 report, 0.4 points ahead of the S&P 500. The move is in line with its Buy rating.', rating: 'Buy', official: true, sector: 'Information Technology', pinned: false },
  { cik: 789019, ticker: 'MSFT', name: 'Microsoft Corp', report_id: 'r-msft-1', report_date: '2026-11-03', created_at: writtenOn(11, 3), reports: 1, report_ids: ['r-msft-1'], price: 420.5, price_date: '2026-11-06', since_report: -0.03, move_note: null, rating: 'Hold', official: false, sector: 'Information Technology', pinned: false }
]

export const REPORTS: ReportSummary[] = [
  { report_id: 'r-aapl-2', run_id: 'run-a2', cik: 320193, ticker: 'AAPL', name: 'Apple Inc.', created_at: writtenOn(11, 5), rating: 'Buy', narrative_complete: true, kept_because: 'official' },
  { report_id: 'r-msft-1', run_id: 'run-m1', cik: 789019, ticker: 'MSFT', name: 'Microsoft Corp', created_at: writtenOn(11, 3), rating: 'Hold', narrative_complete: true, kept_because: null },
  { report_id: 'r-aapl-1', run_id: 'run-a1', cik: 320193, ticker: 'AAPL', name: 'Apple Inc.', created_at: writtenOn(10, 1), rating: 'Hold', narrative_complete: true, kept_because: null }
]

export const BAR: ReportBar = { close: 230.1, close_date: '2026-11-06', previous_close: 228.4, rating: 'Buy', capped: false, red_flags: [], range: { bear: 190, base: 250, bull: 290 }, percentile: 72, peers: 38, move_note: 'Up 1.2% in the day since this report, 0.4 points ahead of the S&P 500. The move is in line with its Buy rating.' }

// The Key numbers under the chart, as the engine writes them (key_numbers.py): one row missing
// with its reason, one coloured down, and peer medians where the report has them.
const kr = (key: string, label: string, text: string | null, over: Partial<KeyRow> = {}): KeyRow => ({
  key,
  label,
  text,
  peer_text: null,
  note: text === null ? 'not stored' : null,
  tone: null,
  working: `${label}: the working for ${text ?? 'nothing'}.`,
  ...over
})
export const KEY_NUMBERS: KeyNumbers = {
  close_date: '2026-11-06',
  report_date: '2026-11-05',
  peers: 38,
  groups: [
    {
      key: 'trading',
      name: 'Price and trading',
      summary: '$230.10 · down 9.1% in a year',
      rows: [
        kr('price', 'Price', '$230.10'),
        kr('day_move', 'Day\'s move', '+0.7%', { tone: 'up' }),
        kr('range_52w', '52-week range', '$150 – $266'),
        kr('return_12m', '12-month return', '−9.1%', { tone: 'down', peer_text: '+55.7%' }),
        kr('volume', 'Avg daily volume', '12.3M')
      ]
    },
    {
      key: 'value',
      name: 'Size and value',
      summary: '$3.45T · cheaper than peers on 2 of 3',
      rows: [
        kr('market_value', 'Market value', '$3.45T'),
        kr('enterprise_value', 'Enterprise value', '$3.50T'),
        kr('pe', 'P/E', '19.6×', { peer_text: '32.2×' }),
        kr('ev_ebitda', 'EV / EBITDA', '16.3×', { peer_text: '18.0×' }),
        kr('ev_sales', 'EV / sales', '4.7×', { peer_text: '4.1×' })
      ]
    },
    {
      key: 'profit',
      name: 'Profit and cash',
      summary: '$391.0B revenue · above peers on 2 of 3',
      rows: [
        kr('revenue', 'Revenue', '$391.0B'),
        kr('operating_margin', 'Operating margin', '31.5%', { peer_text: '22.0%' }),
        kr('free_cash_flow', 'Free cash flow', '$108.8B'),
        kr('fcf_yield', 'Free cash flow yield', '3.2%', { peer_text: '2.9%' }),
        kr('return_on_equity', 'Return on equity', null, { note: 'not stored', working: 'Not stored for this report.' })
      ]
    },
    {
      key: 'debt',
      name: 'Debt and safety',
      summary: 'Net debt $30.3B · more debt than peers',
      rows: [
        kr('net_debt', 'Net debt', '$30.3B'),
        kr('net_debt_ebitda', 'Net debt / EBITDA', '0.2×', { peer_text: '0.1×' }),
        kr('interest_cover', 'Interest cover', null, { note: 'no interest found', working: 'No interest expense was found in its SEC filings for the past 12 months, so there is nothing to divide by.' }),
        kr('cash_to_profit', 'Cash flow / profit', '1.2×', { peer_text: '1.2×' }),
        kr('return_on_capital', 'Return on capital', '45.0%', { peer_text: '27.0%' })
      ]
    }
  ],
  source: 'Prices from Massive, figures from SEC filings. Peers: the median of the 38 peers in the report; for the 12-month return, the peer group\'s return with each peer weighted the same.'
}

// The report's HTML names the frame it was asked for, so a test can tell the frames apart.
export function report(reportId: string, opts: { view?: string; side?: string } = {}): ReportResult {
  const row = REPORTS.find((r) => r.report_id === reportId) ?? REPORTS[0]
  const html = `<html><body><h1>${row.ticker} ${opts.view ?? 'summary'} ${opts.side ?? 'text'}</h1><div class="cl"><p>Revenue grew 6% last year.</p><a class="flag" href="tearsheet://flag/c1">Flag</a></div></body></html>`
  return { report_id: row.report_id, run_id: row.run_id, ticker: row.ticker ?? 'AAPL', cik: row.cik, name: row.name, created_at: row.created_at, narrative_complete: true, kept: 41, bar: BAR, key_numbers: KEY_NUMBERS, html }
}

export const HITS: SearchHit[] = [
  { ticker: 'AAPL', name: 'Apple Inc.', sector: 'Information Technology', cik: 320193, report_id: 'r-aapl-2', report_date: '2026-11-05', peer_rule: 'Peers: the S&P 500’s Information Technology companies' },
  { ticker: 'NVDA', name: 'NVIDIA Corp', sector: 'Information Technology', cik: 1045810, report_id: null, report_date: null, peer_rule: null },
  { ticker: 'MSFT', name: 'Microsoft Corp', sector: 'Information Technology', cik: 789019, report_id: 'r-msft-1', report_date: '2026-11-03', peer_rule: null }
]

export function search(query: string): SearchHit[] {
  const q = query.trim().toLowerCase()
  return HITS.filter((h) => h.ticker.toLowerCase().startsWith(q) || h.name.toLowerCase().startsWith(q))
}

export const PREDICTIONS: PredictionSummary[] = [
  { prediction_id: 'p-aapl', cik: 320193, ticker: 'AAPL', run_at: '2026-08-01T14:00:00Z', rating: 'Buy', bear: 190, base: 250, bull: 290, grades: [], name: 'Apple Inc.', sector: 'Information Technology', share_class: '', score: 72, probability: 0.61, uncertainty: 'medium', report_id: 'rep-aapl', price: 212.4, price_date: '2026-11-06' }
]

// The log's label and totals. A span with no grades has no figures.
export const logSpan = (months: number, over: Partial<LogSpan> = {}): LogSpan => ({
  months,
  graded: 0,
  hit_rate: null,
  random_ratings: null,
  always_hold: null,
  buys_vs_peers: null,
  sells_vs_peers: null,
  buys_minus_sells: null,
  buys_vs_fund: null,
  sells_vs_fund: null,
  range_coverage: null,
  range_aim: 0.8,
  range_in_band: null,
  ...over
})
export const logBatch = (over: Partial<LogBatch> = {}): LogBatch => ({
  method_code_version: 5,
  half_year: 'July to December 2026',
  start_date: '2026-11-08',
  predictions: 4,
  buys: 0,
  sells: 0,
  left_out: 0,
  result: 'Pending',
  line: 'Waiting for 4 of 4 12-month grades.',
  note: null,
  spans: [logSpan(3), logSpan(6), logSpan(12)],
  ...over
})
export const logTotals = (over: Partial<LogTotals> = {}): LogTotals => ({ label: 'Too early to tell', why: 'No batch has finished its 12 months yet.', batches: [logBatch()], ...over })

// The log's compare chart: each company's total return and the S&P 500 on the chart's days.
export function comparePrices(ciks: number[]): PredictionPrices {
  const days = chart(30).dates
  return { dates: days, spy: days.map((_, i) => 100 + i * 0.1), series: ciks.map((cik) => ({ cik, total: days.map((_, i) => 100 + i * (cik % 7)) })) }
}

// A year of trading days up to Nov 6, 2026, rising gently, with peers, the S&P 500 and filings.
export function chart(days = 260): ChartSeries {
  const dates: string[] = []
  const at = new Date(Date.UTC(2026, 10, 6))
  while (dates.length < days) {
    const wd = at.getUTCDay()
    if (wd !== 0 && wd !== 6) dates.unshift(at.toISOString().slice(0, 10))
    at.setUTCDate(at.getUTCDate() - 1)
  }
  const close = dates.map((_, i) => 180 + i * 0.2 + Math.sin(i / 7) * 4)
  return {
    dates,
    close,
    volume: dates.map((_, i) => 40_000_000 + (i % 9) * 1_000_000),
    total: close.map((c) => c * 1.01),
    peers: close.map((c) => c * 0.9),
    spy: close.map((c) => c * 2.4),
    filings: [{ date: dates[100], form: '10-Q' }, { date: dates[200], form: '10-K' }],
    trigger: 205,
    range: { bear: 190, base: 250, bull: 290 },
    first_date: dates[0]
  }
}

// A report's numbers for the panel's bigger views, with nothing stored but the ticker.
export function numbers(reportId: string): ReportNumbers {
  return {
    report_id: reportId,
    ticker: 'AAPL',
    score_readout: null,
    factors: null,
    metrics: null,
    methods: null,
    price: null,
    estimate: null,
    range: null,
    returns: null,
    red_flags: null,
    red_flags_readout: null,
    economy: null,
    peer_ratings: null,
    claims: null,
    tables: []
  }
}

// The line (several reports one after another): empty until a test adds to it. The engine says
// how the line changes in line_changed notes, which a test sends with emit.
export const EMPTY_LINE: LineState = { waiting: [], writing: null, finished: [], paused: null, typical: null, usage_resets_at: null }

// The groups to start from: the bundled list's size, its sectors, the companies without a report
// yet, the watchlist's, and the peers of the reports written.
const inGroups = (ticker: string, name: string, sector: string, weight: number, groups: GroupCompany['groups'] = []): GroupCompany => ({ ticker, cik: HITS.find((h) => h.ticker === ticker)?.cik ?? 1000 + Math.round(weight * 100), name, sector, weight, groups })

// A few of the companies, for the globe (home/Globe.tsx): the counts below are the whole index's.
export const GROUP_COMPANIES: GroupCompany[] = [
  inGroups('NVDA', 'NVIDIA Corp', 'Information Technology', 7.6, ['rest', 'peers', 'watchlist']),
  inGroups('AAPL', 'Apple Inc.', 'Information Technology', 6.8),
  inGroups('MSFT', 'Microsoft Corp', 'Information Technology', 6.1, ['out_of_date']),
  inGroups('AVGO', 'Broadcom', 'Information Technology', 2.9, ['rest', 'peers']),
  inGroups('JPM', 'JPMorgan Chase', 'Financials', 1.5, ['rest', 'watchlist']),
  inGroups('BAC', 'Bank of America', 'Financials', 0.7, ['rest']),
  inGroups('XOM', 'Exxon Mobil', 'Energy', 0.9, ['rest']),
  inGroups('CVX', 'Chevron', 'Energy', 0.5, ['rest'])
]

export const LINE_GROUPS: LineGroups = {
  companies: GROUP_COMPANIES,
  all: 503,
  rest: 461,
  watchlist: 4,
  peers: 57,
  sectors: [
    { name: 'Energy', count: 22 },
    { name: 'Financials', count: 72 },
    { name: 'Information Technology', count: 69 }
  ]
}

export function lineItem(ticker: string, over: Partial<LineItem> = {}): LineItem {
  const hit = HITS.find((h) => h.ticker === ticker)
  return { ticker, name: hit?.name ?? `${ticker} Inc.`, official: true, run_id: null, outcome: null, report_id: null, code: null, message: null, ...over }
}

export function line(over: Partial<LineState> = {}): LineState {
  return { ...EMPTY_LINE, ...over }
}

// The engine's check of a typed list: the look-up list's companies are found (MSFT was rated in
// the last 30 days, so it would not be a new official prediction); anything else is left out.
export function linePlan(queries: string[], waiting: LineItem[] = []): LinePlan {
  const items: LineItem[] = []
  const skipped: LinePlan['skipped'] = []
  for (const query of queries) {
    const hit = HITS.find((h) => h.ticker === query.trim().toUpperCase())
    if (hit) items.push(lineItem(hit.ticker, { official: hit.ticker !== 'MSFT' }))
    else skipped.push({ query, reason: `No S&P 500 company matches '${query}'.`, kind: 'unknown' })
  }
  return { items, skipped, line: line({ waiting: [...waiting, ...items] }) }
}

// ---------- the fake itself ----------

const listeners = {
  note: new Set<(n: EngineNotification) => void>(),
  menu: new Set<(c: MenuCommand) => void>(),
  flag: new Set<(p: { claimId: string }) => void>(),
  open: new Set<(p: { view: ViewId; item: string | null }) => void>(),
  download: new Set<(n: DownloadNote) => void>(),
  update: new Set<(s: UpdateStatus) => void>(),
  watch: new Set<(p: { cik: number }) => void>()
}

const listen = <T>(set: Set<(x: T) => void>) => (fn: (x: T) => void) => {
  set.add(fn)
  return () => {
    set.delete(fn)
  }
}

// The sidebar's marks, kept like the engine keeps them (report_marks.py): hidden reports leave
// the company list and the list of reports, an erased one is gone, and pins stick.
function marks() {
  const hidden = new Set<string>()
  const erased = new Set<string>()
  const pinned = new Set<number>()
  const companies = (): CompanyRow[] =>
    COMPANIES.flatMap((c) => {
      const ids = c.report_ids.filter((id) => !hidden.has(id) && !erased.has(id))
      if (ids.length === 0) return []
      const newest = REPORTS.find((r) => r.report_id === ids[0])
      const at = newest?.created_at ?? c.created_at
      return [{ ...c, report_id: ids[0], report_ids: ids, reports: ids.length, created_at: at, report_date: at.slice(0, 10), pinned: pinned.has(c.cik) }]
    })
  const reports = (wantHidden: boolean) => REPORTS.filter((r) => !erased.has(r.report_id) && hidden.has(r.report_id) === wantHidden)
  const keeps = (id: string) => REPORTS.find((r) => r.report_id === id)?.kept_because ?? null
  return { hidden, erased, pinned, companies, reports, keeps }
}

// The Install button's runs that haven't answered yet, oldest first: install() answers only when
// a test ends it (endInstall), after sending its install_progress messages (progress).
let installs: ((r: RunResult) => void)[] = []

// What the main process's update check says (main/updates.ts): the setting, and a newer release.
export let updateState: UpdateStatus = { check: true, update: null }
export function setUpdateState(status: UpdateStatus): void {
  updateState = status
}

// A watchlist call's answer: the store's result, or its error as the engine would send it.
function answer<T>(fn: () => T): CallResult<T> {
  try {
    return ok(fn())
  } catch (e) {
    return fail(e instanceof Error ? e.message : String(e), 'INVALID_PARAMS')
  }
}

function makeBridge(): FakeBridge {
  const m = marks()
  const w = watchStore()
  return {
    runReport: vi.fn<TearsheetApi['runReport']>(async (query: string) => ok({ run_id: 'run-new', ticker: query.toUpperCase(), name: search(query)[0]?.name ?? null })),
    cancel: vi.fn<TearsheetApi['cancel']>(async () => ok({ ok: true })),
    resume: vi.fn<TearsheetApi['resume']>(async () => ok({ run_id: 'run-new', ticker: null, name: null })),
    getReport: vi.fn<TearsheetApi['getReport']>(async (reportId: string, opts?: { view?: string; side?: string }) => ok(report(reportId, opts))),
    listCompanies: vi.fn<TearsheetApi['listCompanies']>(async () => ok(m.companies())),
    searchCompanies: vi.fn<TearsheetApi['searchCompanies']>(async (query: string) => ok(search(query))),
    getChart: vi.fn<TearsheetApi['getChart']>(async () => ok(chart())),
    getReportNumbers: vi.fn<TearsheetApi['getReportNumbers']>(async (reportId: string) => ok(numbers(reportId))),
    getAnalysts: vi.fn<TearsheetApi['getAnalysts']>(async (reportId: string) => ok(analysts(reportId))),
    // Gathered just now, so opening the page doesn't fetch again.
    getDigDeeper: vi.fn<TearsheetApi['getDigDeeper']>(async (cik: number) => ok(digPage(cik, { snapshot: digSnapshot(cik, { created_at: new Date().toISOString() }) }))),
    refreshDigDeeper: vi.fn<TearsheetApi['refreshDigDeeper']>(async (cik: number) => ok(digPage(cik))),
    // No take yet, and nothing in the way; a test sets takes and sends take_progress and take_done
    // with emit.
    listTakes: vi.fn<TearsheetApi['listTakes']>(async (cik: number) => ok(takeList(cik))),
    writeTake: vi.fn<TearsheetApi['writeTake']>(async (cik: number) => ok({ take_id: 'take-new', cik })),
    cancelTake: vi.fn<TearsheetApi['cancelTake']>(async () => ok({ ok: true })),
    ask: vi.fn<TearsheetApi['ask']>(async () => ok({ chat_id: 'chat-new', message_id: 'msg-new' })),
    stopAsk: vi.fn<TearsheetApi['stopAsk']>(async () => ok({ ok: true })),
    getAsk: vi.fn<TearsheetApi['getAsk']>(async () => ok({ skills: [], running: null, blocked: null, usage: null, search_ready: true })),
    listChats: vi.fn<TearsheetApi['listChats']>(async () => ok({ chats: [], running: null })),
    getChat: vi.fn<TearsheetApi['getChat']>(async (id) => ok({ chat_id: id, title: 'A question', created_at: '2026-11-09T20:00:00+00:00', updated_at: '2026-11-09T20:00:00+00:00', messages: [] })),
    deleteChat: vi.fn<TearsheetApi['deleteChat']>(async () => ok({ ok: true })),
    renameChat: vi.fn<TearsheetApi['renameChat']>(async () => ok({ ok: true })),
    pinChat: vi.fn<TearsheetApi['pinChat']>(async () => ok({ ok: true })),
    // The take line: empty until a test says otherwise (or sends take_line_changed with emit).
    startTakeLine: vi.fn<TearsheetApi['startTakeLine']>(async () => ok({ items: [], skipped: [], line: line() })),
    getTakeLine: vi.fn<TearsheetApi['getTakeLine']>(async () => ok(line())),
    carryOnTakeLine: vi.fn<TearsheetApi['carryOnTakeLine']>(async () => ok(line())),
    clearTakeLine: vi.fn<TearsheetApi['clearTakeLine']>(async () => ok(line())),
    removeFromTakeLine: vi.fn<TearsheetApi['removeFromTakeLine']>(async () => ok(line())),
    fetchHistory: vi.fn<TearsheetApi['fetchHistory']>(async () => ok({ first_date: '2021-11-08', days: 1260 })),
    checkKey: vi.fn<TearsheetApi['checkKey']>(async (service: 'massive' | 'fred') => ok({ proof: service === 'massive' ? 'Works: AAPL closed at $230.10 on Nov 6' : 'Works: inflation was 2.9% in September' })),
    cancelKeyCheck: vi.fn<TearsheetApi['cancelKeyCheck']>(async () => ok({ ok: true })),
    runSafetyCheck: vi.fn<TearsheetApi['runSafetyCheck']>(async () => ok({ started: true })),
    cancelSafetyCheck: vi.fn<TearsheetApi['cancelSafetyCheck']>(async () => ok({ stopping: true })),
    install: vi.fn<TearsheetApi['install']>(
      () =>
        new Promise<RunResult>((resolve) => {
          installs.push(resolve)
        })
    ),
    cancelInstall: vi.fn<TearsheetApi['cancelInstall']>(async () => true),
    openSignInPage: vi.fn<TearsheetApi['openSignInPage']>(async () => true),
    getInstallButton: vi.fn<TearsheetApi['getInstallButton']>(async () => true),
    windowState: vi.fn<TearsheetApi['windowState']>(async () => undefined),
    copyAndOpenTerminal: vi.fn<TearsheetApi['copyAndOpenTerminal']>(async () => ({ copied: true, opened: true })),
    commandsFor: vi.fn<TearsheetApi['commandsFor']>(async (kinds: ToolKind[]) => commands(kinds)),
    showSetupLog: vi.fn<TearsheetApi['showSetupLog']>(async () => true),
    openExternal: vi.fn<TearsheetApi['openExternal']>(async () => true),
    copyTicker: vi.fn<TearsheetApi['copyTicker']>(async () => true),
    macName: vi.fn<TearsheetApi['macName']>(async () => 'Ada Lovelace'),
    about: vi.fn<TearsheetApi['about']>(async () => ({ app: '0.1.0', engine: '0.1.0', macos: '26.1', electron: '33.2.0' })),
    sendFeedback: vi.fn<TearsheetApi['sendFeedback']>(async () => true),
    copyDiagnostics: vi.fn<TearsheetApi['copyDiagnostics']>(async () => true),
    // No update by default; a test sets `updateState` or sends one with updateStatus().
    updates: vi.fn<TearsheetApi['updates']>(async () => updateState),
    setUpdateCheck: vi.fn<TearsheetApi['setUpdateCheck']>(async (on: boolean) => (updateState = { check: on, update: on ? updateState.update : null })),
    dismissUpdate: vi.fn<TearsheetApi['dismissUpdate']>(async () => (updateState = { ...updateState, update: null })),
    openUpdate: vi.fn<TearsheetApi['openUpdate']>(async () => true),
    onUpdate: vi.fn<TearsheetApi['onUpdate']>(listen(listeners.update)),
    find: vi.fn<TearsheetApi['find']>(async () => undefined),
    stopFind: vi.fn<TearsheetApi['stopFind']>(async () => undefined),
    setLook: vi.fn<TearsheetApi['setLook']>(async () => true),
    openTheme: vi.fn<TearsheetApi['openTheme']>(async () => ({ ok: false as const, cancelled: true as const })),
    saveTheme: vi.fn<TearsheetApi['saveTheme']>(async () => ({ ok: false as const, cancelled: true as const })),
    onMenu: vi.fn<TearsheetApi['onMenu']>(listen(listeners.menu)),
    listReports: vi.fn<TearsheetApi['listReports']>(async (_limit?: number, hidden?: boolean, cik?: number) => ok(m.reports(Boolean(hidden)).filter((r) => cik === undefined || r.cik === cik))),
    hideReports: vi.fn<TearsheetApi['hideReports']>(async (ids: string[]) => {
      const found = ids.filter((id) => REPORTS.some((r) => r.report_id === id) && !m.erased.has(id))
      found.forEach((id) => m.hidden.add(id))
      return ok({ hidden: found, erasable: found.filter((id) => m.keeps(id) === null) })
    }),
    showReports: vi.fn<TearsheetApi['showReports']>(async (ids: string[]) => {
      const shown = ids.filter((id) => m.hidden.delete(id))
      return ok({ shown })
    }),
    eraseReports: vi.fn<TearsheetApi['eraseReports']>(async (ids: string[]) => {
      const erased = ids.filter((id) => m.hidden.has(id) && m.keeps(id) === null)
      erased.forEach((id) => {
        m.hidden.delete(id)
        m.erased.add(id)
      })
      return ok({ erased, kept: ids.filter((id) => !erased.includes(id)) })
    }),
    pinCompany: vi.fn<TearsheetApi['pinCompany']>(async (cik: number, pin: boolean) => {
      if (pin) m.pinned.add(cik)
      else m.pinned.delete(cik)
      return ok({ ok: true })
    }),
    listPredictions: vi.fn<TearsheetApi['listPredictions']>(async () => ok(PREDICTIONS)),
    getLogTotals: vi.fn<TearsheetApi['getLogTotals']>(async () => ok(logTotals())),
    predictionPrices: vi.fn<TearsheetApi['predictionPrices']>(async (ciks: number[]) => ok(comparePrices(ciks))),
    saveCsv: vi.fn<TearsheetApi['saveCsv']>(async (name: string) => ({ ok: true as const, name, path: `/Users/liam/Downloads/${name}` })),
    exportAll: vi.fn<TearsheetApi['exportAll']>(async () => ({ state: 'saved' as const, kind: 'xlsx' as const, reportId: '', all: true, name: 'Tearsheet all data 16 Nov 2026.xlsx', path: '/Users/liam/Downloads/Tearsheet all data 16 Nov 2026.xlsx' })),
    downloadReport: vi.fn<TearsheetApi['downloadReport']>(async (kind, reportId) => ({ state: 'saved' as const, kind, reportId, name: `AAPL Tearsheet.${kind}`, path: `/Users/liam/Downloads/AAPL Tearsheet.${kind}` })),
    flagClaim: vi.fn<TearsheetApi['flagClaim']>(async () => ok({ review_id: 'rv-1' })),
    rereadFiling: vi.fn<TearsheetApi['rereadFiling']>(async () => ok({ deleted: 3 })),
    getTools: vi.fn<TearsheetApi['getTools']>(async () => TOOLS),
    setKey: vi.fn<TearsheetApi['setKey']>(async () => ok({ ok: true })),
    getSettings: vi.fn<TearsheetApi['getSettings']>(async () => ok(settings())),
    setSetting: vi.fn<TearsheetApi['setSetting']>(async () => ok({ ok: true })),
    gradeDue: vi.fn<TearsheetApi['gradeDue']>(async () => ok({ graded: 0 })),
    // A quick add's group is the look-up list's companies.
    planLine: vi.fn<TearsheetApi['planLine']>(async (queries: string[], opts = {}) => ok(linePlan(opts.group ? HITS.map((h) => h.ticker) : queries))),
    addToLine: vi.fn<TearsheetApi['addToLine']>(async (queries: string[]) => ok(linePlan(queries))),
    getLine: vi.fn<TearsheetApi['getLine']>(async () => ok(EMPTY_LINE)),
    removeFromLine: vi.fn<TearsheetApi['removeFromLine']>(async () => ok(EMPTY_LINE)),
    clearLine: vi.fn<TearsheetApi['clearLine']>(async () => ok(EMPTY_LINE)),
    carryOnLine: vi.fn<TearsheetApi['carryOnLine']>(async () => ok(EMPTY_LINE)),
    lineGroups: vi.fn<TearsheetApi['lineGroups']>(async () => ok(LINE_GROUPS)),
    getWatchlist: vi.fn<TearsheetApi['getWatchlist']>(async () => ok(w.page())),
    watchCounts: vi.fn<TearsheetApi['watchCounts']>(async () => ok(w.counts())),
    watchEvents: vi.fn<TearsheetApi['watchEvents']>(async (cik?: number) => ok(WATCH_EVENTS.filter((e) => cik === undefined || e.cik === cik))),
    watchPrices: vi.fn<TearsheetApi['watchPrices']>(async () => ok({ dates: chart().dates, close: chart().close })),
    createWatchlist: vi.fn<TearsheetApi['createWatchlist']>(async (name: string) => answer(() => w.create(name))),
    renameWatchlist: vi.fn<TearsheetApi['renameWatchlist']>(async (id: number, name: string) => answer(() => w.rename(id, name))),
    orderWatchlists: vi.fn<TearsheetApi['orderWatchlists']>(async () => ok(w.page().lists)),
    deleteWatchlist: vi.fn<TearsheetApi['deleteWatchlist']>(async (id: number) => answer(() => w.remove(id))),
    restoreWatchlist: vi.fn<TearsheetApi['restoreWatchlist']>(async (id: number) => answer(() => (w.restore(id), { ok: true }))),
    eraseWatchlist: vi.fn<TearsheetApi['eraseWatchlist']>(async (id: number) => answer(() => (w.erase(id), { ok: true }))),
    addToWatchlist: vi.fn<TearsheetApi['addToWatchlist']>(async (id: number | null, queries: string[]) => answer(() => w.add(id, queries))),
    removeFromWatchlist: vi.fn<TearsheetApi['removeFromWatchlist']>(async (id: number, ciks: number[]) => answer(() => w.take(id, ciks))),
    restoreWatchItems: vi.fn<TearsheetApi['restoreWatchItems']>(async (id, items) => answer(() => (w.putBack(id, items), { ok: true }))),
    orderWatchlist: vi.fn<TearsheetApi['orderWatchlist']>(async (id: number, ciks: number[]) => answer(() => (w.order(id, ciks), { ok: true }))),
    setWatchNote: vi.fn<TearsheetApi['setWatchNote']>(async (cik: number, note: string) => ok(w.note(cik, note))),
    setWatchAlerts: vi.fn<TearsheetApi['setWatchAlerts']>(async (ciks, change) => (w.alerts(ciks, change), ok({ ok: true }))),
    markWatchSeen: vi.fn<TearsheetApi['markWatchSeen']>(async (ciks?: number[]) => ok(w.seen(ciks))),
    onOpenWatch: vi.fn<TearsheetApi['onOpenWatch']>(listen(listeners.watch)),
    onNotification: vi.fn<TearsheetApi['onNotification']>(listen(listeners.note)),
    onFlagRequested: vi.fn<TearsheetApi['onFlagRequested']>(listen(listeners.flag)),
    onOpenView: vi.fn<TearsheetApi['onOpenView']>(listen(listeners.open)),
    onDownload: vi.fn<TearsheetApi['onDownload']>(listen(listeners.download)),
    showDownload: vi.fn<TearsheetApi['showDownload']>(async () => true)
  }
}

export let bridge: FakeBridge = makeBridge()

// Before each test (setup.ts): a fresh fake on window.tearsheet, with no listeners.
export function installBridge(): FakeBridge {
  listeners.note.clear()
  listeners.menu.clear()
  listeners.flag.clear()
  listeners.open.clear()
  listeners.download.clear()
  listeners.update.clear()
  listeners.watch.clear()
  installs = []
  updateState = { check: true, update: null }
  bridge = makeBridge()
  Object.defineProperty(window, 'tearsheet', { configurable: true, value: bridge })
  return bridge
}

// The engine sends a note (progress, report_ready, safety_done, engine_restarted…), or the main
// process does (tools_changed).
export function emit(method: string, params: object = {}): void {
  act(() => {
    for (const fn of listeners.note) fn({ method, params: params as Record<string, unknown> })
  })
}

// A menu item or its shortcut (⌘N, ⌘K, ⌘3…).
export function menu(command: MenuCommand): void {
  act(() => {
    for (const fn of listeners.menu) fn(command)
  })
}

// A Flag link clicked inside the report's frame.
export function flag(claimId: string): void {
  act(() => {
    for (const fn of listeners.flag) fn({ claimId })
  })
}

// A report link (tearsheet://open/…) clicked inside the report's frame.
export function openView(view: ViewId, item: string | null = null): void {
  act(() => {
    for (const fn of listeners.open) fn({ view, item })
  })
}

// How a download from the end of the report went (main/downloads.ts).
export function download(note: DownloadNote): void {
  act(() => {
    for (const fn of listeners.download) fn(note)
  })
}

// A watchlist alert's Mac notification was clicked (main/watchAlerts.ts).
export function openWatch(cik: number): void {
  act(() => {
    for (const fn of listeners.watch) fn({ cik })
  })
}

// The main process's update check found a release, or its status changed (main/updates.ts).
export function updateStatus(status: UpdateStatus): void {
  updateState = status
  act(() => {
    for (const fn of listeners.update) fn(status)
  })
}

// One install_progress message from the main process (main/installer.ts).
export function progress(tool: ToolKind, step: InstallProgress['step'], status: InstallStatus, reason?: string): void {
  emit('install_progress', reason === undefined ? { tool, step, status } : { tool, step, status, reason })
}

// The oldest Install run that hasn't answered yet answers.
export async function endInstall(result: RunResult = { outcome: 'done' }): Promise<void> {
  const resolve = installs.shift()
  if (!resolve) throw new Error('No install is running')
  await act(async () => {
    resolve(result)
  })
}
