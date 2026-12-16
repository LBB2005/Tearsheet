// Pure logic for the prediction log (pages/Log.tsx, the spec's "Prediction log"): each
// prediction's grades in plain words, the next grade to come, the toolbar's line, and what "Grade
// what is due" says when it finishes. Only real predictions and real grades are described; there are
// no examples.

import type { CallResult } from '../../preload/api'
import type { Grade, GradeResult, PredictionSummary } from '../../shared/protocol'
import { addMonths, HORIZONS, isoDay } from '../home/since'
import { shortDate } from '../nav'
import { moveText } from './since'

// Each horizon's grade under the newest grading rules (older versions stay in the database).
export function latest(grades: Grade[]): Grade[] {
  const by = new Map<number, Grade>()
  for (const g of grades) {
    const seen = by.get(g.horizon_months)
    if (!seen || g.grading_version > seen.grading_version) by.set(g.horizon_months, g)
  }
  return [...by.values()].sort((a, b) => a.horizon_months - b.horizon_months)
}

export interface GradedHorizon {
  months: number
  label: string
  verdict: 'hit' | 'miss' | 'none'
  // The pill's word.
  text: string
  // Against the peers and the range, when known.
  detail: string
}

function describe(g: Grade): GradedHorizon {
  const verdict = g.hit === null ? 'none' : g.hit ? 'hit' : 'miss'
  const detail = [g.excess === null ? '' : `${moveText(g.excess)} vs peers`, g.inside_range === null ? '' : g.inside_range ? 'inside the range' : 'outside the range'].filter(Boolean).join(', ')
  return { months: g.horizon_months, label: `${g.horizon_months} months`, verdict, text: verdict === 'none' ? 'no peer data' : verdict, detail }
}

// The horizons not graded yet, with their due dates (the run's calendar day plus the months, as
// the engine counts them).
function ungraded(p: PredictionSummary): { months: number; due: string }[] {
  const graded = new Set(p.grades.map((g) => g.horizon_months))
  return HORIZONS.filter(([months]) => !graded.has(months)).map(([months]) => ({ months, due: addMonths(p.run_at.slice(0, 10), months) }))
}

// A date gone by is graded as the app opens, once its prices are in; until then it is due now.
const dueText = (due: string, now: Date) => (due < isoDay(now) ? 'due now' : `due ${shortDate(due, now)}`)

// One prediction's Grades cell: what is graded, then the next grade due (null once all are in).
export function gradeCells(p: PredictionSummary, now: Date = new Date()): { graded: GradedHorizon[]; next: string | null } {
  const next = ungraded(p)[0]
  return { graded: latest(p.grades).map(describe), next: next ? `${next.months}-month grade ${dueText(next.due, now)}` : null }
}

// The table's Next grade column: the next horizon and its day ("3 months", "Feb 10, 2027" or
// "due now"), or null once every grade is in.
export function nextGrade(p: PredictionSummary, now: Date = new Date()): { months: number; when: string } | null {
  const next = ungraded(p)[0]
  if (!next) return null
  return { months: next.months, when: next.due < isoDay(now) ? 'due now' : shortDate(next.due, now) }
}

// The next grade to come in over these predictions: its day, how far along the wait is for the
// prediction it belongs to, and how many are due that day. Null once every grade is in.
export interface FirstGrade {
  months: number
  // "Feb 7, 2027", or "Due now" until a day gone by is graded.
  when: string
  waited: number
  days: number
  count: number
}

const dayNumber = (iso: string) => Date.UTC(Number(iso.slice(0, 4)), Number(iso.slice(5, 7)) - 1, Number(iso.slice(8, 10))) / 86_400_000

export function firstGrade(predictions: PredictionSummary[], now: Date = new Date()): FirstGrade | null {
  const waiting = predictions.flatMap((p) => ungraded(p).map((g) => ({ ...g, made: p.run_at.slice(0, 10) })))
  const first = waiting.reduce<(typeof waiting)[number] | null>((a, b) => (a === null || b.due < a.due ? b : a), null)
  if (!first) return null
  const days = dayNumber(first.due) - dayNumber(first.made)
  return {
    months: first.months,
    when: first.due < isoDay(now) ? 'Due now' : shortDate(first.due, now),
    waited: Math.max(0, Math.min(days, dayNumber(isoDay(now)) - dayNumber(first.made))),
    days,
    count: waiting.filter((g) => g.due === first.due).length
  }
}

// The line under the scoreboard: how the grades stand, in the bold part, and what comes next.
export function gradesLine(predictions: PredictionSummary[], now: Date = new Date()): { bold: string; rest: string } {
  const grades = predictions.flatMap((p) => latest(p.grades))
  const withPeers = grades.filter((g) => g.hit !== null)
  const first = firstGrade(predictions, now)
  if (grades.length > 0) {
    const hits = withPeers.filter((g) => g.hit === true).length
    return {
      bold: `${grades.length} ${grades.length === 1 ? 'grade' : 'grades'} so far`,
      rest: withPeers.length ? `${hits} of ${withPeers.length} ${withPeers.length === 1 ? 'was a hit' : 'were hits'} against the peers.` : grades.length === 1 ? 'it had no peer data.' : 'none had peer data.'
    }
  }
  const next = !first ? '' : first.when === 'Due now' ? 'the first is due now. ' : `the first is due ${first.when}. `
  return { bold: 'Nothing graded yet', rest: `${next}Each prediction is graded at 3, 6 and 12 months: a hit or a miss against the peers, and whether the price ended inside the range.` }
}

// The toolbar's line under "Prediction log".
export function logSubtitle(predictions: PredictionSummary[]): string {
  if (predictions.length === 0) return 'Nothing logged yet'
  const graded = predictions.reduce((sum, p) => sum + latest(p.grades).length, 0)
  return `${predictions.length} logged, ${graded} graded`
}

// What "Grade what is due" says when it finishes. A report running, or grading already under
// way, gets the engine's own sentence as it is.
export function gradedLine(reply: CallResult<GradeResult> | null): string {
  if (reply?.ok && reply.result) {
    const { graded, note } = reply.result
    if (graded === 0) return note || 'Nothing new was due.'
    const line = `Graded ${graded} new ${graded === 1 ? 'horizon' : 'horizons'}.`
    return note ? `${line} ${note}` : line
  }
  const code = reply?.error?.code
  const message = reply?.error?.message || 'Tearsheet’s engine didn’t answer.'
  if (code === 'GRADING_IN_PROGRESS' || code === 'RUN_IN_PROGRESS') return message
  return `Grading didn’t finish. ${message}`
}

// The rating's colour as a word (styles.css .rate): green Buy, amber Hold, red Sell.
export function rateClass(rating: string): string {
  return rating === 'Buy' || rating === 'Hold' || rating === 'Sell' ? `rate ${rating.toLowerCase()}` : 'rate'
}
