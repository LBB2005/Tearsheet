// The price chart beside the report (the spec's "The chart"). It is app UI, not part of the report
// frame, so it can be interactive. It draws, in SVG:
//   - the daily closes, adjusted for splits, with the volume underneath;
//   - markers for the SEC filings the report read, and the buy-trigger line;
//   - three toggles, all off at first: the 12-month range as a fan ahead of today, the peers
//     (equal-weighted) and the S&P 500. With either compare line on, every line starts from 100,
//     and the company's line is its total return, on the same basis as the peers and SPY.
// Above the chart: the company, its last close and the change over the range, then the ranges and
// the toggles, then a line that reads out the last close, the day under the pointer (its price,
// change and volume) or, dragging across, the stretch between two dates. The ranges
// are 1W to All (series.ts). 5Y and All, the first time, download the company's full price
// history (fetch_history: its bars, splits and dividends, and SPY's if they aren't stored yet),
// then read the chart again. If the history is still
// short, 5Y greys out and All shows what is there, with a note. The series comes from
// get_chart. Motion: a range or toggle change glides the lines to their new shape (glide.ts), and
// a part that comes or goes fades; opening the chart plays nothing. Nothing moves under Reduce
// motion. It is the panel's first view (panel/state.ts): while another view shows, it stays
// mounted, hidden, and the panel's switch and close button are the ones every view shares
// (panel/PanelHead.tsx). Its width is set by dragging its edge (chart/Divider.tsx). Under the
// chart, reached by scrolling the panel down, are the report's Key numbers (KeyNumbers.tsx); the
// chart keeps the panel's full height above them, as it had before.

import { useEffect, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent, type PointerEvent, type ReactElement, type ReactNode } from 'react'
import { flushSync } from 'react-dom'

import type { CallResult } from '../../preload/api'
import type { ChartSeries, KeyNumbers as KeyNumbersData } from '../../shared/protocol'
import { reduced } from '../motion'
import { PanelClose } from '../panel/PanelHead'
import { Tick } from '../panel/Tick'
import { money } from '../shell/Sidebar'
import { axisTicks, covers, measure, namedFilings, needsHistory, RANGE_ORDER, rangeLabel, rebase, slice, volumeText, yearsServed, type Range } from './series'
import { carryOn, GLIDE_MS, glideTrack, nextGlide, resample, trackXs, type GlideState, type Track } from './glide'
import { SHARE_DEFAULT, shareFor, volumeHeight } from './height'
import { KeyNumbers } from './KeyNumbers'
import { setVolumeOn, setVolumeShare, startRange, volumeOn, volumeShare } from './prefs'

import './chart.css'

export interface ChartPaneProps {
  reportId: string
  // The company: its history is downloaded once a session, whichever of its reports asks.
  cik: number | null
  ticker: string | null
  name: string | null
  // The pane's width; the content keeps it while the pane slides in or out.
  width: number
  // The chart sits beside the report, with the divider. A page with no room for both
  // (chart/split.ts) gives the chart all of it.
  split: boolean
  onClose: () => void
  // The panel's switch to the last view opened from the report (panel/PanelHead.tsx).
  switcher?: ReactNode
  // Another view shows in the panel: the chart is hidden but stays mounted, so switching back
  // keeps its range and toggles and never plays its draw-in again.
  away?: boolean
  // The panel was already open as the chart mounted (it was switched to from another view), so
  // it fades in where the panel is rather than sliding in from the edge.
  swap?: boolean
  // Counts the report's links to the price chart, each of which asks for its 12-month range.
  rangeAsk?: number
  // The company's full history has downloaded, which gives the report's numbers longer spans.
  onHistory?: () => void
  // The report's Key numbers, shown under the chart. Undefined until the report has loaded (no
  // line then); null when its numbers can't be read, which says so in one line.
  keyNumbers?: KeyNumbersData | null
}

interface Toggles {
  fan: boolean
  peers: boolean
  spy: boolean
  // The volume bars, on unless turned off; kept (prefs.ts).
  volume: boolean
}

type History = { ok: true } | { ok: false; line: string }

// Each company's full-history download, this session, shared by every pane that asks while it
// runs. A failed one is forgotten, so asking again tries again.
const histories = new Map<string, Promise<History>>()
const downloaded = new Set<string>()

const unanswered = (e: unknown): CallResult<never> => ({ ok: false, error: { message: e instanceof Error ? e.message : 'Tearsheet’s engine didn’t answer.' } })

