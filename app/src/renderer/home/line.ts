// Pure logic for the line: several reports written side by side, a few at a time (the engine's batch.py,
// Liam's pick of 7 Nov 2026). The home page's field takes several companies separated by commas,
// new lines or (for tickers) spaces, as many as Liam likes, up to the whole S&P 500 (8 Nov 2026);
// the engine checks each one and says which would make a new official prediction before anything
// starts. The run view then shows the report being written with "Up next" under it, and at the
// end a list of how each one went. A usage limit's pause ends by itself once the limit resets,
// and so does a wait for the plan's 5-hour window past 80%; past 80% of the week, the line asks.

import { about, USUAL } from '../../shared/pace'
import type { LineItem, LinePause, LinePlan, LineSkip, LineState, LineTypical, PlanProgress, SlotDay } from '../../shared/protocol'
import { shortDate } from '../nav'

// The problems that pause the line, because every report after would meet them too (batch.py's
// PAUSE_CODES). Any other problem stops just that company's report, and the line moves on.
export const PAUSES = new Set(['USAGE_LIMIT', 'AUTH_EXPIRED', 'SEC_BLOCKED', 'LOCKDOWN_FAILED', 'NO_TOOL', 'AI_UNAVAILABLE'])
// The pause a line comes back with when Tearsheet opens again with reports waiting.
export const REOPENED = 'REOPENED'
// The plan's 5-hour window past 80%: the line waits for it to reset (batch.py).
export const USAGE_HIGH = 'USAGE_HIGH'
// The plan's weekly window past 80%: the line asks before it goes on.
export const USAGE_WEEK = 'USAGE_WEEK'
// The person asked for the line to start later (Tonight, or when usage resets): it waits for
// `wait_until` and then starts by itself.
export const SCHEDULED = 'SCHEDULED'
// The pauses a safety check that didn't pass sets on a brand-new install (batch.py's
// SAFETY_PAUSES): the person stopped it, or it couldn't finish. A later full pass carries the
// line on by itself.
export const SAFETY_PAUSES = new Set(['SAFETY_CHECK_STOPPED', 'SAFETY_CHECK_UNFINISHED'])

// Whether the line waits on the safety check: one of those two, or a failed check
// (LOCKDOWN_FAILED). Carrying on past one would skip the full check, so its only ways on are
// running the check again and cancelling.
export const safetyPause = (code: string | null | undefined): boolean => code === 'LOCKDOWN_FAILED' || SAFETY_PAUSES.has(code ?? '')

const sentenceEnd = (s: string) => (/[.!?]$/.test(s) ? s : `${s}.`)

