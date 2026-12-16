// The Watchlist's price chart for one company: its closes over the chosen span, then, to the
// right, the report's 12-month range fanned out from the report's close to the low, base and high,
// with the price where the rating would change as a dashed line. It lies flat on the page. Every
// price label sits in a gutter at the right, so none covers a line: the high, base and low at the
// ends of their lines, the last close on a tag, and the scale's own prices where there is room.
// Every price is in the last close's shares (the engine divides by any split since the report).

import { useId, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { flushSync } from 'react-dom'

import type { WatchLevels, WatchRow } from '../../shared/protocol'
import { niceTicks } from '../chart/series'
import { shortDate } from '../nav'
import { money } from '../shell/Sidebar'
import { flipOf, movePct } from './watch'

// Drawn at the width it is given, so its words stay one size; this wide until it is measured.
const FIRST_W = 760
const H = 240
const R = 86
// The plot starts under a strip for the report's day, which no line reaches.
const T = 24
const B = 26
// The least room between two labels in the gutter.
const APART = 16

export interface PriceChartProps {
  row: WatchRow
  dates: string[]
  close: number[]
  // How many closes to show, from the newest back.
  span: number
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
const short = (v: number) => (v >= 1000 ? `$${Math.round(v).toLocaleString('en-US')}` : `$${v.toFixed(v >= 100 ? 0 : 2)}`)

// The fan's three paths from the report's close: the base straight (on a log scale), the low and
// the high opening out like the square root of time, as a range of outcomes does.
function fan(start: number, lv: WatchLevels): { bear: number[]; base: number[]; bull: number[] } | null {
  if (lv.bear === null || lv.base === null || lv.bull === null || !(start > 0)) return null
  const steps = Array.from({ length: 25 }, (_, k) => k / 24)
  const path = (to: number, sqrt: boolean) => steps.map((f) => start * Math.pow(to / start, sqrt ? Math.sqrt(f) : f))
  return { bear: path(lv.bear, true), base: path(lv.base, false), bull: path(lv.bull, true) }
}

export interface GutterLabel {
  kind: 'hi' | 'mid' | 'lo' | 'last'
  text: string
  // Where it points, and where it is written once the labels are kept apart.
  y: number
  at: number
}

// The gutter's labels from the top down, each at its price, moved only as far as it takes to keep
// `gap` between them and to stay inside the plot.
export function apart(labels: Omit<GutterLabel, 'at'>[], gap: number, top: number, bottom: number): GutterLabel[] {
  const out = [...labels].sort((a, b) => a.y - b.y).map((l) => ({ ...l, at: l.y }))
  out.forEach((l, i) => (l.at = Math.max(l.at, i ? out[i - 1].at + gap : top)))
  for (let i = out.length - 1; i >= 0; i--) out[i].at = Math.min(out[i].at, i === out.length - 1 ? bottom : out[i + 1].at - gap)
  return out
}

export function PriceChart({ row, dates, close, span }: PriceChartProps) {
  const [hover, setHover] = useState<number | null>(null)
  const box = useRef<HTMLDivElement>(null)
  const [W, setW] = useState(FIRST_W)
  const fill = useId()
  useLayoutEffect(() => {
    const el = box.current
    if (!el) return
    const size = () => el.clientWidth > 0 && setW(el.clientWidth)
    size()
    const watch = new ResizeObserver(() => flushSync(size))
    watch.observe(el)
    return () => watch.disconnect()
  }, [])
  const lv = row.levels
  const drawn = useMemo(() => {
    const from = Math.max(0, close.length - span)
    const ds = dates.slice(from)
    const cs = close.slice(from)
    const n = cs.length
    if (n < 2) return null
    const future = lv && lv.bear !== null ? Math.round(n * 0.55) : 0
    const slots = Math.max(2, n + future)
    // The close the report was priced at: its date, else the newest close before it.
    let ri = -1
    if (lv) for (let i = 0; i < ds.length; i++) if (ds[i] <= lv.price_date) ri = i
    const start = lv?.report_price ?? (ri >= 0 ? cs[ri] : null)
    const f = lv && start ? fan(start, lv) : null
    const flip = flipOf(row)
    const values = [...cs, ...(f ? [...f.bear, ...f.bull] : []), ...(flip ? [flip.price] : [])].filter((v) => Number.isFinite(v) && v > 0)
    let lo = Math.min(...values)
    let hi = Math.max(...values)
    const pad = (hi - lo) * 0.06 || 1
    lo -= pad
    hi += pad
    const x = (i: number) => 1 + (i / (slots - 1)) * (W - R - 1)
    const y = (v: number) => T + (1 - (v - lo) / (hi - lo)) * (H - T - B)
    const line = cs.map((v, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)} ${y(v).toFixed(1)}`).join('')
    const area = `${line}L${x(n - 1).toFixed(1)} ${H - B}L${x(0).toFixed(1)} ${H - B}Z`
    const fanStart = ri >= 0 ? ri : n - 1
    const fanX = (k: number) => x(fanStart + ((slots - 1 - fanStart) * k) / 24)
    const fanPath = (vals: number[]) => vals.map((v, k) => `${k ? 'L' : 'M'}${fanX(k).toFixed(1)} ${y(v).toFixed(1)}`).join('')
    // The shaded range: along the high, then back along the low, each point at its own x.
    const bandPath = (hi: number[], lo: number[]) =>
      [...hi.map((v, k) => [fanX(k), y(v)]), ...lo.map((v, k) => [fanX(k), y(v)]).reverse()].map(([px, py], k) => `${k ? 'L' : 'M'}${px.toFixed(1)} ${py.toFixed(1)}`).join('') + 'Z'
    const months: { i: number; label: string }[] = []
    let last = ''
    ds.forEach((d, i) => {
      const m = d.slice(0, 7)
      if (m !== last && i > 2) months.push({ i, label: MONTHS[Number(m.slice(5, 7)) - 1] + (m.endsWith('-01') ? ` ${m.slice(0, 4)}` : '') })
      last = m
    })
    const every = Math.ceil(months.length / Math.max(3, Math.floor(x(n - 1) / 62)))
    const labels = apart(
      [
        ...(f && lv
          ? [
              { kind: 'hi' as const, text: `High ${short(lv.bull!)}`, y: y(lv.bull!) },
              { kind: 'mid' as const, text: `Base ${short(lv.base!)}`, y: y(lv.base!) },
              { kind: 'lo' as const, text: `Low ${short(lv.bear!)}`, y: y(lv.bear!) }
            ]
          : []),
        { kind: 'last', text: money.format(cs[n - 1]), y: y(cs[n - 1]) }
      ],
      APART,
      T,
      H - B
    )
    const ticks = niceTicks(lo, hi, 4).map((v) => ({ v, y: y(v), named: labels.every((l) => Math.abs(l.at - y(v)) >= APART + 6) }))
    return { ds, cs, n, slots, ri, f, flip, x, y, line, area, fanPath, bandPath, months: months.filter((m, k) => k % every === 0 && x(m.i) > 28), ticks, labels }
  }, [dates, close, span, lv, row, W])

  const onMove = (e: React.MouseEvent<SVGSVGElement>) => {
    if (!drawn) return
    const at = e.currentTarget.getBoundingClientRect()
    const px = ((e.clientX - at.left) / at.width) * W
    const i = Math.round(((px - 1) / (W - R - 1)) * (drawn.slots - 1))
    setHover(i >= 0 && i < drawn.n ? i : null)
  }

  const chart = () => {
    if (!drawn) return <p className="wempty">Not enough closes stored to draw a chart yet.</p>
    const { ds, cs, n, ri, f, flip, x, y, line, area, fanPath, bandPath, months, ticks, labels } = drawn
    const end = W - R
    const now = x(n - 1)
    const reportX = ri >= 0 ? x(ri) : 0
    const at = hover !== null && hover < n ? hover : null
    return (
      <>
        <svg viewBox={`0 0 ${W} ${H}`} height={H} role="img" aria-label={`${row.ticker} closes${f ? ' and the report’s 12-month range' : ''}`} onMouseMove={onMove} onMouseLeave={() => setHover(null)}>
          <defs>
            <linearGradient id={fill} x1="0" y1="0" x2="0" y2="1">
              <stop className="from" offset="0" />
              <stop className="to" offset="1" />
            </linearGradient>
          </defs>
          {ticks.map((t) => (
            <g key={t.v}>
              <line className="gy" x1={0} x2={end} y1={t.y} y2={t.y} />
              {t.named && (
                <text className="gl" x={end + 8} y={t.y + 4}>
                  {short(t.v)}
                </text>
              )}
            </g>
          ))}
          {months.map((m) => (
            <text key={m.i} className="gl" x={x(m.i)} y={H - 7} textAnchor="middle">
              {m.label}
            </text>
          ))}
          <path className="area" d={area} fill={`url(#${fill})`} />
          {f && lv && (
            <g>
              <path className="band" d={bandPath(f.bull, f.bear)} />
              <path className="hi" d={fanPath(f.bull)} />
              <path className="lo" d={fanPath(f.bear)} />
              <path className="mid" d={fanPath(f.base)} />
              <text className="gl" x={(now + end) / 2} y={H - 7} textAnchor="middle">
                Next 12 months
              </text>
              {ri >= 0 && (
                <>
                  <line className="when" x1={reportX} x2={reportX} y1={4} y2={H - B} />
                  <text className="gl" x={reportX + (reportX > 110 ? -7 : 7)} y={12} textAnchor={reportX > 110 ? 'end' : 'start'}>
                    Report {shortDate(lv.report_date)}
                  </text>
                </>
              )}
            </g>
          )}
          {flip && (
            <g>
              <line className="flip" x1={0} x2={end} y1={y(flip.price)} y2={y(flip.price)} />
              <text className={`gl ${flip.to.toLowerCase()}`} x={4} y={y(flip.price) - 6}>
                {flip.to} {flip.above ? 'above' : 'below'} {short(flip.price)}
              </text>
            </g>
          )}
          <path className="price" d={line} />
          <circle className="dot" cx={now} cy={y(cs[n - 1])} r={3} />
          {labels.map((l) =>
            l.kind === 'last' ? (
              <g key={l.kind} className="last">
                <rect x={end + 3} y={l.at - 9} width={l.text.length * 6.6 + 10} height={18} />
                <text className="gl" x={end + 8} y={l.at + 4}>
                  {l.text}
                </text>
              </g>
            ) : (
              <text key={l.kind} className={`gl ${l.kind}`} x={end + 8} y={l.at + 4}>
                {l.text}
              </text>
            )
          )}
          {at !== null && (
            <g>
              <line className="guide" x1={x(at)} x2={x(at)} y1={T} y2={H - B} />
              <circle className="dot" cx={x(at)} cy={y(cs[at])} r={4} />
            </g>
          )}
        </svg>
        <p className="wread" aria-live="polite">
          {at !== null ? (
            <>
              {shortDate(ds[at])}: <b className="mono">{money.format(cs[at])}</b>
              {lv?.base != null && <> · to base {movePct(lv.base / cs[at] - 1)}</>}
            </>
          ) : (
            <>Point at the chart to read a close.</>
          )}
        </p>
      </>
    )
  }

  return (
    <div className="wchart" ref={box}>
      {chart()}
    </div>
  )
}
