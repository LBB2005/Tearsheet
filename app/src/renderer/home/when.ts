// When a new line starts: now, tonight at 11:00 pm, or when the plan's 5-hour usage window resets.
// The engine holds a line that starts later (batch.py, SCHEDULED) and starts it by itself at the
// time, also after Tearsheet opens again. Past 11 at night there is no 11:00 pm left today, so
// Tonight becomes Tomorrow night. A reset time Tearsheet doesn't know can't be picked.

import type { LineState } from '../../shared/protocol'
import { aboutLong, clockTime, lineGoing, REOPENED, SCHEDULED } from './line'

export type When = 'now' | 'tonight' | 'resets'

const TONIGHT_HOUR = 23

export interface WhenChoice {
  key: When
  label: string
  // When the line starts (ISO), or null for now.
  at: string | null
  // Why it can't be picked, or null.
  off: string | null
}

export function tonight(now: Date = new Date()): { at: Date; tomorrow: boolean } {
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate(), TONIGHT_HOUR)
  if (now.getTime() < today.getTime()) return { at: today, tomorrow: false }
  return { at: new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1, TONIGHT_HOUR), tomorrow: true }
}

// `resetsAt`: the line's usage_resets_at, the next reset the engine knows of, if it does.
export function whenChoices(resetsAt: string | null | undefined, now: Date = new Date()): WhenChoice[] {
  const night = tonight(now)
  const resets = resetsAt && new Date(resetsAt).getTime() > now.getTime() ? resetsAt : null
  return [
    { key: 'now', label: 'Start now', at: null, off: null },
    { key: 'tonight', label: night.tomorrow ? 'Tomorrow night' : 'Tonight', at: night.at.toISOString(), off: null },
    { key: 'resets', label: 'When usage resets', at: resets, off: resets ? null : 'Your usage reset time isn’t known until a report has run.' }
  ]
}

// Past this a clock time says less than how long it takes.
const LONG = 12 * 3600

// "Starts now, done about 10:56 pm", "Starts at 11:00 pm, takes about 14 hours".
export function whenText(choice: WhenChoice, seconds: number, now: Date = new Date()): string {
  const start = choice.at ? new Date(choice.at) : now
  const lead = choice.at ? `Starts at ${clockTime(choice.at, now)}` : 'Starts now'
  if (seconds >= LONG) return `${lead}, takes ${aboutLong(seconds)}.`
  return `${lead}, done about ${clockTime(new Date(start.getTime() + seconds * 1000).toISOString(), now)}.`
}

// What the line does with companies added now: they start a line of their own (`fresh`, when it
// can also be scheduled), wait behind the reports under way (`going`), start with a line set for
// later (`scheduled`), or wait until a paused line carries on (`paused`). A line left from last
// time (REOPENED) carries on as companies join it, so it counts as fresh.
export type Joins = 'fresh' | 'going' | 'scheduled' | 'paused'
export function joins(line: LineState | null, busy: boolean): Joins {
  const code = line?.paused?.code
  if (code === SCHEDULED) return 'scheduled'
  if (code && code !== REOPENED) return 'paused'
  return busy || lineGoing(line) ? 'going' : 'fresh'
}

export function joinsText(how: Exclude<Joins, 'fresh'>, line: LineState | null, n: number, now: Date = new Date()): string {
  const one = n === 1
  if (how === 'scheduled') return `${one ? 'It joins' : 'They join'} the line that starts at ${clockTime(line?.paused?.wait_until ?? '', now)}.`
  if (how === 'paused') return `The line is paused. ${one ? 'It starts' : 'They start'} once it carries on.`
  return one ? 'It starts once the reports before it are done.' : 'They start once the reports before them are done.'
}
