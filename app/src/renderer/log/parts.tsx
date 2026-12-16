// The small marks the prediction log's lists share (pages/Log.tsx): a rating as a word, a move in
// its colour, the bar around the report price, the four checks, and the bear-to-bull bar.

import type { PredictionSummary } from '../../shared/protocol'
import { money } from '../shell/Sidebar'
import { rateClass } from './log'
import { barPlace, type LogRow } from './screen'
import { moveText, wayOf } from './since'

export const price = (v: number | null | undefined) => (v === null || v === undefined ? '—' : money.format(v))

export const Rate = ({ rating }: { rating: string }) => <span className={rateClass(rating)}>{rating}</span>

export const Move = ({ v, digits = 1 }: { v: number | null; digits?: number }) => <span className={`mono move ${wayOf(v, digits)}`}>{moveText(v, digits)}</span>

// From the report price in the middle: right when the price is up since, left when it is down.
export function MoveBar({ v, scale }: { v: number | null; scale: number }) {
  const way = wayOf(v)
  const width = v === null ? 0 : Math.min(50, (Math.abs(v) / scale) * 50)
  return (
    <span className="mbar" aria-hidden="true">
      {v !== null && <i className={way} style={{ [v < 0 ? 'right' : 'left']: '50%', width: `${width.toFixed(1)}%` }} />}
    </span>
  )
}

// What the price was when the report was made, and the last close.
export function ThenNow({ p }: { p: PredictionSummary }) {
  return (
    <span className="tn mono">
      <span>{price(p.report_price)}</span>
      <i aria-hidden="true">→</i>
      <span className="now">{price(p.price)}</span>
    </span>
  )
}

export function Squares({ row }: { row: LogRow }) {
  return (
    <span className="sq" role="img" title={row.checks.map((c) => `${c.met ? '✓' : '✗'} ${c.label}`).join('\n')} aria-label={`${row.met} of 4 checks: ${row.checks.filter((c) => c.met).map((c) => c.label).join(', ') || 'none'}`}>
      {row.checks.map((c) => (
        <i key={c.key} className={c.met ? 'on' : ''} aria-hidden="true" />
      ))}
    </span>
  )
}

export function RangeBar({ p }: { p: PredictionSummary }) {
  const bar = barPlace(p)
  if (!bar) return <span className="nobar">no range</span>
  return (
    <span className="bar" title={`Bear ${price(p.bear)} · base ${price(p.base)} · bull ${price(p.bull)} · today ${price(p.price)}`}>
      <span className="track" aria-hidden="true">
        <i className="today" style={{ left: `${bar.today}%` }} />
        <i className="range" style={{ left: `${bar.left}%`, width: `${bar.width}%` }} />
        <i className="base" style={{ left: `${bar.base}%` }} />
      </span>
      {/* The base case's price sits under its own mark; bear and bull are in the tooltip. */}
      <span className="ends mono">
        <span style={{ left: `${Math.min(82, Math.max(18, bar.base))}%` }}>{price(p.base)}</span>
      </span>
    </span>
  )
}

// A ticker that opens the prediction's report, or the ticker alone when it has none.
export function Ticker({ p, onOpen }: { p: PredictionSummary; onOpen?: (reportId: string) => void }) {
  const id = p.report_id
  if (!id || !onOpen) return <b className="tk">{p.ticker}</b>
  return (
    <button type="button" className="tk" aria-label={`Open the ${p.ticker} report`} onClick={() => onOpen(id)}>
      {p.ticker}
    </button>
  )
}
