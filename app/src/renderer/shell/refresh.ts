// Refresh: write a company's report again through the line (home/line.ts, the engine's
// batch.py), Liam's pick of 8 Nov 2026. The old report stays, and the report page's date menu
// switches between them. Before anything starts, a small confirm says how old the latest report
// is, what the new one costs, and whether it will be a new official prediction: the engine's
// check (plan_line) says, by the same 30-day rule as any report.
//
// A company with a finished report gets an updated version (spec 2026-11-26 section refresh, §2):
// the confirm lists its sections, each with the day it was written and why it would be rewritten,
// and ticks the out-of-date ones. Exactly the ticked ones are rewritten; none ticked updates the
// numbers only; a full report is one click away. For one company the check is asked with no
// section ticked yet (`sections: []`), so a company with nothing out of date and no official
// slot open still comes back as an update, with its sections: the confirm always offers them, the
// numbers only and a full report. Several companies selected in the sidebar go into the line
// together: updated, each rewriting whatever is out of date at its turn (a full report for one
// with none yet), or all written as full reports, those found up to date included. When none of
// them has a finished report, they are full reports, as before. A stock's right-click menu asks
// the same confirm for a company with no report yet ("Write a report…"): then there is no latest
// report.

import type { SectionName } from '../../preload/api'
import type { LineItem, LinePause, LinePlan, LineSkip } from '../../shared/protocol'
import { ALWAYS_REDONE, allUpToDate, EACH_AT_ITS_TURN } from '../../shared/wording'
import { aboutLong, callsPerReportOf, joinNames, lanes, lineTime, officialNote, perReportOf, plural, slotsOpen, updateSeconds, usualReport, waitsByItself, waitText } from '../home/line'
import { dayFirstToMonthFirst, localDate, localDay } from '../nav'

// What the confirm asks the line for (useRun.refresh, the engine's add_to_line): a full report, or
// an updated version. `sections`, for one company's update: exactly the ones to rewrite, in report
// order ([]: the numbers only); left out, each update rewrites whatever is out of date at its turn.
export interface RefreshAsk {
  tickers: string[]
  existing: 'full' | 'update'
  sections?: SectionName[]
}

// A company to refresh, with the date of its latest report (null: it has none yet).
export interface Refreshing {
  ticker: string
  created_at: string | null
}

const DAY_MS = 86_400_000

// How long ago a report was written, in days on the calendar: "today", "yesterday", "3 days ago".
export function ageText(iso: string, now: Date = new Date()): string {
  const day = localDay(iso)
  if (!day) return ''
  const then = Date.UTC(day[0], day[1] - 1, day[2])
  const today = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate())
  const days = Math.max(0, Math.round((today - then) / DAY_MS))
  if (days === 0) return 'today'
  if (days === 1) return 'yesterday'
  return `${days} days ago`
}

// "from Aug 2, 98 days ago", or "from today".
function fromText(iso: string, now: Date): string {
  if (!localDay(iso)) return `from ${iso}`
  const age = ageText(iso, now)
  if (age === 'today') return 'from today'
  return `from ${localDate(iso, now)}, ${age}`
}

// Whether the line will write an updated version of the company (it has a finished report).
const isUpdate = (item: LineItem) => item.kind === 'update' && Array.isArray(item.statuses)

// The sections an update rewrites when nothing is ticked by hand: the out-of-date ones, in report order.
const outOfDate = (item: LineItem): SectionName[] => (item.statuses ?? []).filter((s) => s.out_of_date).map((s) => s.key)

export interface SectionRow {
  key: SectionName
  title: string
  // The day its text was first written ("Nov 5"), or a dash for a section never written.
  written: string
  why: string
  // Ticked to be rewritten: the out-of-date ones, until Liam ticks them otherwise.
  ticked: boolean
}

// One row per section of an update, in report order, as the confirm lists them.
export function sectionRows(item: LineItem, now: Date = new Date()): SectionRow[] {
  return (item.statuses ?? []).map((s) => ({
    key: s.key,
    title: s.title,
    written: s.written_at ? localDate(s.written_at, now) : '—',
    why: dayFirstToMonthFirst(s.why, now),
    ticked: s.out_of_date
  }))
}

