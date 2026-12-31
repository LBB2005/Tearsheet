// Pure logic for the run view (RunView.tsx): which step a run is on, the toolbar's title and the
// page's line under its heading, the five stages with what each has done in plain words, their
// times, the AI calls made and under way, and the Done box. The live counts come from the engine's
// tally (protocol Tally), the steps from its progress notes; the times are the app's own clock.

import { about, calls, clock, noteStep, parallelOf, usualTimes, type StepTimes } from '../../shared/pace'
import type { LineItem, Tally } from '../../shared/protocol'
import { REPORT_STEPS, stepsBehind, type StepStates } from '../../shared/steps'

export interface RunFailure {
  message: string
  code: string
  resetAt?: string | null
  fix?: string | null
  // The step the engine says the run stopped at (run_failed's `step`), if it named one.
  step?: string | null
  // Whether Resume can carry the run on (run_failed's `resumable`). A stopped run can; one that
  // failed (no network, SEC blocking, any engine error) can't, and starts again instead.
  // Left out: it can (Resume, as before the engine said).
  resumable?: boolean
}

// What the engine's notes have said about a run so far.
export interface RunNotes {
  steps: StepStates
  times: StepTimes
  tally: Tally | null
  // When each call under way (the tally's `now`) was first seen, by the app's clock.
  seen: Record<string, number>
  // When the run began, by the app's clock: its first note, or the start if none came first.
  startedAt: number
}

export interface RunState extends RunNotes {
  runId: string
  // The company the engine resolved in step 1 (run_report's answer).
  ticker: string | null
  name: string | null
  reportId: string | null
  // When the report was ready, by the app's clock.
  readyAt?: number | null
  failure: RunFailure | null
}

// One of the line's other reports, being written beside the one the run view shows.
export interface Beside {
  item: LineItem
  run: RunState
}

export const TOTAL = REPORT_STEPS.length

export const freshNotes = (at: number): RunNotes => ({ steps: {}, times: {}, tally: null, seen: {}, startedAt: at })

// One of the engine's notes (progress, run_tally) added to what is known of a run.
export function withNote<R extends RunNotes>(r: R, method: string, params: Record<string, unknown>, at: number): R {
  if (method === 'progress') {
    const step = String(params.step_name)
    const state = String(params.state)
    return { ...r, steps: { ...r.steps, [step]: state }, times: noteStep(r.times, step, state, at) }
  }
  if (method === 'run_tally' && params.tally) {
    const tally = params.tally as Tally
    const seen = { ...r.seen }
    for (const name of tally.now ?? []) if (seen[name] === undefined) seen[name] = at
    return { ...r, tally, seen }
  }
  return r
}

// The step the run is on (0–13), or 14 once the report is ready. A stopped run is at the step
// the engine names: after a usage limit the pipeline still fills in the numbers, checks and
// saves the report so far, so the furthest step done would say 14. A stopped run is never ready.
export function runStep(run: RunState, ready: boolean): number {
  if (run.failure) {
    const at = REPORT_STEPS.indexOf(run.failure.step as (typeof REPORT_STEPS)[number])
    if (at >= 0) return at
  } else if (ready && run.reportId) return TOTAL
  return Math.min(stepsBehind(run.steps), TOTAL - 1)
}

// ---------- the five stages ----------

// The New report page lists the same names before anything runs, as what a report goes through.
export const STAGES = [
  { name: 'Gather the data', from: 0, to: 4, stopped: 'Stopped while downloading the data' },
  { name: 'Score and range', from: 4, to: 8, stopped: 'Stopped while working out the numbers' },
  { name: 'Read the filings', from: 8, to: 10, stopped: 'Stopped while reading the sources' },
  { name: 'Write the sections', from: 10, to: 12, stopped: 'Stopped while writing' },
  { name: 'Check every claim', from: 12, to: 14, stopped: 'Stopped while checking' }
] as const

// Done (d), under way (now), where a stopped run stopped (x), or not reached (w).
export type StageMark = 'd' | 'now' | 'x' | 'w'

export function stageOf(step: number): number {
  return Math.max(0, STAGES.findIndex((s) => step >= s.from && step < s.to))
}