function downloadHistory(company: string, reportId: string): Promise<History> {
  let asked = histories.get(company)
  if (!asked) {
    asked = window.tearsheet.fetchHistory(reportId).then(
      (reply): History => {
        if (reply.ok) {
          downloaded.add(company)
          return { ok: true }
        }
        const code = reply.error?.code
        const message = reply.error?.message || 'Tearsheet’s engine didn’t answer.'
        // A report running, or past predictions being graded: the engine says when to try again.
        if (code === 'RUN_IN_PROGRESS' || code === 'GRADING_IN_PROGRESS') return { ok: false, line: message }
        return { ok: false, line: `The full price history didn’t download. ${message}` }
      },
      (e: unknown): History => ({ ok: false, line: `The full price history didn’t download. ${unanswered(e).error?.message}` })
    )
    histories.set(company, asked)
    void asked.then((h) => {
      if (!h.ok) histories.delete(company)
    })
  }
  return asked
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
const RANGE_WORDS: Record<Range, string> = {
  '1W': '1 week',
  '1M': '1 month',
  '3M': '3 months',
  '6M': '6 months',
  YTD: 'the year to date',
  '1Y': '1 year',
  '5Y': '5 years',
  All: 'all the history stored'
}

const sgn = (v: number, digits = 1) => `${v >= 0 ? '+' : '−'}${Math.abs(v).toFixed(digits)}%`
const signedMoney = (v: number) => `${v >= 0 ? '+' : '−'}${money.format(Math.abs(v))}`
const day = (iso: string) => `${MONTHS[Number(iso.slice(5, 7)) - 1]} ${Number(iso.slice(8, 10))}`
const fullDay = (iso: string) => `${day(iso)}, ${iso.slice(0, 4)}`
const f1 = (v: number) => v.toFixed(1)

// ---------- geometry ----------

// The price labels stand right of the plot, in this much room.
const PAD_R = 62
// Room after the last day, so its volume bar isn't against the price labels.
const END = 6
const AXIS_H = 24
// Room above the plot for the filings' forms.
const TOP = 18
// The gap between the price chart and the volume bars, where the filings' dots and the line that
// shares the height sit.
const GAP = 12
// The 12-month range takes this much for each part the price line takes.
const FAN = 0.42
// About how wide a mono character is at the chart's 11 px.
const CH = 6.6

interface Geo {
  W: number
  H: number
  n: number
  // The days run from x0 to x1; the plot, with the 12-month range ahead of them, to xr.
  x0: number
  x1: number
  xr: number
  plotB: number
  volB: number
  // The volume bars' height: their share of the plot (height.ts), or 0 with Volume off.
  volH: number
  lo: number
  hi: number
  indexed: boolean
  fan: boolean
  // The company's line (its split-adjusted close, or with a compare line on its total return
  // from 100), the compare lines from 100, and a price in the line's units.
  main: number[]
  peers: (number | null)[] | null
  spy: (number | null)[] | null
  scale: (price: number) => number
  X: (j: number) => number
  Y: (v: number) => number
  vmax: number
  bw: number
}

// The price chart and the volume bars together, as height.ts shares them.
const plotHeight = (H: number) => H - TOP - AXIS_H - GAP

function geometry(sl: ChartSeries, t: Toggles, W: number, H: number, volH: number): Geo {
  const n = sl.dates.length
  const indexed = t.peers || t.spy
  const fan = t.fan && sl.range !== null
  const x0 = 0
  const xr = W - PAD_R
  const x1 = fan ? Math.round(xr / (1 + FAN)) : xr - END
  const plotB = H - AXIS_H - volH - GAP
  const volB = H - AXIS_H
  const total = indexed && sl.total?.length === n ? rebase(sl.total) : null
  const main =
    total && total.every((v) => v !== null)
      ? (total as number[])
      : indexed
        ? sl.close.map((p) => (p / sl.close[0]) * 100)
        : sl.close
  // A price target, as a move from the last close on the line's own basis (the fan).
  const scale = (p: number) => (indexed ? (main[n - 1] * p) / sl.close[n - 1] : p)
  const peers = t.peers ? rebase(sl.peers) : null
  const spy = t.spy ? rebase(sl.spy) : null
  const vals = [...main]
  for (const line of [peers, spy]) line?.forEach((v) => v !== null && vals.push(v))
  if (!indexed && sl.trigger !== null) vals.push(sl.trigger)
  if (fan && sl.range) vals.push(scale(sl.range.bear), scale(sl.range.bull))
  let lo = Math.min(...vals)
  let hi = Math.max(...vals)
  const pad = (hi - lo) * 0.07 || Math.abs(hi) * 0.02 || 1
  lo -= pad
  hi += pad
  // Each day has its own slot, with its point in the middle.
  const X = (j: number) => x0 + ((j + 0.5) / Math.max(1, n)) * (x1 - x0)
  const Y = (v: number) => TOP + ((hi - v) / (hi - lo)) * (plotB - TOP)
  const vmax = Math.max(0, ...sl.volume)
  const bw = Math.max(1, Math.min(((x1 - x0) / Math.max(1, n)) * 0.7, 18))
  return { W, H, n, x0, x1, xr, plotB, volB, volH, lo, hi, indexed, fan, main, peers, spy, scale, X, Y, vmax, bw }
}

// Labels under the chart: each day for a week, every fifth day for a month, month starts up to
// about a year and a half, then year starts. They thin out so they never touch.
function xTicks(dates: string[], X: (j: number) => number): { j: number; text: string }[] {
  const n = dates.length
  const found: { j: number; text: string }[] = []
  if (n <= 8) dates.forEach((d, j) => found.push({ j, text: day(d) }))
  else if (n <= 45) for (let j = n - 1; j >= 0; j -= 5) found.unshift({ j, text: day(dates[j]) })
  else
    dates.forEach((d, j) => {
      if (j === 0) return
      const long = n > 400
      if (long ? d.slice(0, 4) === dates[j - 1].slice(0, 4) : d.slice(0, 7) === dates[j - 1].slice(0, 7)) return
      const month = Number(d.slice(5, 7))
      found.push({ j, text: long ? d.slice(0, 4) : month === 1 ? `Jan ${d.slice(0, 4)}` : MONTHS[month - 1] })
    })
  const out: { j: number; text: string }[] = []
  // Where the last label kept ends. One by the left edge starts there rather than centring on it.
  let free = -Infinity
  for (const f of found) {
    const half = (f.text.length * CH) / 2
    const left = Math.max(0, X(f.j) - half)
    if (left >= free) {
      out.push(f)
      free = left + 2 * half + 14
    }
  }
  return out
}

const linePath = (values: (number | null)[], g: Geo): string => {
  let d = ''
  let pen = false
  values.forEach((v, j) => {
    if (v === null) {
      pen = false
      return
    }
    d += `${pen ? 'L' : 'M'}${f1(g.X(j))} ${f1(g.Y(v))}`
    pen = true
  })
  return d
}

// ---------- the glide ----------

interface Tracks {
  main: Track | null
  peers: Track | null
  spy: Track | null
}
// A range or toggle change on its way (glide.ts). `enter` names the parts that weren't there
// before, which fade in; `ghosts` the lines switched off, which fade out.
type Glide = GlideState<Tracks, { peers: boolean; spy: boolean; fan: boolean; price: boolean }>
// What a glide changes in the drawing.
interface Over extends Tracks {
  main: Track
  ghosts: { cls: string; track: Track }[]
  enter: Glide['enter']
}

function trackOf(values: (number | null)[] | null, g: Geo): Track | null {
  if (!values) return null
  const first = values.findIndex((v) => v !== null)
  let last = -1
  for (let j = values.length - 1; j >= 0; j--)
    if (values[j] !== null) {
      last = j
      break
    }
  if (first < 0 || last <= first) return null
  const ys = resample(
    values.map((_, j) => g.X(j)),
    values.map((v) => (v === null ? null : g.Y(v))),
    g.X(first),
    g.X(last),
    last - first + 1
  )
  return ys ? { xa: g.X(first), xb: g.X(last), ys } : null
}

const tracksOf = (g: Geo): Tracks => ({ main: trackOf(g.main, g), peers: trackOf(g.peers, g), spy: trackOf(g.spy, g) })

const glideNow = (gl: Glide): Tracks => ({
  main: gl.to.main ? glideTrack(gl.from.main, gl.to.main, gl.t) : null,
  peers: gl.to.peers ? glideTrack(gl.from.peers, gl.to.peers, gl.t) : null,
  spy: gl.to.spy ? glideTrack(gl.from.spy, gl.to.spy, gl.t) : null
})

const trackPoints = (t: Track) =>
  trackXs(t)
    .map((x, i) => `${f1(x)},${f1(t.ys[i])}`)
    .join(' ')
const trackPath = (t: Track) =>
  trackXs(t)
    .map((x, i) => `${i ? 'L' : 'M'}${f1(x)} ${f1(t.ys[i])}`)
    .join('')

// Reduce motion on the Mac, or Animations set to Off (motion.ts).
const reducedMotion = () => reduced()

// ---------- drawing ----------

// A small filled label on an axis, as a price tag: at `x` by its left edge, or centred on it.
function Tag({ x, y, text, cls, centre, W }: { x: number; y: number; text: string; cls: string; centre?: boolean; W: number }): ReactElement {
  const w = text.length * CH + 10
  const left = Math.max(0, Math.min(centre ? x - w / 2 : x, W - w))
  return (
    <g className={cls}>
      <rect className="c-tag" x={left} y={y - 9} width={w} height={18} rx={4} />
      <text className="c-tagt" x={left + 5} y={y + 4}>
        {text}
      </text>
    </g>
  )
}

const axisPrice = (v: number) => `$${v.toLocaleString('en-US', { minimumFractionDigits: v >= 1000 ? 0 : 2, maximumFractionDigits: v >= 1000 ? 0 : 2 })}`

// Everything but the hover and the measured stretch, which change as the pointer moves. During
// a glide, `over` gives the lines where they are now, and what fades in or out.
function drawChart(sl: ChartSeries, g: Geo, ticker: string, over: Over | null): ReactElement {
  const { n, X, Y, x0, xr, plotB, volB, W, H } = g
  const ticks = axisTicks(g.lo, g.hi, g.indexed)
  const step = ticks.length > 1 ? ticks[1] - ticks[0] : 1
  const digits = step >= 1 ? 0 : step >= 0.1 ? 1 : 2

  // The days that closed up and the days that closed down, each drawn as one shape.
  const bars = { up: '', dn: '' }
  if (g.vmax > 0 && g.volH > 0)
    sl.volume.forEach((v, j) => {
      const h = (v / g.vmax) * g.volH
      const bar = `M${f1(X(j) - g.bw / 2)} ${volB}v${f1(-h)}h${f1(g.bw)}v${f1(h)}z`
      if (j === 0 || sl.close[j] >= sl.close[j - 1]) bars.up += bar
      else bars.dn += bar
    })

  // Each filing's line and dot; the 10-K and 10-Q forms are named above, thinned so the names
  // never touch on the longer ranges.
  const marks = sl.filings.map((f) => {
    const j = sl.dates.findIndex((d) => d >= f.date)
    return { x: j < 0 ? null : X(j), form: f.form }
  })
  const shown = namedFilings(marks)
  const filings = marks.map(({ x, form }, k) => {
    if (x === null) return null
    return (
      <g key={`f${k}`}>
        <line className="c-mkline" x1={x} x2={x} y1={TOP} y2={plotB} />
        <circle className="c-mk" cx={x} cy={plotB} r={3.2} />
        {shown[k] && (
          <text className="c-mkl" x={Math.max(14, x)} y={TOP - 6} textAnchor="middle">
            {form}
          </text>
        )}
      </g>
    )
  })

  const points = over ? trackPoints(over.main) : g.main.map((v, j) => `${f1(X(j))},${f1(Y(v))}`).join(' ')
  const end = g.main[n - 1]
  const endX = over ? over.main.xb : X(n - 1)
  const endY = over ? over.main.ys[over.main.ys.length - 1] : Y(end)
  const enter = (cls: string, on: boolean | undefined) => (on ? `${cls} c-enter` : cls)

  // With a compare line on: each line's name and change at its end, kept apart.
  const ends: ReactElement[] = []
  if (g.indexed) {
    const named: [string, number, string][] = [[ticker, end, 'var(--c-co)']]
    const peerEnd = g.peers?.[n - 1]
    const spyEnd = g.spy?.[n - 1]
    if (peerEnd != null) named.push(['Peers', peerEnd, 'var(--c-peer)'])
    if (spyEnd != null) named.push(['S&P 500', spyEnd, 'var(--c-spy)'])
    named.sort((a, b) => b[1] - a[1])
    let lastY = -99
    for (const [label, v, colour] of named) {
      let y = Y(v) + 4
      if (y - lastY < 14) y = lastY + 14
      lastY = y
      ends.push(
        <text key={label} className="c-end" x={X(n - 1) - 4} y={y - 8} textAnchor="end" fill={colour}>
          {label} {sgn(v - 100)}
        </text>
      )
    }
  }

  // The 12-month range, ahead of today, on its own time scale: a straight line from today to each
  // target a year out (the report's chart draws it the same way), named at its end.
  let fan: ReactElement | null = null
  if (g.fan && sl.range) {
    const fx0 = X(n - 1)
    const fx1 = xr - 2
    const py = Y(end)
    const r = sl.range
    const at = (target: number) => Y(g.scale(target))
    const baseY = at(r.base) - 6
    const named: [string, number, string, number][] = [
      ['Bull', r.bull, 'c-bulln', Math.max(TOP + 8, Math.min(at(r.bull) - 6, baseY - 14))],
      ['Base', r.base, 'c-basen', baseY],
      ['Bear', r.bear, 'c-bearn', at(r.bear) + 14]
    ]
    fan = (
      <g className={over?.enter.fan ? 'c-fang c-enter' : 'c-fang'}>
        <polygon className="c-fan" points={`${f1(fx0)},${f1(py)} ${f1(fx1)},${f1(at(r.bull))} ${f1(fx1)},${f1(at(r.bear))}`} />
        <line className="c-bull" x1={fx0} y1={py} x2={fx1} y2={at(r.bull)} />
        <line className="c-base" x1={fx0} y1={py} x2={fx1} y2={at(r.base)} />
        <line className="c-bear" x1={fx0} y1={py} x2={fx1} y2={at(r.bear)} />
        {named.map(([label, v, cls, y]) => {
          const l = rangeLabel(v, sl.close[n - 1])
          return (
            <text key={label} className={`c-fanl ${cls}`} x={fx1 - 4} y={y} textAnchor="end">
              {label} {l.price} {l.move}
            </text>
          )
        })}
        <text className="c-lab" x={(fx0 + fx1) / 2} y={H - 7} textAnchor="middle">
          12 months
        </text>
      </g>
    )
  }

  return (
    <>
      {ticks.map((t) => (
        <g key={`y${t}`}>
          <line className={g.indexed && t === 100 ? 'c-grid zero' : 'c-grid'} x1={x0} x2={xr} y1={Y(t)} y2={Y(t)} />
          <text className="c-lab" x={xr + 8} y={Y(t) + 4}>
            {g.indexed ? (t === 100 ? '0%' : sgn(t - 100, digits)) : axisPrice(t)}
          </text>
        </g>
      ))}
      {xTicks(sl.dates, X).map(({ j, text }) => (
        <text key={`x${j}`} className="c-lab" x={Math.max((text.length * CH) / 2, X(j))} y={H - 7} textAnchor="middle">
          {text}
        </text>
      ))}
      <path className="c-vol up" d={bars.up} />
      <path className="c-vol dn" d={bars.dn} />
      {!g.indexed && <polygon className={enter('c-area', over?.enter.price)} points={`${f1(over ? over.main.xa : X(0))},${plotB} ${points} ${f1(endX)},${plotB}`} />}
      {over?.ghosts.map(({ cls, track }) => (
        <path key={`gone-${cls}`} className={`${cls} c-leave`} d={trackPath(track)} />
      ))}
      {g.spy && <path className={enter('ln-spy', over?.enter.spy)} d={over?.spy ? trackPath(over.spy) : linePath(g.spy, g)} />}
      {g.peers && <path className={enter('ln-peer', over?.enter.peers)} d={over?.peers ? trackPath(over.peers) : linePath(g.peers, g)} />}
      <polyline className="c-line" points={points} />
      {filings}
      {ends}
      {!g.indexed && sl.trigger !== null && (
        <g className={enter('c-buyg', over?.enter.price)}>
          <line className="c-buy" x1={x0} x2={xr} y1={Y(sl.trigger)} y2={Y(sl.trigger)} />
          <text className="c-buyl" x={x0 + 8} y={Y(sl.trigger) - 6}>
            Buy trigger {money.format(sl.trigger)}
          </text>
        </g>
      )}
      {fan}
      {!g.indexed && <Tag x={xr + 2} y={endY} text={axisPrice(sl.close[n - 1])} cls={n < 2 || sl.close[n - 1] >= sl.close[n - 2] ? 'up' : 'dn'} W={W} />}
    </>
  )
}

// The day under the pointer: a dashed cross, with the day on the time axis and the pointer's
// price on the price axis. The line above the chart reads the day out (ReadLine).
function drawHover(sl: ChartSeries, g: Geo, j: number, py: number): ReactElement {
  const x = g.X(j)
  const h = g.vmax > 0 ? (sl.volume[j] / g.vmax) * g.volH : 0
  const value = g.hi - ((py - TOP) / (g.plotB - TOP)) * (g.hi - g.lo)
  const across = py > TOP && py < g.plotB
  return (
    <g className="c-hovg" aria-hidden="true">
      {h > 0 && <rect className="c-volhi" x={x - g.bw / 2} y={g.volB - h} width={g.bw} height={h} />}
      <line className="c-hov" x1={x} x2={x} y1={TOP} y2={g.volH > 0 ? g.volB : g.plotB} />
      {across && <line className="c-hov" x1={g.x0} x2={g.xr} y1={py} y2={py} />}
      <circle className="c-hdot" cx={x} cy={g.Y(g.main[j])} r={3.5} />
      <Tag x={x} y={g.H - 11} text={fullDay(sl.dates[j])} cls="plain" centre W={g.W} />
      {across && <Tag x={g.xr + 2} y={py} text={g.indexed ? sgn(value - 100) : axisPrice(value)} cls="plain" W={g.W} />}
    </g>
  )
}

const spanOf = (span: { a: number; b: number }) => ({ a: Math.min(span.a, span.b), b: Math.max(span.a, span.b) })
// A move between two days: of the price, or with a compare line on (`total`) the total return.
const moveOf = (sl: ChartSeries, total: number[] | null, a: number, b: number) => (total ? measure(total[a], total[b]) : measure(sl.close[a], sl.close[b]))

// The measured stretch's change, on a tag over it.
function drawSpan(sl: ChartSeries, g: Geo, span: { a: number; b: number }): ReactElement {
  const { a, b } = spanOf(span)
  const days = b - a
  return (
    <g className="c-hovg" aria-hidden="true">
      <Tag x={(g.X(a) + g.X(b)) / 2} y={TOP + 12} text={`${sgn(moveOf(sl, g.indexed ? g.main : null, a, b).pct)} · ${days} ${days === 1 ? 'day' : 'days'}`} cls="sel" centre W={g.xr} />
    </g>
  )
}

// The price and change above the chart: the last close, and the change over the range. With a
// compare line on (`total`, the company's line from 100), the change is its total return, as the
// lines show it.
function headline(sl: ChartSeries, range: Range, filled: boolean, total: number[] | null) {
  const n = sl.dates.length
  const m = moveOf(sl, total, 0, n - 1)
  const over = filled && range !== 'All' ? `over ${RANGE_WORDS[range]}` : `since ${fullDay(sl.dates[0])}`
  return { price: money.format(sl.close[n - 1]), change: `${sgn(m.pct)} ${total ? 'total return ' : ''}${over}`, up: m.pct >= 0 }
}

// The line under the ranges: the last close, the day pointed at, or the stretch measured.
function ReadLine({
  sl,
  hover,
  span,
  total,
  peers,
  spy,
  ticker
}: {
  sl: ChartSeries
  hover: number | null
  span: { a: number; b: number } | null
  total: number[] | null
  peers: (number | null)[] | null
  spy: (number | null)[] | null
  ticker: string
}): ReactElement {
  if (span && span.a !== span.b) {
    const { a, b } = spanOf(span)
    const m = moveOf(sl, total, a, b)
    const days = b - a
    return (
      <>
        <b>
          {fullDay(sl.dates[a])} to {fullDay(sl.dates[b])}
        </b>{' '}
        <em className={m.change >= 0 ? 'up' : 'dn'}>{total ? `${sgn(m.pct)} total return` : `${signedMoney(m.change)}, ${sgn(m.pct)}`}</em>{' '}
        <small>
          {days} trading {days === 1 ? 'day' : 'days'}
        </small>
      </>
    )
  }
  const j = hover ?? sl.dates.length - 1
  const before = j > 0 ? measure(sl.close[j - 1], sl.close[j]).pct : null
  const since = [total ? `${ticker} ${sgn(total[j] - 100)}` : null, peers?.[j] != null ? `peers ${sgn((peers[j] as number) - 100)}` : null, spy?.[j] != null ? `S&P 500 ${sgn((spy[j] as number) - 100)}` : null]
    .filter(Boolean)
    .join(', ')
  return (
    <>
      <b>{fullDay(sl.dates[j])}</b> <span>Close</span> <b>{money.format(sl.close[j])}</b>{' '}
      {hover === null ? (
        <small className="basis">{total ? 'Total return, with dividends' : 'Adjusted for splits'}</small>
      ) : (
        <>
          {before !== null && <em className={before >= 0 ? 'up' : 'dn'}>{sgn(before, 2)}</em>} <small>Volume {volumeText(sl.volume[j])}</small>{' '}
          <small>
            {since || sgn(measure(sl.close[0], sl.close[j]).pct)} since {fullDay(sl.dates[0])}
          </small>
        </>
      )}
    </>
  )
}

// ---------- the pane ----------

export function ChartPane({ reportId, cik, ticker, name, width, split, onClose, switcher, away = false, swap = false, rangeAsk = 0, onHistory, keyNumbers }: ChartPaneProps) {
  const company = cik === null ? `report:${reportId}` : `cik:${cik}`
  // As it was when the pane mounted: a class that came or went later would start, or cut short,
  // the pane's own animation.
  const [swapped] = useState(swap)
  // The newest callback, for a download that lands after the props have changed.
  const historyDone = useRef(onHistory)
  historyDone.current = onHistory
  const [series, setSeries] = useState<ChartSeries | null>(null)
  // The series on show was read after the company's history download, so a history still
  // short is what the plan serves.
  const [readAfter, setReadAfter] = useState(false)
  const [problem, setProblem] = useState<string | null>(null)
  const [attempt, setAttempt] = useState(0)
  // Settings' "The chart opens on" (prefs.ts).
  const [range, setRange] = useState<Range>(startRange)
  const [toggles, setToggles] = useState<Toggles>(() => ({ fan: false, peers: false, spy: false, volume: volumeOn() }))
  // The volume bars' share of the height, live while the line above them is dragged.
  const [share, setShare] = useState(volumeShare)
  const [sizing, setSizing] = useState(false)
  const [downloading, setDownloading] = useState(false)
  const [historyLine, setHistoryLine] = useState<string | null>(null)
  // A range or toggle change on its way (glide.ts).
  const [glide, setGlide] = useState<Glide | null>(null)
  const glideRef = useRef<Glide | null>(null)
  glideRef.current = glide
  // A range or toggle change is on its way: the next drawing glides to it.
  const pending = useRef(false)
  const lastG = useRef<Geo | null>(null)
  // The day pointed at, and how far down the pointer is.
  const [hover, setHover] = useState<{ j: number; y: number } | null>(null)
  const [span, setSpan] = useState<{ a: number; b: number } | null>(null)
  const [box, setBox] = useState({ W: 0, H: 0 })
  const measuring = useRef(false)
  const wrap = useRef<HTMLDivElement>(null)
  const live = useRef(true)
  const rangeNow = useRef(range)
  rangeNow.current = range
  // 5Y or All picked before the stored series arrived: the download starts once it has.
  const waiting = useRef(range === '5Y' || range === 'All')
  // The company's download this pane is waiting on, so it reads the series once when it lands.
  const following = useRef<Promise<History> | null>(null)
  const label = ticker ?? 'This company'

  useEffect(() => {
    live.current = true
    return () => {
      live.current = false
    }
  }, [])

  // A link to the price chart wants its 12-month range on. The range can only show once the
  // series is in, so the wish is kept until then, and it is spent when it is met, so a reader who
  // turns the range off is not put back.
  const wantsFan = useRef(rangeAsk > 0)
  const lastAsk = useRef(rangeAsk)

  // The stored series.
  useEffect(() => {
    let on = true
    setProblem(null)
    const after = downloaded.has(company)
    window.tearsheet.getChart(reportId).then(
      (r) => {
        if (!on) return
        if (r.ok && r.result) {
          setSeries(r.result)
          setReadAfter(after)
          // As the chart opens from the link, so it opens with the range already on.
          if (wantsFan.current && r.result.range) {
            wantsFan.current = false
            setToggles((t) => ({ ...t, fan: true }))
          }
        } else setProblem(r.error?.message || 'Tearsheet’s engine didn’t answer.')
      },
      (e: unknown) => {
        if (on) setProblem(unanswered(e).error?.message ?? null)
      }
    )
    return () => {
      on = false
    }
  }, [reportId, attempt])

  // The chart's box, which follows the pane as it is resized. A new size is drawn in the frame
  // whose layout made it (flushSync), so the lines never lag the pane by a frame.
  useLayoutEffect(() => {
    const el = wrap.current
    if (!el) return
    const size = () => setBox({ W: Math.floor(el.clientWidth), H: Math.floor(el.clientHeight) })
    size()
    const watch = new ResizeObserver(() => flushSync(size))
    watch.observe(el)
    return () => watch.disconnect()
  }, [])

  // Downloaded, read again and still short: 5Y greys out, and All shows what there is.
  const short = series !== null && readAfter && needsHistory(series, '5Y')
  const shown: Range = range === '5Y' && short ? 'All' : range
  const sl = useMemo(() => (series ? slice(series, shown) : null), [series, shown])
  const volH = volumeHeight(share, plotHeight(box.H), toggles.volume)
  const g = useMemo(() => (sl && sl.dates.length > 0 && box.W > 120 && box.H > 140 ? geometry(sl, toggles, box.W, box.H, volH) : null), [sl, toggles, box, volH])
  // A change glides from the lines as they were (or as they are now, mid-glide) to the new ones;
  // a resize, the first drawing, or Reduce motion just draws.
  useLayoutEffect(() => {
    const prev = lastG.current
    lastG.current = g
    if (!g) return
    const changed = pending.current
    pending.current = false
    const to = tracksOf(g)
    const step = nextGlide({ changed, running: glideRef.current !== null, drawn: prev !== null && to.main !== null, reduced: reducedMotion() })
    if (step === 'drop' && glideRef.current) setGlide(null)
    const running = glideRef.current
    if (step === 'retarget' && running && to.main) {
      setGlide(carryOn(running, glideNow(running), to))
      return
    }
    if (step !== 'start' || !prev) return
    const from = running ? glideNow(running) : tracksOf(prev)
    const ghosts: Glide['ghosts'] = []
    if (from.peers && !to.peers) ghosts.push({ cls: 'ln-peer', track: from.peers })
    if (from.spy && !to.spy) ghosts.push({ cls: 'ln-spy', track: from.spy })
    setGlide({
      from,
      to,
      t: 0,
      enter: { peers: !prev.peers && !!g.peers, spy: !prev.spy && !!g.spy, fan: !prev.fan && g.fan, price: prev.indexed && !g.indexed },
      ghosts
    })
  }, [g])
  useEffect(() => {
    if (!glide) return
    const start = performance.now() - glide.t * GLIDE_MS
    let raf = requestAnimationFrame(function step(at: number) {
      const t = Math.min(1, (at - start) / GLIDE_MS)
      setGlide((gl) => (gl && t >= 1 ? null : gl ? { ...gl, t } : gl))
      if (t < 1) raf = requestAnimationFrame(step)
    })
    return () => cancelAnimationFrame(raf)
    // One loop per glide: a new one starts it again, and its own steps don't.
  }, [glide?.from, glide?.to])
  const over = useMemo((): Over | null => {
    if (!glide) return null
    const now = glideNow(glide)
    if (!now.main) return null
    return { main: now.main, peers: now.peers, spy: now.spy, ghosts: glide.ghosts, enter: glide.enter }
  }, [glide])
  const body = useMemo(() => (sl && g ? drawChart(sl, g, label, over) : null), [sl, g, label, over])

  const restart = () => {
    setHover(null)
    setSpan(null)
    pending.current = true
  }

  // Picking the range already on only retries its history download; it doesn't glide.
  const pick = (next: Range) => {
    if (next !== range) {
      setRange(next)
      restart()
    }
    setHistoryLine(null)
    getHistory(next)
  }

  // The series again, after the company's history download.
  const reread = async () => {
    const again = await window.tearsheet.getChart(reportId).catch(unanswered)
    if (!live.current) return
    if (again.ok && again.result) {
      setSeries(again.result)
      setReadAfter(true)
      if (rangeNow.current === '5Y' && needsHistory(again.result, '5Y')) setRange('All')
      restart()
    } else setHistoryLine(`The history downloaded, but the chart didn’t read it again. ${again.error?.message ?? ''}`.trim())
  }

  // 5Y and All, the first time: download the full history, then read the chart again.
  const getHistory = (next: Range) => {
    const long = next === '5Y' || next === 'All'
    waiting.current = !series && long
    if (!series || downloading || !long) return
    // Downloaded already, but not read since (the reading failed): read it now.
    if (downloaded.has(company)) {
      if (!readAfter) {
        setDownloading(true)
        void reread().finally(() => live.current && setDownloading(false))
      }
      return
    }
    if (!needsHistory(series, next)) return
    setDownloading(true)
    follow(downloadHistory(company, reportId))
  }

  // Waits on the company's download (one this pane started, or one already running when it
  // opened), once, then reads the series again.
  const follow = (download: Promise<History>) => {
    if (following.current === download) return
    following.current = download
    void download.then(async (h) => {
      if (following.current === download) following.current = null
      // Told even when the pane has closed meanwhile, so the report's numbers still catch up.
      if (h.ok) historyDone.current?.()
      if (!live.current) return
      if (h.ok) await reread()
      else setHistoryLine(h.line)
      if (live.current) setDownloading(false)
    })
  }

  useEffect(() => {
    if (series && waiting.current) getHistory(rangeNow.current)
    // Only as the series arrives; getHistory reads the rest as it is now.
  }, [series])

  // A download that another pane of this company started (the chart closed and opened again
  // while it ran): read the series again once it lands.
  useEffect(() => {
    const pending = histories.get(company)
    if (pending && !downloaded.has(company)) follow(pending)
    // Once, as the pane opens.
  }, [company])

  // A later link to the chart, while it is already open, turns the range on the way a click does.
  useEffect(() => {
    if (rangeAsk <= lastAsk.current) return
    lastAsk.current = rangeAsk
    if (!series) wantsFan.current = true
    else if (series.range && !toggles.fan) flip('fan')
  }, [rangeAsk])

  const flip = (k: keyof Toggles) => {
    setToggles((t) => {
      if (k === 'volume') setVolumeOn(!t.volume)
      return { ...t, [k]: !t[k] }
    })
    restart()
  }

  // The line between the price chart and the volume bars: dragged, or moved with the arrow keys,
  // it shares the height between them; a double-click puts the share back.
  const shareAt = (clientY: number): number => {
    const el = wrap.current
    if (!el) return share
    const top = clientY - el.getBoundingClientRect().top
    const plotH = plotHeight(box.H)
    return shareFor(volumeHeight(shareFor(box.H - AXIS_H - (top + GAP / 2), plotH), plotH, true), plotH)
  }
  const keepShare = (next: number) => {
    const plotH = plotHeight(box.H)
    const fitted = shareFor(volumeHeight(next, plotH, true), plotH)
    setShare(fitted)
    setVolumeShare(fitted)
  }
  const onSizeDown = (e: PointerEvent<HTMLDivElement>) => {
    if (e.button !== 0) return
    e.preventDefault()
    e.stopPropagation()
    e.currentTarget.setPointerCapture(e.pointerId)
    setSizing(true)
    setHover(null)
  }
  const onSizeMove = (e: PointerEvent<HTMLDivElement>) => {
    e.stopPropagation()
    if (sizing) setShare(shareAt(e.clientY))
  }
  const onSizeUp = (e: PointerEvent<HTMLDivElement>) => {
    e.stopPropagation()
    if (!sizing) return
    setSizing(false)
    keepShare(shareAt(e.clientY))
  }
  const onSizeKey = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key !== 'ArrowUp' && e.key !== 'ArrowDown') return
    e.preventDefault()
    keepShare(share + (e.key === 'ArrowUp' ? 0.02 : -0.02))
  }

  // The day under the pointer; while measuring, the nearest day inside the chart.
  const at = (clientX: number, clamp: boolean): number | null => {
    const el = wrap.current
    if (!g || !el) return null
    const x = clientX - el.getBoundingClientRect().left
    if (!clamp && (x < g.x0 - 12 || x > g.x1 + 12)) return null
    return Math.max(0, Math.min(g.n - 1, Math.round(((x - g.x0) / (g.x1 - g.x0)) * g.n - 0.5)))
  }
  const onMove = (e: PointerEvent<HTMLDivElement>) => {
    const j = at(e.clientX, measuring.current)
    if (measuring.current && j !== null) setSpan((s) => (s ? { ...s, b: j } : s))
    const top = wrap.current?.getBoundingClientRect().top ?? 0
    setHover(j === null ? null : { j, y: e.clientY - top })
  }
  const onDown = (e: PointerEvent<HTMLDivElement>) => {
    if (e.button !== 0) return
    const j = at(e.clientX, false)
    if (j === null) return
    e.preventDefault()
    e.currentTarget.setPointerCapture(e.pointerId)
    measuring.current = true
    setSpan({ a: j, b: j })
  }
  const onUp = () => {
    if (!measuring.current) return
    measuring.current = false
    // A click without a drag clears the measure.
    setSpan((s) => (s && s.a === s.b ? null : s))
  }
  const onLeave = () => {
    if (!measuring.current) setHover(null)
  }

  const long = shown === '5Y' || shown === 'All'
  // A download covers the chart only while 5Y or All is shown; the shorter ranges stay usable.
  const loading = downloading && long
  const noPeers = !series || series.peers.every((v) => v === null)
  const noSpy = !series || series.spy.every((v) => v === null)
  const served = series ? `Massive’s free plan serves ${yearsServed(series)} for this company.` : ''
  const total = g?.indexed ? g.main : null
  const head = sl && sl.dates.length > 0 && series ? headline(sl, shown, covers(series, shown), total) : null

  const howTo = split ? 'Hover for a day; drag across to measure; drag the chart’s edge to resize.' : 'Hover for a day; drag across to measure.'

  const toggle = (k: keyof Toggles, text: string, off = false, why = '') => (
    <Tick on={toggles[k]} off={off} why={why} onFlip={() => flip(k)}>
      {text}
    </Tick>
  )

  let inside: ReactElement | null = null
  if (problem)
    inside = (
      <div className="cmsg" role="alert">
        <p>The price chart didn’t load. {problem}</p>
        <button className="plain" onClick={() => setAttempt((n) => n + 1)}>
          Try again
        </button>
      </div>
    )
  else if (!series) inside = <div className="skel" aria-label="Loading the price chart" />
  else if (loading)
    inside = (
      <>
        <div className="skel" />
        <div className="loadbox" role="status">
          <b>Downloading the full price history…</b>
          <span>A few calls to Massive, the first time only. It can take about a minute.</span>
          <div className="bar5" />
        </div>
      </>
    )
  else if (series.dates.length === 0) inside = <div className="cmsg"><p>No daily prices are stored for this company yet.</p></div>
  else if (g && sl)
    inside = (
      <svg width={g.W} height={g.H} viewBox={`0 0 ${g.W} ${g.H}`} role="img" aria-label={`${label} daily price, ${shown}`}>
        <defs>
          <linearGradient id="area-g" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" style={{ stopColor: 'var(--c-co)' }} stopOpacity=".16" />
            <stop offset="1" style={{ stopColor: 'var(--c-co)' }} stopOpacity="0" />
          </linearGradient>
        </defs>
        {span && span.a !== span.b && (
          <rect aria-hidden="true" className="c-meas" x={Math.min(g.X(span.a), g.X(span.b))} y={TOP} width={Math.abs(g.X(span.b) - g.X(span.a))} height={g.volB - TOP} />
        )}
        {body}
        {span && span.a !== span.b && drawSpan(sl, g, span)}
        {hover !== null && hover.j < g.n && drawHover(sl, g, hover.j, hover.y)}
      </svg>
    )

  return (
    <section className={['cpane', width < 760 && 'narrowp', away && 'away', swapped && 'swap'].filter(Boolean).join(' ')} style={{ width }} aria-label="Price chart">
      <div className="cpin" style={{ width }}>
        <div className="cview">
          {switcher}
          <div className="cph">
            <div className="cpbig">
              <b className="cpt">{ticker ?? 'Price'}</b>
              {loading ? (
                <small>getting the full history…</small>
              ) : head ? (
                <>
                  <span className="num">{head.price}</span>
                  <em className={head.up ? 'num up' : 'num dn'}>{head.change}</em>
                </>
              ) : null}
            </div>
            <PanelClose onClose={onClose} />
          </div>
          <div className="cpctl">
            <div className="segc" role="group" aria-label="Range">
              {RANGE_ORDER.map((r) => {
                const off = r === '5Y' && short
                return (
                  <button key={r} className={shown === r ? 'on' : ''} aria-pressed={shown === r} disabled={off} title={off ? served : undefined} onClick={() => pick(r)}>
                    {r}
                  </button>
                )
              })}
            </div>
            <div className="cptg" role="group" aria-label="On the chart">
              {toggle('fan', '12-month range', !series?.range, 'This report has no 12-month range.')}
              {toggle('peers', 'Peers', noPeers, 'No peer prices are stored for this report.')}
              {toggle('spy', 'S&P 500', noSpy, 'No S&P 500 prices are stored.')}
              {toggle('volume', 'Volume')}
            </div>
          </div>
          <p className="cpread">{sl && sl.dates.length > 0 && !loading && <ReadLine sl={sl} hover={hover?.j ?? null} span={span} total={total} peers={g?.peers ?? null} spy={g?.spy ?? null} ticker={label} />}</p>
          {long && !loading && historyLine && <p className="cline">{historyLine}</p>}
          {shown === 'All' && short && <p className="cnote5">{served}</p>}
          <div ref={wrap} className="chartwrap" aria-description={howTo} onPointerMove={onMove} onPointerDown={onDown} onPointerUp={onUp} onPointerCancel={onUp} onLostPointerCapture={onUp} onPointerLeave={onLeave}>
            {inside}
            {g && sl && !loading && g.volH > 0 && (
              <div
                className={sizing ? 'hsplit hot' : 'hsplit'}
                style={{ left: g.x0, width: g.xr - g.x0, top: g.plotB }}
                role="separator"
                aria-orientation="horizontal"
                aria-label="Price and volume heights"
                aria-valuenow={Math.round(share * 100)}
                tabIndex={0}
                title="Drag to give the price or the volume more room. Double-click to reset."
                onPointerDown={onSizeDown}
                onPointerMove={onSizeMove}
                onPointerUp={onSizeUp}
                onPointerCancel={onSizeUp}
                onDoubleClick={() => keepShare(SHARE_DEFAULT)}
                onKeyDown={onSizeKey}
              >
                <i />
              </div>
            )}
          </div>
          <div className="cfoot">
            <span>
              <i style={{ background: 'var(--c-co)' }} />
              {name ?? label}
            </span>
            {toggles.peers && (
              <span>
                <i style={{ background: 'var(--c-peer)' }} />
                Peers, equal-weighted
              </span>
            )}
            {toggles.spy && (
              <span>
                <i style={{ background: 'var(--c-spy)' }} />
                S&amp;P 500
              </span>
            )}
            <span>
              <i className="dot" />
              SEC filings the report read
            </span>
          </div>
        </div>
        {keyNumbers ? (
          <KeyNumbers numbers={keyNumbers} />
        ) : keyNumbers === null ? (
          <section className="kn" aria-label="Key numbers">
            <p className="knsrc">Key numbers aren’t available for this report.</p>
          </section>
        ) : null}
      </div>
    </section>
  )
}