// What an update with these ticks costs, by the engine's rule (batch.update_estimate): `calls`
// adds up the ticked sections' rewrites; `max` adds, for each section left unticked that has a
// version to carry it from, one skeptic check against a changed rating and the rewrite it may
// send the section to. One with nothing to carry it from can't be checked, so it adds nothing.
export function updateCost(item: LineItem, ticked: SectionName[]): { calls: number; max: number } {
  const on = new Set(ticked)
  let calls = 0
  let carried = 0
  for (const s of item.statuses ?? []) {
    if (on.has(s.key)) calls += s.calls
    else if (s.from_report_id) carried += 1 + s.calls
  }
  return { calls, max: calls + carried }
}

// "About 14 AI calls (up to 22 if the rating changes), about a minute.", the parenthesis only
// when the most is more; "No AI calls, about a minute." for the numbers only, which still take
// their steps without AI (updateSeconds). `inAll`: several companies' total.
export function costText(cost: { calls: number; max: number; seconds: number }, inAll = false): string {
  const upTo = cost.max > cost.calls ? ` (up to ${cost.max.toLocaleString('en-US')} if the rating changes)` : ''
  const calls = cost.calls === 0 ? 'No AI calls' : `About ${cost.calls.toLocaleString('en-US')} AI ${cost.calls === 1 ? 'call' : 'calls'}`
  return `${calls}${upTo}, ${aboutLong(cost.seconds)}${inAll ? ' in all' : ''}.`
}

// What an update in a several-company refresh rewrites, in a word or two.
function whatText(item: LineItem): string {
  if (!isUpdate(item)) return 'Full report'
  const n = (item.sections ?? outOfDate(item)).length
  return n === 0 ? 'Numbers only' : plural(n, 'section', 'sections')
}

export interface RefreshText {
  title: string
  // For several companies: each one's latest report, by age, and what it rewrites.
  ages: { ticker: string; text: string }[]
  lines: string[]
  // One company's update: its sections, with their ticks, and the lines under them. `cost`, one
  // of those lines, follows the ticks, so a screen reader hears it change.
  sections: SectionRow[]
  after: string[]
  cost: string | null
  // Those the engine's check left out, and why (several companies only).
  skipped: LineSkip[]
  // The Start button's words, or null when nothing can be written.
  start: string | null
  // The second choice under it, for an update: "Write a full report instead" (several: "Write
  // full reports instead"), and what it asks the line for (`fullAsk`): the same companies as full
  // reports, with any the check found up to date (several companies only).
  full: string | null
  fullAsk: RefreshAsk | null
  // What Start asks the line for, or null when nothing can be written.
  ask: RefreshAsk | null
}

// The parts a confirm without them leaves empty.
const nothing = (): Pick<RefreshText, 'ages' | 'sections' | 'after' | 'cost' | 'skipped' | 'full' | 'fullAsk'> => ({ ages: [], sections: [], after: [], cost: null, skipped: [], full: null, fullAsk: null })

// What a plan for these companies asks the line for, in the order they were asked: one for every
// company it plans and every one its check found up to date (a full report writes those too).
function fullOf(asked: Refreshing[], plan: LinePlan): RefreshAsk {
  const tickers = [...plan.items.map((it) => it.ticker), ...plan.skipped.filter((s) => s.kind === 'up_to_date').map((s) => s.query)]
  const place = (ticker: string) => {
    const at = asked.findIndex((a) => a.ticker === ticker)
    return at < 0 ? asked.length : at
  }
  return { tickers: [...tickers].sort((a, b) => place(a) - place(b)), existing: 'full' }
}

