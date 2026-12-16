// The log's moves since the report (pages/Log.tsx): how far each price has gone from the close its
// report was made at, by rating, ranked, toward the base case, and by sector. Pure. Both prices are
// in the prediction's own shares (the engine takes splits out), so one over the other is the move
// the sidebar and the Watchlist show.

import type { PredictionSummary } from '../../shared/protocol'
import type { LogRow } from './screen'

// The move as a fraction, or null without both closes.
export function sinceOf(p: PredictionSummary): number | null {
  return p.price != null && p.report_price != null && p.report_price > 0 ? p.price / p.report_price - 1 : null
}

export type Way = 'up' | 'down' | 'flat'

const size = (v: number, digits: number) => Math.abs(v * 100).toFixed(digits)

// A move that rounds to 0.0% went neither way, so it has neither colour.
export const wayOf = (v: number | null, digits = 1): Way => (v === null || Number(size(v, digits)) === 0 ? 'flat' : v > 0 ? 'up' : 'down')

// "+4.1%", "−2.7%" (a true minus), and never a signed zero: "0.0%".
export const moveText = (v: number | null, digits = 1) => (v === null ? '—' : `${{ up: '+', down: '−', flat: '' }[wayOf(v, digits)]}${size(v, digits)}%`)

type Moved = LogRow & { since: number }
export const moved = (rows: LogRow[]): Moved[] => rows.filter((r): r is Moved => r.since !== null)

export function averageMove(rows: LogRow[]): number | null {
  const xs = moved(rows)
  return xs.length ? xs.reduce((sum, r) => sum + r.since, 0) / xs.length : null
}

// Best first; the same move goes by ticker, so the order never depends on the log's.
const byMove = (a: Moved, b: Moved) => b.since - a.since || a.p.ticker.localeCompare(b.p.ticker)

export const RATINGS = ['Buy', 'Hold', 'Sell'] as const
export type RatingKey = 'All' | (typeof RATINGS)[number]

export interface ScoreLine {
  rating: RatingKey
  count: number
  average: number | null
  up: number
  down: number
  flat: number
  best: LogRow | null
  worst: LogRow | null
}

// The scoreboard: every prediction, then each rating's own.
export function scoreboard(rows: LogRow[]): ScoreLine[] {
  return (['All', ...RATINGS] as RatingKey[]).map((rating) => {
    const mine = rating === 'All' ? rows : rows.filter((r) => r.p.rating === rating)
    const xs = moved(mine).sort(byMove)
    const went = (way: Way) => xs.filter((r) => wayOf(r.since) === way).length
    return { rating, count: mine.length, average: averageMove(mine), up: went('up'), down: went('down'), flat: went('flat'), best: xs[0] ?? null, worst: xs[xs.length - 1] ?? null }
  })
}

// The best and the worst `k`, worst first in the second; no row is in both.
export function ranked(rows: LogRow[], k = 5): { best: LogRow[]; worst: LogRow[]; total: number } {
  const xs = moved(rows).sort(byMove)
  return { best: xs.slice(0, k), worst: xs.slice(Math.max(k, xs.length - k)).reverse(), total: xs.length }
}

// How far a price has gone toward its base case: the move since the report over the rise the
// report called for. 1 is there, below 0 is away from it; null when it called for no rise.
export function towardBase(r: LogRow): { called: number; part: number } | null {
  const { base, report_price: from } = r.p
  if (r.since === null || base == null || from == null || from <= 0 || base <= from) return null
  const called = base / from - 1
  return { called, part: r.since / called }
}

export function furthest(rows: LogRow[], k = 5): { row: LogRow; called: number; part: number }[] {
  return rows
    .flatMap((row) => {
      const to = towardBase(row)
      return to ? [{ row, ...to }] : []
    })
    // Past the base case is there, whatever the size of the call; the bigger move goes first.
    .sort((a, b) => Math.min(1, b.part) - Math.min(1, a.part) || (b.row.since as number) - (a.row.since as number) || a.row.p.ticker.localeCompare(b.row.p.ticker))
    .slice(0, k)
}

// The list's bars share one scale: the biggest move on show, and at least 8% either way, so a
// quiet week doesn't look like a wild one.
export const MIN_SCALE = 0.08
export const barScale = (rows: LogRow[]) => Math.max(MIN_SCALE, ...moved(rows).map((r) => Math.abs(r.since)))

// Ranked by the move, both ends matter: the first `k` and the last `k`, and how many are left out
// between them. Rows with no move yet come last (screen.ts sortRows) and show once the rest do.
export function twoEnds<T extends LogRow>(rows: T[], k: number): { top: T[]; hidden: number; bottom: T[] } {
  const withMove = rows.filter((r) => r.since !== null)
  if (withMove.length <= 2 * k) return { top: rows, hidden: 0, bottom: [] }
  return { top: withMove.slice(0, k), hidden: rows.length - 2 * k, bottom: withMove.slice(-k) }
}

export interface MatrixCell {
  count: number
  average: number | null
  // How strongly to tint it, in percent: from 10 up to 100 at an average move of 8%.
  heat: number
}

export interface MatrixLine {
  sector: string
  cells: (MatrixCell | null)[]
  average: number | null
}

// The average move by sector and rating, the sectors A to Z; a pair with no prediction is null.
export function matrix(rows: LogRow[]): MatrixLine[] {
  const bySector = new Map<string, LogRow[]>()
  for (const r of rows) {
    const sector = r.p.sector ?? 'Unknown sector'
    bySector.set(sector, [...(bySector.get(sector) ?? []), r])
  }
  return [...bySector.entries()]
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([sector, mine]) => ({
      sector,
      average: averageMove(mine),
      cells: RATINGS.map((rating) => {
        const xs = mine.filter((r) => r.p.rating === rating)
        if (!xs.length) return null
        const average = averageMove(xs)
        return { count: xs.length, average, heat: average === null || wayOf(average) === 'flat' ? 0 : Math.round(Math.min(1, Math.max(0.1, Math.abs(average) / MIN_SCALE)) * 100) }
      })
    }))
}
