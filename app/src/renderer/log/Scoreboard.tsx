// The top of the prediction log (pages/Log.tsx): how the prices have moved since the reports, for
// every prediction and by rating. Picking a rating filters the list under it. At the foot, how
// many grades are in. It is not judged: the totals above it are (log/Totals.tsx).

import type { PredictionSummary } from '../../shared/protocol'
import { shortDate } from '../nav'
import { at } from '../setup/parts'
import { gradesLine } from './log'
import { Move, Rate, Ticker } from './parts'
import type { LogRow } from './screen'
import { scoreboard } from './since'

export interface ScoreboardProps {
  // What the filters leave, whatever the rating.
  rows: LogRow[]
  all: PredictionSummary[]
  ratings: string[]
  onRating: (rating: string | null) => void
  onOpen?: (reportId: string) => void
}

export function Scoreboard({ rows, all, ratings, onRating, onOpen }: ScoreboardProps) {
  const lines = scoreboard(rows)
  const close = all.reduce((day, p) => (p.price_date && p.price_date > day ? p.price_date : day), '')
  const grades = gradesLine(all)
  const end = (r: LogRow | null) =>
    r ? (
      <>
        <Ticker p={r.p} onOpen={onOpen} /> <Move v={r.since} />
      </>
    ) : (
      '—'
    )
  return (
    <section className="lsec mv" style={at(1)} aria-label="Price moves since each report">
      <div className="lh">
        <h3>Price moves since each report</h3>
        <span className="lsub">{close && `report day close to the ${shortDate(close)} close · `}pick a row to filter the list below</span>
      </div>
      <p className="lsub plain">Every prediction together, not compared with peers. This table is not judged. The pass marks apply to the batches above.</p>
      <table className="ftab score">
        <thead>
          <tr>
            <th>Rating</th>
            <th className="r">Predictions</th>
            <th className="r">Average since</th>
            <th>Up · down</th>
            <th>Best</th>
            <th>Worst</th>
          </tr>
        </thead>
        <tbody>
          {lines.map((l) => {
            const on = l.rating === 'All' ? ratings.length === 0 : ratings.includes(l.rating)
            const pick = () => onRating(l.rating === 'All' ? null : l.rating)
            return (
              <tr
                key={l.rating}
                className={`${l.rating === 'All' ? 'tot ' : ''}${on ? 'on' : ''}`}
                onClick={(e) => {
                  // The row picks too, apart from its own buttons.
                  if (!(e.target as Element).closest('button')) pick()
                }}
              >
                <td>
                  <button type="button" className="pickr" aria-pressed={on} onClick={pick}>
                    {l.rating === 'All' ? <b>All</b> : <Rate rating={l.rating} />}
                  </button>
                </td>
                <td className="r mono">{l.count}</td>
                <td className="r">
                  <Move v={l.average} />
                </td>
                <td>
                  <span className="updn" title={l.flat ? `${l.flat} at 0.0%` : undefined}>
                    <span className={l.up + l.down ? 'share' : 'share none'} aria-hidden="true">
                      <i style={{ width: `${l.up + l.down ? (l.up / (l.up + l.down)) * 100 : 0}%` }} />
                    </span>
                    <span className="mono">
                      {l.up} · {l.down}
                    </span>
                  </span>
                </td>
                <td className="end">{end(l.best)}</td>
                <td className="end">{end(l.worst)}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
      <p className="lsub foot">
        <b>{grades.bold}</b> · {grades.rest}
      </p>
    </section>
  )
}