// What a safety pause says. A failed check gives its reason (this session's, else the engine's
// message); a stopped one and one that couldn't finish say so in plain words.
export function safetyPauseText(code: string, message: string, checkReason?: string | null): string {
  if (code === 'SAFETY_CHECK_STOPPED') return 'You stopped the safety check. Reports wait until it passes.'
  if (code === 'SAFETY_CHECK_UNFINISHED') {
    // The engine's message already starts "The check couldn't finish: ".
    const why = message.replace(/^The (?:safety )?check couldn[’']t finish:\s*/i, '').trim()
    return sentenceEnd(`The safety check couldn’t finish: ${why || 'it stopped part way'}`)
  }
  return sentenceEnd(checkReason || message || 'The safety check didn’t pass')
}

// The reports waiting on a safety check that runs now: some waiting, none being written, and
// nothing else holding the line (only a pause the check itself set, which a pass carries on).
export const waitsForCheck = (line: LineState | null, checking: boolean): boolean =>
  checking && line !== null && line.writing === null && line.waiting.length > 0 && (line.paused === null || SAFETY_PAUSES.has(line.paused.code))

// What a plan is asked for: companies typed, or a quick add (the whole S&P 500, one sector, the
// rest without a finished report, your watchlist, the peers of your reports that have none
// themselves, or every company with something out of date).
export interface PlanAsk {
  queries?: string[]
  group?: 'all' | 'sector' | 'rest' | 'watchlist' | 'peers' | 'out_of_date'
  sector?: string
}

// What the line does with a company that already has a report (the engine's `existing`): an
// updated version that rewrites what is out of date (the default), a full report, or nothing.
export type Existing = 'update' | 'full' | 'leave'
export const EXISTING_CHOICES: [Existing, string][] = [
  ['update', 'Update what’s out of date'],
  ['full', 'Write full reports'],
  ['leave', 'Leave out']
]
// The Out of date quick add only ever updates (the engine's plan makes every one an update).
export const asksFor = (ask: PlanAsk, existing: Existing): Existing => (ask.group === 'out_of_date' ? 'update' : existing)

const SEPARATORS = /[,;\n\r\t]/
// A word that looks like a ticker as typed: capitals, maybe a class dot (BRK.B).
const TICKER = /^[A-Z][A-Z0-9]{0,4}([.-][A-Z])?$/

// Several companies typed at once: any comma (or semicolon, or a pasted new line) makes a list,
// and so do tickers in capitals with spaces between them ("AAPL MSFT NVDA"). Names keep their
// spaces, so "Bank of America, Realty Income" is two companies; the engine splits spaced tickers.
export function isList(text: string): boolean {
  return SEPARATORS.test(text) || spacedTickers(text.trim()) !== null
}

// "AAPL MSFT NVDA": tickers in capitals with spaces between them, one company each; null for
// anything else (a name keeps its spaces).
function spacedTickers(part: string): string[] | null {
  const words = part.split(/\s+/)
  return words.length > 1 && words.every((word) => TICKER.test(word)) ? words : null
}

export function splitQueries(text: string): string[] {
  return text
    .split(SEPARATORS)
    .map((part) => part.trim())
    .filter(Boolean)
    .flatMap((part) => spacedTickers(part) ?? [part])
}

// A pasted list in the one-line field: its new lines and tabs become commas, so a column copied
// from a spreadsheet stays one company a line.
export function pastedList(text: string): string {
  return text
    .split(/[\r\n\t]+/)
    .map((part) => part.trim())
    .filter(Boolean)
    .join(', ')
}

export const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`

// Reports still to come: the one being written and those waiting, with nothing paused.
export const lineGoing = (line: LineState | null): boolean => line !== null && line.paused === null && (line.writing !== null || line.waiting.length > 0)

// Every report being written now, the one that started first first (takes go one at a time).
export const writingNow = (line: LineState | null): LineItem[] => (line?.together?.length ? line.together : line?.writing ? [line.writing] : [])

// How many of `reports` go side by side, for how long they all take.
export const lanes = (reports: number, sideBySide: number | undefined): number => Math.max(1, Math.min(reports, sideBySide ?? 1))

// Whether a run is one of the line's (being written, or finished in this line).
export function inLine(line: LineState | null, runId: string | null | undefined): boolean {
  if (!line || !runId) return false
  return writingNow(line).some((item) => item.run_id === runId) || line.finished.some((item) => item.run_id === runId)
}

// "Report 2 of 5": the one being written (`runId`'s, else the first), counted with those done and
// waiting.
export function linePlace(line: LineState, runId?: string): { at: number; total: number } {
  const now = writingNow(line)
  const mine = Math.max(0, now.findIndex((item) => item.run_id === runId))
  return { at: line.finished.length + (now.length ? mine + 1 : 0), total: line.finished.length + now.length + line.waiting.length }
}

// One report's usual time, in seconds: from Liam's own finished runs (the engine's `typical`),
// or the run view's step times until a few have finished.
export const perReportOf = (line: LineState | null, fallback: number = usualReport()) => (line?.typical?.seconds && line.typical.seconds > 0 ? line.typical.seconds : fallback)

// About how many AI calls a report makes: Liam's own runs, or about 35 until a few have finished.
export const CALLS_PER_REPORT = 35
export const callsPerReportOf = (line: LineState | null) => (line?.typical?.ai_calls && line.typical.ai_calls > 0 ? line.typical.ai_calls : CALLS_PER_REPORT)

// How long an update takes (R28): the steps that make no AI call, which every update runs (the
// numbers only too), then its AI calls at the pace of the rest of Liam's typical report:
// (seconds − code_seconds) / ai_calls a call. Before a typical report with its step times is
// known, or with one it can't use, 60 s (UPDATE_CODE_SECONDS) and 4 s a call (SECONDS_PER_CALL).
// The plan card, the Refresh confirm and the strip's time left all time updates by this.
export const UPDATE_CODE_SECONDS = 60
export const SECONDS_PER_CALL = 4
export function updateSeconds(calls: number, typical: LineTypical | null | undefined): number {
  const code = typical?.code_seconds
  if (typical && typical.seconds > 0 && typical.ai_calls > 0 && typeof code === 'number' && code >= 0 && code <= typical.seconds) {
    return code + calls * ((typical.seconds - code) / typical.ai_calls)
  }
  return UPDATE_CODE_SECONDS + calls * SECONDS_PER_CALL
}

// "37 of 212 done, about 12 hours left": the line's progress, each report being written counted
// as half done, and the rest shared between those going side by side. A full report takes `perReport`; an update its own time (updateSeconds).
export function lineProgress(line: LineState, perReport: number): string {
  const { total } = linePlace(line)
  const done = line.finished.length
  const takes = (item: LineItem) => (isUpdate(item) ? updateSeconds(item.calls ?? 0, line.typical) : perReport)
  const left = line.waiting.reduce((sum, item) => sum + takes(item), 0) + writingNow(line).reduce((sum, item) => sum + takes(item) / 2, 0)
  const seconds = left / lanes(writingNow(line).length + line.waiting.length, line.side_by_side)
  const head = `${done.toLocaleString('en-US')} of ${total.toLocaleString('en-US')} done`
  return seconds > 0 ? `${head}, ${aboutLong(seconds)} left` : head
}

// The warning before a big line starts: each company's first rated report in 30 days is logged
// for good, so Liam knows how many a line will add. Said, never blocking.
export function officialWarning(items: LineItem[]): string {
  const fresh = items.filter((item) => item.official).length
  if (fresh === 0) return ''
  return `Each first report is an official prediction for 30 days. ${fresh === 1 ? '1 new one' : `${fresh.toLocaleString('en-US')} new ones`} will be logged.`
}

// Names shown in a sentence, with the rest counted: "AAPL, MSFT, NVDA and 209 more".
export function someNames(names: string[], show: number = 6): string {
  if (names.length <= show + 1) return joinNames(names)
  return `${names.slice(0, show).join(', ')} and ${(names.length - show).toLocaleString('en-US')} more`
}

// The company a left-out line is about: its ticker when the engine's reason starts with it ("JPM is
// up to date."), else what was typed.
export function skipTicker(skip: LineSkip): string {
  return /^([A-Z][A-Z0-9.-]*) (?:has|is|was) /.exec(skip.reason)?.[1] ?? skip.query
}

// More than one company matches what was typed, so it was left out until it says which.
export const severalMatch = (skip: LineSkip): boolean => /^More than one company matches/.test(skip.reason)

// Why it was left out, to read after its ticker: "has a report from Nov 2", "not in the S&P 500",
// "matches more than one company. Did you mean United Rentals or United Airlines?".
export function skipReason(skip: LineSkip): string {
  if (severalMatch(skip)) return `matches more than one company.${/\. (Did you mean .*)$/.exec(skip.reason)?.[1].replace(/^/, ' ') ?? ''}`.replace(/\.$/, '')
  const why = skip.reason.replace(/\.$/, '')
  if (/^No S&P 500 company matches/.test(why) || / is not covered yet/.test(why)) return 'not in the S&P 500'
  const own = `${skipTicker(skip)} `
  return why.startsWith(own) ? why.slice(own.length) : why
}

// What the check left out, grouped by why, biggest group first after the not-founds: each with
// a heading and the companies, for the plan.
const SKIP_HEAD: Record<LineSkip['kind'], [string, string]> = {
  unknown: ['wasn’t found', 'weren’t found'],
  // SEC's filing list didn't answer for it, so the plan couldn't say what is out of date.
  unchecked: ['couldn’t be checked', 'couldn’t be checked'],
  recent: ['has a report from the last 30 days', 'have a report from the last 30 days'],
  // Leave out: any company with a finished report.
  has_report: ['has a report', 'have a report'],
  // An update with nothing out of date and no official slot open.
  up_to_date: ['is up to date', 'are up to date'],
  in_line: ['is already in the line', 'are already in the line'],
  twice: ['was listed twice', 'were listed twice'],
  // The take line's (Write takes on the Watchlist): no report to write a take from.
  no_report: ['has no report yet', 'have no report yet']
}
const SKIP_ORDER: LineSkip['kind'][] = ['unknown', 'unchecked', 'no_report', 'recent', 'has_report', 'up_to_date', 'in_line', 'twice']

export interface SkipGroup {
  kind: LineSkip['kind']
  head: string
  skips: LineSkip[]
}

export function skipGroups(skipped: LineSkip[]): SkipGroup[] {
  return SKIP_ORDER.flatMap((kind) => {
    const skips = skipped.filter((skip) => (skip.kind ?? 'unknown') === kind)
    if (skips.length === 0) return []
    const [one, many] = SKIP_HEAD[kind]
    return [{ kind, head: `${plural(skips.length, 'company', 'companies')} ${skips.length === 1 ? one : many}`, skips }]
  })
}

// A time on Liam's clock: "3:40 pm", with the day when it isn't today ("3:40 pm tomorrow",
// "3:40 pm on Tue 10 Nov").
export function clockTime(iso: string, now: Date = new Date()): string {
  const at = new Date(iso)
  if (Number.isNaN(at.getTime())) return iso
  const time = at.toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' }).replace(/\s?([AP])M$/i, (_, h: string) => ` ${h.toLowerCase()}m`)
  const day = (d: Date) => `${d.getFullYear()}-${d.getMonth()}-${d.getDate()}`
  const tomorrow = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1)
  if (day(at) === day(now)) return time
  if (day(at) === day(tomorrow)) return `${time} tomorrow`
  // Month first, as the app writes dates: "9:05 am on Wed, Nov 11".
  return `${time} on ${at.toLocaleDateString('en-US', { weekday: 'short', month: 'short', day: 'numeric' })}`
}

// Whether the line waits for something to reset and then carries on by itself.
export const waitsByItself = (pause: LinePause | null | undefined): boolean => Boolean(pause?.wait_until)

const percent = (used: number | null | undefined) => (typeof used === 'number' ? `${Math.round(used * 100)}%` : null)

// What a paused line is waiting for, in a sentence: the time it was set to start; a usage limit or
// the 5-hour window, to reset by itself; the weekly window past 80%, for Liam's yes.
export function waitText(pause: LinePause, now: Date = new Date()): string {
  const at = pause.wait_until ? clockTime(pause.wait_until, now) : null
  if (pause.code === SCHEDULED && at) return `The line starts by itself at ${at}.`
  if (pause.code === 'USAGE_LIMIT' && at) return pause.reset_at ? `Waiting for your usage limit to reset at ${at}. The line carries on by itself then.` : `Your plan’s usage limit is reached. Trying again at ${at}.`
  if (pause.code === USAGE_HIGH && at) {
    const used = percent(pause.used)
    return `Your plan’s 5-hour usage is ${used ? `at ${used}` : 'close to its limit'}. Waiting for it to reset at ${at}, so you keep the rest. The line carries on by itself then.`
  }
  if (pause.code === USAGE_WEEK) {
    const used = percent(pause.used)
    return `Your plan’s weekly usage is ${used ? `at ${used}` : 'close to its limit'}. Carry on writing the line?`
  }
  return pause.message
}

// The same, in the few words the sidebar's status line has room for: "Paused until 8:30 pm".
export function pausedText(pause: LinePause, now: Date = new Date()): string {
  const at = pause.wait_until ? clockTime(pause.wait_until, now) : null
  if (!at) return 'Paused'
  return pause.code === SCHEDULED ? `Starts at ${at}` : `Paused until ${at}`
}

// About how long a number of reports take, by the usual time of one (seconds): minutes for a
// few, hours for a long line ("about 14 hours"), days past three.
export function lineTime(reports: number, perReport: number = usualReport(), sideBySide?: number): string {
  return aboutLong((reports * perReport) / lanes(reports, sideBySide))
}

export function aboutLong(seconds: number): string {
  const hours = seconds / 3600
  if (hours < 1.5) return about(seconds)
  if (hours < 72) return `about ${Math.round(hours)} hours`
  return `about ${Math.round(hours / 24)} days`
}

export const usualReport = (times: Record<string, number> = USUAL) => Object.values(times).reduce((sum, s) => sum + s, 0)

const count = (n: number) => n.toLocaleString('en-US')

// Whether the line will write an updated version of the company (it has a finished report).
export const isUpdate = (item: LineItem) => item.kind === 'update'

// Whether a plan is about companies with a report being updated: updates in it, or companies
// its SEC check found up to date or couldn't check. Its card counts each kind (planSummary).
export const plansUpdates = (plan: LinePlan) => plan.items.some(isUpdate) || plan.skipped.some((s) => s.kind === 'up_to_date' || s.kind === 'unchecked')

// What a plan takes: its updates and full reports, their AI calls and the seconds in all. A full
// report takes `perReport` seconds and `callsPerReport` calls; an update the calls the engine's
// check found for what is out of date now (0 for the numbers only), and its time by updateSeconds.
export interface PlanCost {
  updates: number
  full: number
  calls: number
  seconds: number
}
export function planCost(items: LineItem[], perReport: number, callsPerReport: number, typical: LineTypical | null | undefined, sideBySide?: number): PlanCost {
  const updates = items.filter(isUpdate)
  const full = items.length - updates.length
  return {
    updates: updates.length,
    full,
    calls: updates.reduce((sum, item) => sum + (item.calls ?? 0), 0) + full * callsPerReport,
    seconds: (updates.reduce((sum, item) => sum + updateSeconds(item.calls ?? 0, typical), 0) + full * perReport) / lanes(items.length, sideBySide)
  }
}

// How many of a plan with updates will be official predictions, and when more can be: "3 will be
// official predictions; the next 20 open Dec 8." A slot's day is the day a company's 30 days end,
// so it opens during that day.
export function officialCount(items: LineItem[], next?: SlotDay, now: Date = new Date()): string {
  const official = items.filter((item) => item.official).length
  const lead = official === 0 ? 'None will be official predictions' : official === 1 ? '1 will be an official prediction' : `${count(official)} will be official predictions`
  return `${lead}${next ? `; ${slotClause(next, now)}` : ''}.`
}

// The counts, cost and official predictions of a plan with updates, as a sentence (the Watchlist's
// Add to the line): "312 updates, 12 full reports, 176 up to date. About 1,600 AI calls, about 9
// hours. 3 will be official predictions; the next 20 open Dec 8." Companies SEC's filing list
// didn't answer for are counted at the end.
export function planSummary(plan: LinePlan, perReport: number, callsPerReport: number, now: Date = new Date()): string {
  const { updates, full, calls, seconds } = planCost(plan.items, perReport, callsPerReport, plan.line.typical, plan.line.side_by_side)
  const upToDate = plan.skipped.filter((s) => s.kind === 'up_to_date').length
  const unchecked = plan.skipped.filter((s) => s.kind === 'unchecked').length
  const out: string[] = []
  const counts = [
    updates > 0 ? `${count(updates)} ${updates === 1 ? 'update' : 'updates'}` : '',
    full > 0 ? `${count(full)} ${full === 1 ? 'full report' : 'full reports'}` : '',
    upToDate > 0 ? `${count(upToDate)} up to date` : ''
  ].filter(Boolean)
  if (counts.length > 0) out.push(`${counts.join(', ')}.`)
  // The numbers only still take their steps without AI: "No AI calls, about 2 min."
  if (plan.items.length > 0) out.push(`${calls > 0 ? `About ${count(calls)} AI ${calls === 1 ? 'call' : 'calls'}` : 'No AI calls'}, ${aboutLong(seconds)}.`)
  const next = plan.next_slots?.[0]
  if (plan.items.length > 0) out.push(officialCount(plan.items, next, now))
  else if (next) out.push(slotsOpen(next, now))
  if (unchecked > 0) out.push(`${count(unchecked)} couldn’t be checked: SEC’s filing list didn’t answer.`)
  return out.join(' ')
}

// While a plan checks SEC's filing list for each company with a report (plan_progress notes):
// "Checking 120 of 500 companies…", or just "Checking…" until the first note.
export function checkingText(progress: PlanProgress | null | undefined): string {
  if (!progress || progress.total <= 0) return 'Checking…'
  return `Checking ${count(progress.done)} of ${count(progress.total)} ${progress.total === 1 ? 'company' : 'companies'}…`
}

// When official predictions open again, from the plan's soonest slot day (the day a company's 30
// days end, so a slot opens during it): "the next 20 open Dec 8", "the next one opens Dec 7".
export const slotClause = (next: SlotDay, now: Date = new Date()): string =>
  next.count === 1 ? `the next one opens ${shortDate(next.day, now)}` : `the next ${count(next.count)} open ${shortDate(next.day, now)}`
// The same with nothing to write: "The next 20 official slots open Dec 8."
export const slotsOpen = (next: SlotDay, now: Date = new Date()): string =>
  next.count === 1 ? `The next official slot opens ${shortDate(next.day, now)}.` : `The next ${count(next.count)} official slots open ${shortDate(next.day, now)}.`

// What the line's companies will do to the prediction log, said before it starts. A company's
// first rated report in 30 days is its official prediction, as for a single report. When none
// can be, `next` (the plan's soonest slot day) says when the first slots open again.
export function officialNote(items: LineItem[], next?: SlotDay, now: Date = new Date()): string {
  const fresh = items.filter((item) => item.official)
  const repeat = items.filter((item) => !item.official)
  if (items.length === 0) return ''
  if (repeat.length === 0) return items.length === 1 ? 'It will be a new official prediction in your log.' : `Each will be a new official prediction in your log.`
  const names = someNames(repeat.map((item) => item.ticker))
  const was = repeat.length === 1 ? 'was' : 'were'
  if (fresh.length === 0) return `None will be a new official prediction: ${names} ${was} rated in the last 30 days${next ? `; ${slotClause(next, now)}` : ''}.`
  const lead = fresh.length === 1 ? '1 of these will be a new official prediction' : `${fresh.length} of these will be new official predictions`
  return `${lead} in your log. ${names} ${was} rated in the last 30 days, so ${repeat.length === 1 ? 'it won’t be' : 'they won’t be'}.`
}

export function joinNames(names: string[]): string {
  if (names.length <= 1) return names.join('')
  return `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}`
}

// The company Carry on writes again first: the line is paused by a report that couldn't start,
// or failed part-way and can't resume, so the engine names no run to resume (batch.py,
// `_put_back_unstarted`). With `runId`, only if it is that run's company.
export function writesAgain(line: LineState | null, runId?: string): LineItem | null {
  const pause = line?.paused
  if (!line || !pause || pause.run_id || !PAUSES.has(pause.code)) return null
  const last = [...line.finished].reverse().find((item) => item.code === pause.code && (item.run_id === null || item.resumable === false))
  if (!last || (runId !== undefined && last.run_id !== runId)) return null
  return last
}

// How a finished report in the line went, in a word or two.
export function outcomeText(item: LineItem): string {
  if (item.outcome === 'ready') return 'Ready'
  if (item.outcome === 'cancelled') return 'Cancelled'
  if (item.outcome === 'stopped') return item.report_id ? 'Stopped, report so far saved' : 'Stopped'
  return 'Didn’t finish'
}

// The Done list's headline: "4 ready, 1 stopped".
export function doneCount(finished: LineItem[]): string {
  const ready = finished.filter((item) => item.outcome === 'ready').length
  const cancelled = finished.filter((item) => item.outcome === 'cancelled').length
  const stopped = finished.length - ready - cancelled
  return [ready ? `${ready} ready` : '', stopped ? `${stopped} stopped` : '', cancelled ? `${cancelled} cancelled` : ''].filter(Boolean).join(', ') || 'Nothing finished'
}

// Companies the engine couldn't start, new in the line since the last note: their run never
// began, so no run note says so.
export function newlyUnstarted(before: LineState | null, after: LineState): LineItem[] {
  const seen = before?.finished.length ?? 0
  return after.finished.slice(seen).filter((item) => item.run_id === null && item.outcome === 'failed')
}