export function stageMark(run: RunState, ready: boolean, k: number): StageMark {
  const at = runStep(run, ready)
  const { from, to } = STAGES[k]
  if (at >= to) return 'd'
  if (at >= from) return run.failure ? 'x' : 'now'
  // After a stop, the steps that ran on (the report so far) count as done.
  return run.failure && stepsBehind(run.steps) >= to ? 'd' : 'w'
}

function stageStart(run: RunState, k: number): number | undefined {
  const { from, to } = STAGES[k]
  for (let j = from; j < to; j++) {
    const at = run.times[REPORT_STEPS[j]]?.started
    if (at !== undefined) return at
  }
  return k === 0 ? run.startedAt : undefined
}

function stageEnd(run: RunState, k: number): number | undefined {
  const next = k + 1 < STAGES.length ? stageStart(run, k + 1) : (run.readyAt ?? undefined)
  if (next !== undefined) return next
  let end: number | undefined
  for (let j = STAGES[k].from; j < STAGES[k].to; j++) {
    const done = run.times[REPORT_STEPS[j]]?.done
    if (done !== undefined) end = Math.max(end ?? done, done)
  }
  return end
}

// A stage's time: how long it took, how long it has taken so far, or for one not reached yet, how
// long it usually takes.
export function stageTime(run: RunState, ready: boolean, k: number, now: number): string {
  const mark = stageMark(run, ready, k)
  if (mark === 'w') {
    const usual = usualTimes(run.tally)
    return about(REPORT_STEPS.slice(STAGES[k].from, STAGES[k].to).reduce((sum, s) => sum + usual[s], 0))
  }
  const start = stageStart(run, k)
  if (start === undefined) return ''
  if (mark === 'now') return clock(now - start)
  const end = mark === 'd' ? stageEnd(run, k) : undefined
  if (end === undefined) return ''
  const ms = Math.max(0, end - start)
  return ms < 60_000 ? `${Math.max(1, Math.round(ms / 1000))} s` : clock(ms)
}

