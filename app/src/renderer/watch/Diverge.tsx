// The Watchlist's diverging bar: the centre line is the report's price, and the bar grows right in
// green when the stock is up since the report, left in red when it is down, to a dot at the price
// now. Both ends stand for the same move, `end` (watch.ts barEnd), which the axis over the list
// names. The row says the same in numbers beside it, so the bar is only drawn.

import { movePct, moveTone } from './watch'

export function Diverge({ move, end }: { move: number | null; end: number }) {
  const tone = moveTone(move)
  const width = tone === 'flat' || move === null ? 0 : Math.min(50, (Math.abs(move) / end) * 50)
  return (
    <span className="wdv" aria-hidden="true">
      {tone && <i className={tone} style={{ [tone === 'down' ? 'right' : 'left']: '50%', width: `${width.toFixed(1)}%` }} />}
    </span>
  )
}

// The names over the list's columns, and what the bars' two ends and centre line stand for.
export function Axis({ end }: { end: number }) {
  return (
    <div className="waxis mono" aria-hidden="true">
      <span>Company</span>
      <span className="wwhen">Report</span>
      <span className="wends">
        <span>{movePct(-end, 0)}</span>
        <span>Report price</span>
        <span>{movePct(end, 0)}</span>
      </span>
      <span>Since</span>
    </div>
  )
}
