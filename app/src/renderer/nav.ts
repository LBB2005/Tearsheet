// Pure logic for the app shell: the pages, ⌘[ and ⌘] through the sidebar's companies, and the
// sidebar's status line.

import type { CompanyRow, LockdownState, SearchHit } from '../shared/protocol'
import type { ToolKind } from '../shared/tools'
import type { SafetyState } from './setup/state/safety'

export type Page = 'setup' | 'home' | 'report' | 'log' | 'watch' | 'dig' | 'ask' | 'settings'

// The company before or after `current` (a ticker) in the sidebar's list, wrapping around at
// both ends. With no current company, or one not in the list, going forward starts at the first
// company and going back at the last.
export function nextCompany(list: CompanyRow[], current: string | null, dir: 1 | -1): string | null {
  if (list.length === 0) return null
  const at = current === null ? -1 : list.findIndex((c) => c.ticker === current)
  if (at < 0) return (dir === 1 ? list[0] : list[list.length - 1]).ticker
  return list[(at + dir + list.length) % list.length].ticker
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

// A stored date (YYYY-MM-DD) as the spec writes it: "Nov 5", with the year when it isn't this
// year's. It is read as a calendar day, so no time zone moves it.
export function shortDate(iso: string, now: Date = new Date()): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso)
  if (!m) return iso
  const [year, month, day] = [Number(m[1]), Number(m[2]), Number(m[3])]
  if (month < 1 || month > 12) return iso
  const text = `${MONTHS[month - 1]} ${day}`
  return year === now.getFullYear() ? text : `${text}, ${year}`
}

// The day a timestamp falls on here, on Liam's clock: an update written at 10:02 pm on 27 Nov
// (6:02 am on the 28th in UTC, as the engine stores it) is from 27 Nov, as the sidebar's Today
// and Yesterday groups go by (reportList.ts). A plain date (YYYY-MM-DD) is that day as it is.
export function localDay(iso: string): [number, number, number] | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})(T.*)?$/.exec(iso)
  if (!m) return null
  const at = m[4] ? new Date(iso) : null
  if (at && !Number.isNaN(at.getTime())) return [at.getFullYear(), at.getMonth() + 1, at.getDate()]
  return [Number(m[1]), Number(m[2]), Number(m[3])]
}

// That local day as shortDate writes it: "Nov 27". Anything it can't read is left as it came.
export function localDate(iso: string, now: Date = new Date()): string {
  const day = localDay(iso)
  if (!day) return iso
  const pad = (n: number) => String(n).padStart(2, '0')
  return shortDate(`${day[0]}-${pad(day[1])}-${pad(day[2])}`, now)
}

// A date the engine wrote out for the reader ("6 Nov 2026"), or a stored one (2026-11-06), as the
// app writes dates: "Nov 6" (shortDate). Anything else is left as it came.
export function dayText(text: string, now: Date = new Date()): string {
  const m = /^(\d{1,2}) ([A-Z][a-z]{2}) (\d{4})$/.exec(text.trim())
  if (!m) return shortDate(text, now)
  const month = MONTHS.indexOf(m[2]) + 1
  if (month === 0) return text
  return shortDate(`${m[3]}-${String(month).padStart(2, '0')}-${m[1].padStart(2, '0')}`, now)
}

// The engine writes the dates inside its reasons day first ("New 10-Q on 30 Oct", "… 15 Feb 2025").
// The app writes them month first ("Oct 30"), with the year when it isn't this one (shortDate).
// Every other word of the text stays as it was.
export function dayFirstToMonthFirst(text: string, now: Date = new Date()): string {
  return text.replace(/\b(\d{1,2}) (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\b(?: (\d{4})\b)?/g, (all, d: string, mon: string, year?: string) => {
    const month = MONTHS.indexOf(mon) + 1
    if (!year) return `${mon} ${Number(d)}`
    return shortDate(`${year}-${String(month).padStart(2, '0')}-${d.padStart(2, '0')}`, now)
  })
}

export interface StatusInput {
  // A report being written: the company's ticker and its step states so far.
  // A report being written: its ticker, how far it has got (0–1) and "about 3 min left".
  run?: { ticker: string; progress: number; left: string } | null
  // The safety check (the lock-down check) while it runs: calls made out of the total.
  safety?: { n: number; total: number } | null
  // The AI tool's name, like "Claude Code".
  tools: string
  signedOut: boolean
  // The tool's safety check (the lock-down check) didn't pass (safetyFailed below).
  safetyFailed?: boolean
  // Past predictions being graded (grade_due), which no report may overlap.
  grading?: boolean
  // Massive refused the stored key, so new reports can't be rated.
  keyRefused?: boolean
  // The line is paused, in a few words ("Paused until 8:30 PM"); no report is being written.
  paused?: string | null
}

export interface StatusLine {
  tone: 'run' | 'hold' | 'stop'
  text: string
  // A quieter second line, like "about 3 min left".
  sub?: string
  // It is about the report line: a click goes to the New report page.
  home?: boolean
}

// The sidebar's status line, or null: with nothing going on and nothing wrong there is nothing to
// say, and the line isn't there. A sign-out comes first, then a failed safety check, then a Massive
// key that stopped working, all in red, because new reports can't be written or rated until
// they're fixed; then a run, the safety check and grading; then a paused line.
export function statusLine(input: StatusInput): StatusLine | null {
  if (input.signedOut) return { tone: 'stop', text: `${input.tools} signed out` }
  if (input.safetyFailed) return { tone: 'stop', text: 'Safety check didn’t pass' }
  if (input.keyRefused) return { tone: 'stop', text: 'Massive key not accepted' }
  if (input.run) return { tone: 'run', text: `Writing ${input.run.ticker} · ${Math.floor(input.run.progress * 100)}%`, sub: input.run.left, home: true }
  if (input.safety) {
    const { n, total: calls } = input.safety
    return { tone: 'run', text: `Safety check, ${n} of ${calls}` }
  }
  if (input.grading) return { tone: 'run', text: 'Grading past predictions' }
  if (input.paused) return { tone: 'hold', text: input.paused, home: true }
  return null
}

// Whether the tool's safety check has failed: this session's check if one ran for this tool,
// else the last stored one. Only a check that ran and failed counts: one stopped part way (an
// engine restart, a usage limit) gave no verdict, so the stored one stands. A newer version of
// the tool, or a one-off attempt to use a tool in a run, is checked again by the engine before
// the next AI call, so neither shows as failed.
export function safetyFailed(session: SafetyState | null, kind: ToolKind, stored: LockdownState | undefined): boolean {
  if (session && session.tool === kind && !session.stopped) return session.done && !session.passed
  return stored?.blocked_reason === 'lockdown_failed'
}

// Whether this session's check for the tool stopped part way, so it shows as not finished.
export function safetyUnfinished(session: SafetyState | null, kind: ToolKind): boolean {
  return Boolean(session && session.tool === kind && session.done && session.stopped)
}

// The look-up's hits, only while they answer the text in the field now: until the answer for
// newer text comes, there are none, so Return never starts a company from an older query.
export function freshHits(query: string, searched: string, hits: SearchHit[]): SearchHit[] {
  const q = query.trim()
  return q !== '' && searched === q ? hits : []
}

// The peer-group rule for the highlighted company, in the engine's own words (search_companies'
// peer_rule, from peers.yaml and the bundled list), or null.
export function peerRule(hits: SearchHit[], at: number): string | null {
  return hits[at]?.peer_rule ?? null
}
