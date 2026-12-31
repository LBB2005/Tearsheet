// The window's view of the bridge in preload/index.ts.

import type { RunResult } from '../shared/install'
import type { TerminalResult, ToolCommands, ToolKind, ToolStatus } from '../shared/tools'

// The one ToolStatus, written in shared/tools.ts (first-run design item 1).
export type { TerminalResult, ToolCommands, ToolKind, ToolStatus } from '../shared/tools'
// The Install button's message and answer, written in shared/install.ts (first-run design item 29).
export type { InstallProgress, InstallStatus, RunResult } from '../shared/install'

export interface CallResult<T = unknown> {
  ok: boolean
  result?: T
  error?: { message: string; code?: string; data?: Record<string, unknown> }
}

// The six sections of a report (protocol.ts has them as LineSections' items).
export type SectionName = NonNullable<import('../shared/protocol').LineSections>[number]

export interface EngineNotification {
  method: string
  params: Record<string, unknown>
}

export interface TearsheetApi {
  // Both answer with the run's id and the company it resolved (step 1).
  runReport(query: string, tool?: string): Promise<CallResult<import('../shared/protocol').RunStarted>>
  cancel(runId: string): Promise<CallResult<{ ok: boolean }>>
  resume(runId: string): Promise<CallResult<import('../shared/protocol').RunStarted>>
  // `narrow`: a window under 1,100 px, with the text alone; the engine adds the key-number tiles.
  getReport(reportId: string, opts?: { view?: 'summary' | 'full'; column?: 'both' | 'numbers' | 'text' | 'auto'; narrow?: boolean; side?: 'text' | 'numbers'; motion?: boolean }): Promise<CallResult<import('../shared/protocol').ReportResult>>
  listCompanies(): Promise<CallResult<import('../shared/protocol').CompanyRow[]>>
  searchCompanies(query: string, limit?: number): Promise<CallResult<import('../shared/protocol').SearchHit[]>>
  getChart(reportId: string): Promise<CallResult<import('../shared/protocol').ChartSeries>>
  // The report's numbers for the panel's bigger views, each item with its readout.
  getReportNumbers(reportId: string): Promise<CallResult<import('../shared/protocol').ReportNumbers>>
  // The chosen analyst source's view of the report's company, as of its price date, for the
  // Analyst ratings view.
  getAnalysts(reportId: string): Promise<CallResult<import('../shared/protocol').AnalystsView>>
  // Dig deeper: the company's newest snapshot at once, or a fresh one (fetches; a few seconds).
  getDigDeeper(cik: number): Promise<CallResult<import('../shared/protocol').DigPage>>
  refreshDigDeeper(cik: number): Promise<CallResult<import('../shared/protocol').DigPage>>
  // Dig deeper's AI take: the company's takes and whether one can start; start one (it answers
  // at once, then take_progress and take_done notes follow); stop the one under way.
  listTakes(cik: number): Promise<CallResult<import('../shared/protocol').TakeList>>
  writeTake(cik: number): Promise<CallResult<import('../shared/protocol').TakeStarted>>
  cancelTake(cik: number): Promise<CallResult<import('../shared/protocol').Ok>>
  // Ask: a question, answered from what is stored here. `ask` answers at once with the chat and
  // message, then ask_step, ask_line, ask_struck, ask_cleared and ask_done notes follow.
  ask(question: {
    question: string
    mode: 'fast' | 'depth'
    chat_id?: string
    skill?: string
    ciks?: number[]
    cik?: number
  }): Promise<CallResult<import('../shared/protocol').AskStarted>>
  stopAsk(): Promise<CallResult<import('../shared/protocol').Ok>>
  // The ready-made questions, and whether a question can be asked now.
  getAsk(): Promise<CallResult<import('../shared/protocol').AskState>>
  listChats(): Promise<CallResult<import('../shared/protocol').ChatList>>
  getChat(chatId: string): Promise<CallResult<import('../shared/protocol').Chat>>
  deleteChat(chatId: string): Promise<CallResult<import('../shared/protocol').Ok>>
  renameChat(chatId: string, title: string): Promise<CallResult<import('../shared/protocol').Ok>>
  pinChat(chatId: string, pinned: boolean): Promise<CallResult<import('../shared/protocol').Ok>>
  // The Watchlist's Write takes: a take on each company given, one after another (the take line).
  startTakeLine(ciks: number[]): Promise<CallResult<import('../shared/protocol').LinePlan>>
  getTakeLine(): Promise<CallResult<import('../shared/protocol').LineState>>
  carryOnTakeLine(): Promise<CallResult<import('../shared/protocol').LineState>>
  clearTakeLine(): Promise<CallResult<import('../shared/protocol').LineState>>
  removeFromTakeLine(ticker: string): Promise<CallResult<import('../shared/protocol').LineState>>
  fetchHistory(reportId: string): Promise<CallResult<import('../shared/protocol').FetchHistoryResult>>
  checkKey(service: 'massive' | 'fred', key: string): Promise<CallResult<import('../shared/protocol').KeyChecked>>
  // A key still being checked isn't saved after this.
  cancelKeyCheck(service: 'massive' | 'fred'): Promise<CallResult<{ ok: boolean }>>
  runSafetyCheck(tool: 'claude' | 'codex'): Promise<CallResult<import('../shared/protocol').SafetyStarted>>
  // Stops the safety check after the call in progress (the engine's cancel_safety_check).
  cancelSafetyCheck(): Promise<CallResult<import('../shared/protocol').CancelSafetyCheckResult>>
  // Whether the screen waits on the person (setup, or Home waiting on a tool): while it does and
  // the window is in front, the main process reads the tools every 5 seconds, and a change
  // arrives as a tools_changed notification ({ tools: ToolStatus[] }).
  windowState(state: { waiting: boolean }): Promise<void>
  // Copies the paste command for these tools, built by the main process from their status, and
  // opens a new Terminal window; says which part failed.
  copyAndOpenTerminal(kinds: ToolKind[]): Promise<TerminalResult>
  // The exact commands for these tools, for the connect card to show. Only reads.
  commandsFor(kinds: ToolKind[]): Promise<ToolCommands>
  // Show log in Finder: logs/setup.log in the data folder. False when there is no log yet.
  showSetupLog(): Promise<boolean>
  // The Install button (first-run design item 29). install runs the steps for these tools one at
  // a time and answers once they have finished; each step's progress arrives first as an
  // install_progress notification (params: InstallProgress). `refused` means nothing ran (the
  // online off switch said off this launch, a run is already under way, or the kinds weren't
  // known), and the window shows the paste command instead.
  install(kinds: ToolKind[]): Promise<RunResult>
  // Stops the sign-in under way; answers once it has stopped, cancelled has been sent and the
  // tools read again. False when no sign-in was running (an install is never stopped).
  cancelInstall(): Promise<boolean>
  // "Browser didn't open? Open the sign-in page": opens the page the running sign-in printed.
  // The window never sees the link. False when there is none (or the browser didn't open).
  openSignInPage(): Promise<boolean>
  // Whether the Install button shows: INSTALL_BUTTON, and the online off switch saved before this
  // launch isn't off. Always answers, even with the build's switch off.
  getInstallButton(): Promise<boolean>
  openExternal(url: string): Promise<boolean>
  // Puts a ticker on the clipboard (a stock's right-click menu); false for anything that isn't one.
  copyTicker(ticker: string): Promise<boolean>
  // The version numbers for Settings → About and help (main/about.ts).
  about(): Promise<import('../main/about').AboutInfo>
  // The Mac account's full name, for the sidebar's profile row; empty when macOS doesn't say.
  macName(): Promise<string>
  // Opens the person's own Mail with a feedback email holding those numbers; nothing is sent.
  sendFeedback(): Promise<boolean>
  // Copies the versions, the AI tools and the end of engine.log, with emails, keys and the home
  // folder removed, for a feedback email (main/diagnostics.ts). Nothing is sent anywhere.
  copyDiagnostics(): Promise<boolean>
  updates(): Promise<import('../main/updates').UpdateStatus>
  setUpdateCheck(on: boolean): Promise<import('../main/updates').UpdateStatus>
  dismissUpdate(version: string): Promise<import('../main/updates').UpdateStatus>
  openUpdate(kind: 'download' | 'notes'): Promise<boolean>
  onUpdate(fn: (status: import('../main/updates').UpdateStatus) => void): () => void
  find(text: string, forward: boolean): Promise<void>
  stopFind(): Promise<void>
  // The look picked on Settings → Appearance, for the window itself: its zoom (text size, 0.85 to
  // 1.3) and its own colour (shown before the page draws and while it resizes). main/look.ts.
  setLook(look: { zoom: number; background: string }): Promise<boolean>
  // Theme files, through the Mac's own open and save panels. Open answers with the file's text,
  // which the window then reads as untrusted (appearance/themeFile.ts).
  openTheme(): Promise<import('../main/look').OpenedTheme>
  saveTheme(name: string, text: string): Promise<import('../main/look').SavedTheme>
  onMenu(fn: (c: import('../main/menu').MenuCommand) => void): () => void
  // A download from the end of the report: saving, then saved (with its path) or failed (with
  // why). Show in Finder works only for a file saved this session.
  onDownload(fn: (note: import('../main/downloads').DownloadNote) => void): () => void
  showDownload(path: string): Promise<boolean>
  // Newest first; `limit` defaults to the engine's 50. `hidden`: only the reports hidden from
  // the sidebar, for its Hidden group; otherwise those are left out. `cik`: only that company's
  // reports, and with no `limit` every one of them (the report page's date menu).
  listReports(limit?: number, hidden?: boolean, cik?: number): Promise<CallResult<import('../shared/protocol').ReportSummary[]>>
  // Deleting from the sidebar (engine report_marks.py): hide at once, bring back on Undo, and
  // erase once the undo has passed. Official and reviewed reports are only ever hidden.
  hideReports(reportIds: string[]): Promise<CallResult<import('../shared/protocol').HideResult>>
  showReports(reportIds: string[]): Promise<CallResult<import('../shared/protocol').ShowResult>>
  eraseReports(reportIds: string[]): Promise<CallResult<import('../shared/protocol').EraseResult>>
  pinCompany(cik: number, pinned: boolean): Promise<CallResult<{ ok: boolean }>>
  // The line: several reports written one after another. planLine changes nothing; it says which
  // companies were found and which would make a new official prediction. A quick add (`group`:
  // the whole S&P 500, a `sector`, the rest without a finished report, your watchlist, the peers
  // of your reports without one themselves, or every company with something out of date, which
  // always plans updates) comes before the queries. `existing` says
  // what becomes of a company with a finished report: 'update' (what's out of date), 'full', or
  // 'leave' (left out); the engine's default is 'full'.
  planLine(
    queries: string[],
    opts?: { group?: 'all' | 'sector' | 'rest' | 'watchlist' | 'peers' | 'out_of_date'; sector?: string; existing?: 'full' | 'update' | 'leave'; sections?: SectionName[] }
  ): Promise<CallResult<import('../shared/protocol').LinePlan>>
  // `existing: 'update'` writes an updated version of a company's finished report; `sections` names
  // the ones to rewrite (an empty list: the numbers only). `startAt` (an ISO time with its zone)
  // holds the line until then: it starts by itself, also after Tearsheet opens again. The
  // plan_progress note follows the SEC check.
  addToLine(
    queries: string[],
    opts?: { existing?: 'full' | 'update' | 'leave'; sections?: SectionName[]; startAt?: string }
  ): Promise<CallResult<import('../shared/protocol').LinePlan>>
  getLine(): Promise<CallResult<import('../shared/protocol').LineState>>
  removeFromLine(ticker: string): Promise<CallResult<import('../shared/protocol').LineState>>
  // Cancel all: stops the report being written and empties the line.
  clearLine(): Promise<CallResult<import('../shared/protocol').LineState>>
  // Goes on with the companies waiting, past a stopped report or after Tearsheet opened again.
  carryOnLine(): Promise<CallResult<import('../shared/protocol').LineState>>
  // The quick adds, with how many companies each holds.
  lineGroups(): Promise<CallResult<import('../shared/protocol').LineGroups>>
  listPredictions(): Promise<CallResult<import('../shared/protocol').PredictionSummary[]>>
  // The log's label, and each batch's result and totals, worked out afresh each time.
  getLogTotals(): Promise<CallResult<import('../shared/protocol').LogTotals>>
  // The prediction log's compare chart: total-return lines on SPY's days from `since` (read only).
  predictionPrices(ciks: number[], since: string): Promise<CallResult<import('../shared/protocol').PredictionPrices>>
  // The watchlist (engine watchlist.py). getWatchlist loads the whole page in one call; the
  // writes answer with what an Undo needs. Alerts arrive as watch_changed notifications.
  getWatchlist(): Promise<CallResult<import('../shared/protocol').WatchPage>>
  watchCounts(): Promise<CallResult<import('../shared/protocol').WatchCounts>>
  watchEvents(cik?: number, limit?: number): Promise<CallResult<import('../shared/protocol').WatchEvent[]>>
  // Stored closes for a watched company with no report on show (with one, use getChart).
  watchPrices(cik: number, since: string): Promise<CallResult<import('../shared/protocol').WatchPrices>>
  createWatchlist(name: string): Promise<CallResult<import('../shared/protocol').WatchList>>
  renameWatchlist(listId: number, name: string): Promise<CallResult<import('../shared/protocol').WatchList>>
  orderWatchlists(listIds: number[]): Promise<CallResult<import('../shared/protocol').WatchList[]>>
  // Delete keeps the list until the undo has passed; then eraseWatchlist.
  deleteWatchlist(listId: number): Promise<CallResult<import('../shared/protocol').WatchDeleted>>
  restoreWatchlist(listId: number): Promise<CallResult<{ ok: boolean }>>
  eraseWatchlist(listId: number): Promise<CallResult<{ ok: boolean }>>
  // `listId` null: the first list, made if there is none.
  addToWatchlist(listId: number | null, queries: string[]): Promise<CallResult<import('../shared/protocol').WatchAdd>>
  removeFromWatchlist(listId: number, ciks: number[]): Promise<CallResult<import('../shared/protocol').WatchRemoved>>
  restoreWatchItems(listId: number, items: import('../shared/protocol').WatchItemBack[]): Promise<CallResult<{ ok: boolean }>>
  orderWatchlist(listId: number, ciks: number[]): Promise<CallResult<{ ok: boolean }>>
  setWatchNote(cik: number, note: string): Promise<CallResult<import('../shared/protocol').WatchNoteSaved>>
  // A field left out is unchanged; `move` is a fraction, 0 turns it off.
  setWatchAlerts(ciks: number[], alerts: { range?: boolean; trigger?: boolean; move?: number; age?: boolean }): Promise<CallResult<{ ok: boolean }>>
  markWatchSeen(ciks?: number[]): Promise<CallResult<import('../shared/protocol').WatchCounts>>
  // Saves the log's CSV to ~/Downloads under a free name; then showDownload(path) works on it.
  saveCsv(name: string, text: string): Promise<{ ok: true; name: string; path: string } | { ok: false; message: string }>
  // Export all data: one Excel file with everything Tearsheet has, to ~/Downloads. Its progress
  // comes on onDownload (with `all`); null if one is already being made.
  exportAll(): Promise<import('../main/downloads').DownloadNote | null>
  // One saved report as a PDF, a slide deck or an Excel workbook, to ~/Downloads, told on
  // onDownload in the same way; null if that file is already being made.
  downloadReport(kind: import('../main/downloads').DownloadKind, reportId: string): Promise<import('../main/downloads').DownloadNote | null>
  flagClaim(claimId: string, note: string): Promise<CallResult<{ review_id: string }>>
  rereadFiling(accession: string): Promise<CallResult<{ deleted: number }>>
  getTools(force?: boolean): Promise<ToolStatus[]>
  setKey(service: string, key: string): Promise<CallResult<{ ok: boolean }>>
  getSettings(): Promise<CallResult<import('../shared/protocol').SettingsResult>>
  setSetting(key: string, value: string): Promise<CallResult<{ ok: boolean }>>
  gradeDue(): Promise<CallResult<import('../shared/protocol').GradeResult>>
  onNotification(fn: (note: EngineNotification) => void): () => void
  onFlagRequested(fn: (payload: { claimId: string }) => void): () => void
  onOpenView(fn: (payload: { view: import('../main/navigation').ViewId; item: string | null }) => void): () => void
  // A watchlist alert's Mac notification was clicked: open the Watchlist on that company.
  onOpenWatch(fn: (payload: { cik: number }) => void): () => void
}

declare global {
  interface Window {
    tearsheet: TearsheetApi
  }
}