// What the confirm says. `busy`: a report is being written, or the line has more to come, so
// these wait their turn. `ticked`: one company's update, the sections ticked so far (the
// out-of-date ones until then).
export function refreshText(asked: Refreshing[], plan: LinePlan, opts: { busy: boolean; now?: Date; perReport?: number; ticked?: SectionName[] }): RefreshText {
  const now = opts.now ?? new Date()
  const perReport = perReportOf(plan.line, opts.perReport ?? usualReport())
  const perFull = callsPerReportOf(plan.line)
  const items = plan.items
  const n = items.length
  // A line that waits and goes on by itself (a set start, a usage limit) holds these too.
  const held = plan.line.paused && waitsByItself(plan.line.paused) ? [waitText(plan.line.paused, now)] : null
  const dateOf = (ticker: string) => asked.find((a) => a.ticker === ticker)?.created_at ?? null

  if (asked.length === 1) {
    const ticker = asked[0].ticker
    const it = items[0]
    const latest = asked[0].created_at
    if (!it) return { ...nothing(), title: latest ? `${ticker} can’t be refreshed now` : `${ticker} can’t be written now`, lines: plan.skipped.map((s) => s.reason), start: null, ask: null }
    const waits = held ?? (opts.busy ? ['It starts once the reports before it are done.'] : [])
    const full: RefreshAsk = { tickers: [it.ticker], existing: 'full' }
    if (isUpdate(it)) {
      const ticked = opts.ticked ?? outOfDate(it)
      const on = new Set(ticked)
      const rows = sectionRows(it, now).map((row) => ({ ...row, ticked: on.has(row.key) }))
      const sections = rows.filter((row) => row.ticked).map((row) => row.key)
      const calls = updateCost(it, sections)
      const cost = costText({ ...calls, seconds: updateSeconds(calls.calls, plan.line.typical) })
      return {
        ...nothing(),
        title: `Refresh ${it.ticker}?`,
        lines: latest ? [`Your latest ${it.ticker} report is ${fromText(latest, now)}.`] : [],
        sections: rows,
        cost,
        after: [
          ALWAYS_REDONE,
          cost,
          it.official ? 'It will be a new official prediction in your log.' : `It won’t be an official prediction: ${it.ticker} was rated in the last 30 days.`,
          ...waits,
          'Your old report stays. Switch between them from the report’s date at the top.'
        ],
        start: sections.length === 0 ? 'Update the numbers only' : `Rewrite ${plural(sections.length, 'section', 'sections')}`,
        full: 'Write a full report instead',
        fullAsk: full,
        ask: { tickers: [it.ticker], existing: 'update', sections }
      }
    }
    if (!latest)
      return {
        ...nothing(),
        title: `Write a ${it.ticker} report?`,
        lines: [
          `There’s no ${it.ticker} report yet.`,
          `A full report takes ${lineTime(1, perReport)} and about ${perFull} AI calls.`,
          it.official ? 'It will be an official prediction in your log.' : `It won’t be an official prediction: ${it.ticker} was rated in the last 30 days.`,
          ...waits
        ],
        start: 'Write the report',
        ask: full
      }
    return {
      ...nothing(),
      title: `Refresh ${it.ticker}?`,
      lines: [
        `Your latest ${it.ticker} report is ${fromText(latest, now)}.`,
        `A new full report takes ${lineTime(1, perReport)} and about ${perFull} AI calls.`,
        it.official ? 'It will be a new official prediction in your log.' : `It won’t be an official prediction: ${it.ticker} was rated in the last 30 days.`,
        ...waits,
        'Your old report stays. Switch between them from the report’s date at the top.'
      ],
      start: 'Write a new report',
      ask: full
    }
  }

  // Those the check found up to date (nothing out of date, no official slot open) can still be
  // written as full reports, so the full choice covers them too.
  const upToDate = plan.skipped.filter((s) => s.kind === 'up_to_date')
  const fullAsk = fullOf(asked, plan)
  const fullLabel = fullAsk.tickers.length === 1 ? 'Write a full report instead' : 'Write full reports instead'
  if (n === 0 && upToDate.length === 0) return { ...nothing(), title: 'None of these can be refreshed now', lines: [], skipped: plan.skipped, start: null, ask: null }
  if (n === 0) {
    // Nothing to update: full reports are the one choice. When every one is up to date, a line
    // says so (and when official slots open again), in place of a list of the same reason.
    const all = upToDate.length === asked.length && plan.skipped.length === upToDate.length
    const next = plan.next_slots?.[0]
    return {
      ...nothing(),
      title: `Refresh ${plural(asked.length, 'report', 'reports')}?`,
      lines: all ? [allUpToDate(asked.length), ...(next ? [slotsOpen(next, now)] : [])] : [],
      skipped: all ? [] : plan.skipped,
      start: null,
      full: fullLabel,
      fullAsk,
      ask: null
    }
  }
  const tickers = items.map((it) => it.ticker)
  // None with a finished report: full reports, as Refresh wrote them before updates.
  if (!items.some(isUpdate))
    return {
      ...nothing(),
      title: `Refresh ${n} reports?`,
      ages: items.map((it) => {
        const at = dateOf(it.ticker)
        return { ticker: it.ticker, text: at ? fromText(at, now) : '' }
      }),
      lines: [
        `Written a few at a time: ${lineTime(n, perReport, plan.line.side_by_side)} in all, and about ${(n * perFull).toLocaleString('en-US')} AI calls.`,
        officialNote(items),
        ...(held ?? (opts.busy ? ['They start once the reports before them are done.'] : [])),
        'Your old reports stay.'
      ],
      skipped: plan.skipped,
      start: n === 1 ? 'Write a new report' : `Write ${n} new reports`,
      // Those found up to date aren't in Start's: the second choice writes them too.
      ...(upToDate.length > 0 ? { full: `Write full reports for all ${fullAsk.tickers.length}`, fullAsk } : {}),
      ask: { tickers, existing: 'full' }
    }
  // Each update rewrites what is out of date at its turn, timed by its steps without AI and its
  // calls (updateSeconds); a full report takes the line's usual time and calls.
  const total = { calls: 0, max: 0, seconds: 0 }
  for (const it of items) {
    if (isUpdate(it)) {
      const cost = updateCost(it, it.sections ?? outOfDate(it))
      total.calls += cost.calls
      total.max += cost.max
      total.seconds += updateSeconds(cost.calls, plan.line.typical)
    } else {
      total.calls += perFull
      total.max += perFull
      total.seconds += perReport
    }
  }
  total.seconds /= lanes(items.length, plan.line.side_by_side)
  return {
    ...nothing(),
    title: `Refresh ${n} reports?`,
    ages: items.map((it) => {
      const at = dateOf(it.ticker)
      return { ticker: it.ticker, text: [at ? fromText(at, now) : '', whatText(it)].filter(Boolean).join(' · ') }
    }),
    lines: [EACH_AT_ITS_TURN, costText(total, true), officialNote(items), ...(held ?? (opts.busy ? ['They start once the reports before them are done.'] : [])), 'Your old reports stay.'],
    skipped: plan.skipped,
    start: `Update ${plural(n, 'report', 'reports')}`,
    full: fullLabel,
    fullAsk,
    ask: { tickers, existing: 'update' }
  }
}

