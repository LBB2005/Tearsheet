// How an answer reads and draws, as pure logic: its lines gathered into paragraphs, lists and
// blocks; the names of its sources; a company's colour; and the sums behind its charts.

import type { AskBlock, AskLine, AskSource } from '../../shared/protocol'
import { dayFirstToMonthFirst, shortDate } from '../nav'

// ---------- words ----------

// The other pages leave this year out of a date (shortDate). An answer can be about any year, so
// its dates always say which: no date in it falls in this one.
const NO_YEAR = new Date(1901, 0)
export const dateText = (iso: string) => shortDate(iso, NO_YEAR)

// The engine's text as the app writes it: a true minus sign, and dates month first.
export const say = (text: string) => dayFirstToMonthFirst(text.replace(/(^|[\s(])-(?=[$\d])/g, '$1−'), NO_YEAR)

// **Two stars** make bold; everything else is plain text, never markup.
export function richParts(text: string): { text: string; bold: boolean }[] {
  return say(text)
    .split(/(\*\*.+?\*\*)/)
    .filter(Boolean)
    .map((p) => (p.length > 4 && p.startsWith('**') && p.endsWith('**') ? { text: p.slice(2, -2), bold: true } : { text: p, bold: false }))
}

// A label before a line, ended as a sentence.
export const labelText = (label: string) => (/[.!?]$/.test(label) ? label : `${label}.`)

export const sourceDate = (date: string | null) => (date && /^\d{4}-\d\d-\d\d/.test(date) ? dateText(date) : say(date ?? ''))

// "10-K, Oct 31, 2025", "Report, Nov 5, 2026", "Saved figures".
export function sourceName(s: AskSource): string {
  const form = /: (10-K|10-Q|8-K|20-F|6-K|DEF 14A)\b/.exec(s.title)?.[1]
  const kind = s.kind === 'report' ? 'Report' : s.kind === 'passage' ? (form ?? 'Filing') : 'Saved figures'
  const date = sourceDate(s.date)
  return date ? `${kind}, ${date}` : kind
}

// ---------- the lines, gathered ----------

export type Part =
  | { kind: 'head'; line: AskLine }
  | { kind: 'block'; line: AskLine; block: AskBlock }
  | { kind: 'para'; line: AskLine }
  | { kind: 'gap'; line: AskLine }
  // Points one after another are one list; a point still to come keeps its place in it.
  | { kind: 'list'; lines: AskLine[] }
  // Explanations that don't come from the person's data, under one heading.
  | { kind: 'general'; lines: AskLine[] }

export function partsOf(lines: (AskLine | undefined)[], blocks: Record<string, AskBlock>): Part[] {
  const parts: Part[] = []
  const join = (kind: 'list' | 'general', line: AskLine) => {
    const last = parts.at(-1)
    if (last?.kind === kind) last.lines.push(line)
    else parts.push({ kind, lines: [line] })
  }
  for (const line of lines) {
    if (!line) continue
    if (line.kind === 'show') {
      const block = line.block ? blocks[line.block] : undefined
      if (block) parts.push({ kind: 'block', line, block })
    } else if (line.kind === 'head') parts.push({ kind: 'head', line })
    else if (line.style === 'point') join('list', line)
    else if (line.kind === 'gap') parts.push({ kind: 'gap', line })
    else if (line.kind === 'general') join('general', line)
    else parts.push({ kind: 'para', line })
  }
  return parts
}

// ---------- colours ----------

export const COLOURS = 6

// A company keeps one colour through the whole answer: the order its charts first name them in.
// Past the sixth there is none left, and a hue is never used twice.
export function colourOf(blocks: AskBlock[]): (who: string) => string | null {
  const seen: string[] = []
  for (const b of blocks) for (const who of [...b.series.map((s) => s.ticker || s.name), ...b.ranges.map((r) => r.ticker)]) if (!seen.includes(who)) seen.push(who)
  return (who) => {
    const i = seen.indexOf(who)
    return i >= 0 && i < COLOURS ? `var(--c${i + 1})` : null
  }
}

// ---------- figures ----------

const two = { minimumFractionDigits: 2, maximumFractionDigits: 2 }
export const usd = (v: number) => `$${v.toLocaleString('en-US', two)}`
const big = new Intl.NumberFormat('en-US', { notation: 'compact', maximumFractionDigits: 1 })

// A value as its chart's unit reads; `sign` puts a + before a rise.
export function figure(unit: string | null, v: number, sign = false): string {
  const minus = v < 0 ? '−' : ''
  if (unit === 'price') return minus + usd(Math.abs(v))
  if (unit === 'percent') return Math.abs(v) < 5e-4 ? '0%' : `${minus || (sign ? '+' : '')}${(Math.abs(v) * 100).toFixed(1)}%`
  if (unit === 'amount') return `${minus}$${big.format(Math.abs(v))}`
  return `${minus}${Number(Math.abs(v).toFixed(2))}`
}

export type CellTone = 'none' | 'fell' | 'rose' | 'rating' | null
export function cellTone(v: string): CellTone {
  if (/^(Buy|Hold|Sell)$/.test(v)) return 'rating'
  if (/^(not available|left out|no rating|no report|withheld|made a loss|not meaningful|n\/a|—|-|–)$/i.test(v)) return 'none'
  if (/^[−-]\d/.test(v)) return 'fell'
  return /^\+\d/.test(v) ? 'rose' : null
}

// ---------- the line chart ----------

// A series' points, as the engine's protocol means them: (date, value), oldest first.
export const pointsOf = (s: AskBlock['series'][number]) => s.points as [string, number][]

const at = (day: string) => new Date(`${day}T12:00`).getTime()

export interface Drawn {
  name: string
  who: string
  path: string
  last: number
  // Where its name sits at the right end, moved clear of the others'.
  y: number
}

export interface LineChart {
  width: number
  height: number
  left: number
  right: number
  top: number
  bottom: number
  lines: Drawn[]
  ticks: { y: number; text: string; zero: boolean }[]
  marks: { x: number; label: string; date: string }[]
  first: string
  last: string
  days: string[]
  x: (day: string) => number
  // The day nearest to a point across the drawing.
  dayAt: (x: number) => string
}

const NAME_GAP = 17

export function lineChart(b: AskBlock, width: number): LineChart | null {
  const series = b.series.filter((s) => s.points.length > 0)
  if (series.length === 0) return null
  const slim = width < 560
  const many = series.length > 1
  const height = slim ? 260 : 290
  const [left, top, bottom] = [56, 12, height - 28]
  const right = width - (many ? (slim ? 58 : 150) : 12)
  const move = b.unit === 'percent'
  const points = series.flatMap(pointsOf)
  const days = [...new Set(points.map((p) => p[0]))].sort()
  const [x0, x1] = [at(days[0]), at(days[days.length - 1])]
  const values = points.map((p) => p[1])
  let lo = Math.min(...values)
  let hi = Math.max(...values)
  if (move) [lo, hi] = [Math.min(lo, 0), Math.max(hi, 0)]
  if (hi === lo) [lo, hi] = [lo - (Math.abs(lo) * 0.05 || 1), hi + (Math.abs(hi) * 0.05 || 1)]
  // Round steps, at most five of them.
  const ten = 10 ** Math.floor(Math.log10((hi - lo) / 5))
  const step = [1, 2, 2.5, 5, 10, 20].map((n) => n * ten).find((n) => (hi - lo) / n <= 5) ?? 20 * ten
  const y0 = Math.floor(lo / step + 1e-9) * step
  const y1 = Math.ceil(hi / step - 1e-9) * step
  const x = (day: string) => left + ((at(day) - x0) / (x1 - x0 || 1)) * (right - left)
  const y = (v: number) => top + ((y1 - v) / (y1 - y0)) * (bottom - top)
  const isZero = (v: number) => Math.abs(v) < step / 1e3
  const tick = (v: number) =>
    isZero(v) ? (move ? '0%' : b.unit === 'price' || b.unit === 'amount' ? '$0' : '0') : move ? `${v < 0 ? '−' : '+'}${Number((Math.abs(v) * 100).toFixed(1))}%` : b.unit === 'price' ? `$${Number(v.toFixed(2)).toLocaleString('en-US')}` : figure(b.unit, v)

  const lines = series.map((s): Drawn => {
    const own = pointsOf(s)
    const last = own[own.length - 1][1]
    return { name: s.name, who: s.ticker || s.name, path: own.map((p, i) => `${i ? 'L' : 'M'}${x(p[0]).toFixed(1)} ${y(p[1]).toFixed(1)}`).join(''), last, y: y(last) }
  })
  // Names down the right side, each clear of the one above and none below the drawing.
  const ends = [...lines].sort((a, z) => a.y - z.y)
  for (let i = 1; i < ends.length; i++) ends[i].y = Math.max(ends[i].y, ends[i - 1].y + NAME_GAP)
  const over = ends[ends.length - 1].y - bottom
  if (over > 0) {
    ends[ends.length - 1].y -= over
    for (let i = ends.length - 2; i >= 0; i--) ends[i].y = Math.min(ends[i].y, ends[i + 1].y - NAME_GAP)
  }
  return {
    width,
    height,
    left,
    right,
    top,
    bottom,
    lines,
    ticks: Array.from({ length: Math.round((y1 - y0) / step) + 1 }, (_, k) => y0 + k * step).map((v) => ({ y: y(v), text: tick(v), zero: move && isZero(v) })),
    marks: b.marks.filter((m) => at(m.date) >= x0 && at(m.date) <= x1).map((m) => ({ x: x(m.date), label: m.label, date: m.date })),
    first: days[0],
    last: days[days.length - 1],
    days,
    x,
    dayAt: (px) => {
      const t = x0 + ((px - left) / (right - left)) * (x1 - x0)
      return days.reduce((best, d) => (Math.abs(at(d) - t) < Math.abs(at(best) - t) ? d : best), days[0])
    }
  }
}

// ---------- the ranges ----------

export interface RangeScale {
  now: number
  rows: { low: number; middle: number; high: number }[]
}

// Each company's range as a move from its own price, all on one scale, in percent of its width.
export function rangeScale(b: AskBlock): RangeScale {
  const moves = b.ranges.map((r) => ({ low: r.low / r.price - 1, middle: r.middle / r.price - 1, high: r.high / r.price - 1 }))
  const lo = Math.min(0, ...moves.map((m) => m.low))
  const hi = Math.max(0, ...moves.map((m) => m.high))
  const pct = (v: number) => ((v - lo) / (hi - lo || 1)) * 100
  return { now: pct(0), rows: moves.map((m) => ({ low: pct(m.low), middle: pct(m.middle), high: pct(m.high) })) }
}

// Where three prices go under a range so they neither touch nor leave it: the left edge of each,
// from their widths and the points they name, in a space `width` wide.
export function spread(points: [number, number, number], widths: [number, number, number], width: number, gap = 8): [number, number, number] {
  const [a, m, z] = widths
  const middle = Math.max(a + gap, Math.min(width - z - gap - m, points[1] - m / 2))
  return [Math.max(0, Math.min(points[0], middle - gap - a)), middle, Math.min(width - z, Math.max(points[2] - z, middle + m + gap))]
}