const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`
const ordinal = (n: number) => {
  const r = n % 100
  return `${n}${r >= 11 && r <= 13 ? 'th' : (['th', 'st', 'nd', 'rd'][n % 10] ?? 'th')}`
}
const capital = (s: string) => s.charAt(0).toUpperCase() + s.slice(1)
const writerOf = (t: Tally | null) => t?.writer ?? 'the AI tool'
const checkerOf = (t: Tally | null) => t?.checker ?? `a fresh ${writerOf(t)} session`

// What a stage has done, in plain words, or for one not reached yet, what it will do.
export function stageLine(run: RunState, ready: boolean, k: number): string {
  const mark = stageMark(run, ready, k)
  const t = run.tally
  if (mark === 'w') {
    if (k === 1) return t?.companies ? `Scored against ${plural(t.companies - 1, 'peer')}, then the price range` : 'Scored against its peers, then the price range'
    if (k === 2) return '10-K, 10-Q, press releases and recent news'
    if (k === 3) return 'Six sections, every claim cited'
    if (k === 4) return 'Code and a second AI pass'
  }
  if (k === 0) {
    const parts: string[] = []
    const companies = t?.companies ?? null
    if (t?.prices && companies) parts.push(`prices for ${plural(companies, 'company', 'companies')}`)
    if (t?.facts && companies) parts.push(`SEC figures for ${t.facts} of ${companies}`)
    if (t?.filings) parts.push(plural(t.filings, 'filing'))
    if (t?.rates) parts.push('Treasury yields')
    if (t?.insider != null) parts.push(plural(t.insider, 'insider trade'))
    if (parts.length) return capital(parts.join(' · '))
    return companies ? `Found ${run.name ?? run.ticker ?? 'the company'} and ${plural(companies - 1, 'peer')}` : 'Finding the company and its peers'
  }
  if (k === 1) {
    if (mark !== 'd') return 'Working out the numbers'
    return t?.score != null ? `Metrics, peer score (${ordinal(Math.round(t.score))} percentile) and value worked out` : 'Metrics, peer score and value worked out'
  }
  if (k === 2) {
    const parts: string[] = []
    const reads = calls(t, 'extract')
    // No articles yet is "Finding recent news" until the reading starts.
    if (t?.articles != null && (t.articles > 0 || reads)) parts.push(plural(t.articles, 'recent article'))
    if (reads) parts.push(`${reads.done} of ${reads.total} AI reads done`)
    if (t?.evidence) parts.push(plural(t.evidence, 'piece of evidence', 'pieces of evidence'))
    return parts.length ? capital(parts.join(' · ')) : 'Finding recent news'
  }
  if (k === 3) {
    const done = calls(t, 'narrate')
    return done ? `${done.done} of ${plural(done.total, 'section')} written by ${writerOf(t)}` : `Writing with ${writerOf(t)}`
  }
  const done = calls(t, 'verify')
  const kept = t?.claims_kept ?? 0
  const removed = t?.claims_removed ?? 0
  const claims = kept + removed > 0 ? ` · ${plural(kept, 'claim')} kept, ${removed} removed` : ''
  return (done ? `${done.done} of ${plural(done.total, 'section')} checked by ${checkerOf(t)}` : `Checking with ${checkerOf(t)}`) + claims
}

const FETCHING: Record<string, string> = {
  prices: 'Bringing prices up to date',
  filings: 'The company’s latest filings',
  'peer filings': 'Peers’ annual reports',
  rates: 'Treasury yields from FRED',
  'insider trades': 'Insider trades (Form 4)'
}

export interface LiveRow {
  name: string
  // 0–1 for its bar, or null for no bar.
  frac: number | null
}

// What the stage under way is doing now: one row while data downloads, else a row per AI
// call under way, each with its bar (its time so far against a call's usual time).
export function liveRows(run: RunState, ready: boolean, now: number): LiveRow[] {
  if (run.failure) return []
  const at = runStep(run, ready)
  if (at >= TOTAL) return []
  const step = REPORT_STEPS[at]
  const t = run.tally
  if (step === 'resolve') return [{ name: 'Finding the company and its peers', frac: null }]
  if (step === 'fetch') {
    if (t?.fetching === 'facts') return [{ name: `SEC figures, ${t.facts ?? 0} of ${t.companies ?? 0} companies`, frac: t.companies ? (t.facts ?? 0) / t.companies : null }]
    return [{ name: FETCHING[t?.fetching ?? ''] ?? 'Starting the downloads', frac: null }]
  }
  if (step === 'normalize' || step === 'text') return [{ name: 'Splitting the filings into sections', frac: null }]
  if (step === 'news') return [{ name: 'Finding recent news', frac: null }]
  const counted = calls(t, step)
  if (!counted || !t?.now?.length) return []
  const item = (usualTimes(t)[step] * parallelOf(t)) / counted.total
  return t.now.map((name) => {
    const since = run.seen[name]
    return { name, frac: since === undefined || item <= 0 ? 0 : Math.min(0.9, Math.max(0, (now - since) / 1000) / item) }
  })
}

// When the engine last said a step started or was done: a stopped run's clock stands there.
export function lastNote(run: RunState): number {
  return Object.values(run.times).reduce((last, t) => Math.max(last, t.started ?? 0, t.done ?? 0), run.startedAt)
}

// The report's AI calls, made and in all: reading sources, writing sections, checking them. Each
// kind's number is known once its step starts (and a step that passed without one made none, as in
// an update), so until the last one is, the total is the usual number (`typical`, or what is known
// already when that is more) and `exact` is false.
export function aiCalls(run: RunState, ready: boolean, typical: number): { done: number; total: number; exact: boolean } {
  const at = runStep(run, ready)
  const kinds = (['extract', 'narrate', 'verify'] as const).map((step) => ({ counted: calls(run.tally, step), past: at > REPORT_STEPS.indexOf(step) }))
  const done = kinds.reduce((sum, k) => sum + (k.counted?.done ?? 0), 0)
  const known = kinds.reduce((sum, k) => sum + (k.counted?.total ?? 0), 0)
  const exact = kinds.every((k) => k.counted !== null || k.past)
  return { done, total: exact ? known : Math.max(typical, known), exact }
}

// The Done box: how long the run took, the claims kept, the rating, and where the score and the
// base price came out. `base` (the report's own base price) and
// `official` come from outside the run; what isn't known is left out.
export function doneFacts(run: RunState, base: string | null = null, official: boolean | null = null): { title: string; took: string; claims: string | null; rating: string | null; result: string | null } {
  const t = run.tally
  const claims = t?.claims_kept != null ? `${plural(t.claims_kept, 'claim')} kept, ${t.claims_removed ?? 0} removed by ${checkerOf(t)}` : null
  const numbers = [t?.score != null ? `score ${Math.round(t.score)}` : null, base ? `base ${base}` : null].filter(Boolean).join(', ')
  const says = official === null || !t?.rating ? null : official ? 'It’s an official prediction, graded at 3, 6 and 12 months.' : 'It isn’t an official prediction: only a company’s first rated report in 30 days is.'
  return {
    title: `${run.ticker ?? run.name ?? 'The'} report written`,
    took: clock((run.readyAt ?? run.startedAt) - run.startedAt),
    claims,
    rating: t?.rating ?? (t?.score != null ? 'Rating withheld' : null),
    result: [numbers ? `${capital(numbers)}.` : null, says].filter(Boolean).join(' ') || null
  }
}

// The toolbar's title and subtitle while the run view shows. The company, its stage and the time
// left are on the page and in the sidebar.
export function runTitle(run: RunState, ready: boolean): { title: string; subtitle: string } {
  const title = 'New report'
  const k = runStep(run, ready)
  if (k === TOTAL) return { title, subtitle: 'The report is ready' }
  if (run.failure) return { title, subtitle: STAGES[stageOf(k)].stopped }
  return { title, subtitle: 'The report line is running' }
}

// The line under the page's heading: what is going on, and how many more wait in the line
// (`more`), with `beside` being written at the same time. `until` is when a line paused by the usage limit carries on by itself ("2:00 am").
export function runSub(run: RunState, ready: boolean, more: number, until: string | null, beside = 0): string {
  const others = `${more.toLocaleString('en-US')} more ${more === 1 ? 'is' : 'are'} on the line`
  if (runStep(run, ready) === TOTAL) return more > 0 ? `Report written. ${others}.` : 'Report written. Add more companies whenever you like.'
  if (run.failure) {
    if (run.failure.code === 'USAGE_LIMIT') return until ? `Paused at the usage limit. The line picks up at ${until}.` : 'Paused at the usage limit.'
    return run.failure.resumable === false ? 'The report stopped.' : 'The report stopped. Nothing gathered so far is lost.'
  }
  if (beside > 0) return `${beside + 1} reports at a time.${more > 0 ? ` ${others} after these.` : ' You can add more while they run.'}`
  return more > 0 ? `${others} after this one.` : 'You can add more while it runs.'
}

// What a start or a resume refused while past predictions are graded says.
export const GRADING_FIRST = 'Tearsheet is grading past predictions first. Try again in a few minutes.'

// What a start or a resume refused while a company's full price history downloads says.
export const HISTORY_FIRST = 'Tearsheet is downloading a price history for the chart. Try again in a minute.'

// What a start refused while the safety check runs says: the report joins the line instead.
export const CHECK_FIRST = 'The safety check is running. The report joins the line.'

// Why a start or a resume was refused, as a plain line: grading, a history download or the
// safety check first, another run (or a cancelled one still stopping), else the engine's own
// sentence.
export function refusal(code: string | undefined, message: string | undefined, stopping: boolean): string {
  if (code === 'GRADING_IN_PROGRESS') return GRADING_FIRST
  if (code === 'HISTORY_DOWNLOADING') return HISTORY_FIRST
  if (code === 'SAFETY_CHECK_RUNNING') return CHECK_FIRST
  if (code === 'RUN_IN_PROGRESS') {
    return stopping ? 'The cancelled report is still stopping. Try again in a minute.' : 'A report is already running. You can start another when it finishes.'
  }
  // The engine's words name the run id and its status ("Run run-2026… is failed, so it can't be
  // resumed"); a run that ended with an error starts again from scratch (UI sweep, 15 Nov 2026).
  if (code === 'NOT_RESUMABLE') return NOT_RESUMABLE
  return message || 'The report didn’t start.'
}

export const NOT_RESUMABLE = 'This report can’t carry on from where it stopped. Start a new report on the company instead.'