// The note once they are in the line. `busy`: something was being written already; `paused`:
// the line is paused, so they wait until Liam carries it on, or until it goes on by itself (a set
// start, a usage limit that resets); `fresh`: none of them had a report, so there is no old one
// to keep.
export function refreshNote(items: LineItem[], opts: { busy: boolean; paused: LinePause | null; fresh?: boolean; now?: Date }): { title: string; text: string } {
  const one = items.length === 1
  const names = joinNames(items.map((it) => it.ticker))
  const inLine = `${names} ${one ? 'is' : 'are'} in the line`
  if (opts.paused) return { title: inLine, text: waitsByItself(opts.paused) ? waitText(opts.paused, opts.now) : 'The line is paused. Carry on from the home page.' }
  if (opts.busy) return { title: inLine, text: one ? 'It starts once the reports before it are done.' : 'They start once the reports before them are done.' }
  if (one && opts.fresh) return { title: `Writing ${names}`, text: 'It’s under “writing…” in the sidebar.' }
  if (one) return { title: `Refreshing ${names}`, text: 'It’s under “writing…” in the sidebar. Your old report stays.' }
  const [first, ...rest] = items.map((it) => it.ticker)
  return { title: `Refreshing ${items.length} reports`, text: `${first} first, then ${joinNames(rest)}. They’re under “writing…” in the sidebar.` }
}
