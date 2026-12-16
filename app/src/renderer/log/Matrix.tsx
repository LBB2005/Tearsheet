// The foot of the prediction log (pages/Log.tsx): the average move since the report, by sector and
// rating. A cell picks both for the list above; picked again, it lets them go.

import { at } from '../setup/parts'
import { Move, Rate } from './parts'
import type { LogRow } from './screen'
import { matrix, RATINGS, wayOf } from './since'

export interface MatrixProps {
  // What the filters leave, whatever the rating and the sector.
  rows: LogRow[]
  ratings: string[]
  sectors: string[]
  onPick: (sector: string, rating: string) => void
  // How many rows the list has now, and the way back up to it.
  listed: number
  onShowList: () => void
  onClear: () => void
}

export function Matrix({ rows, ratings, sectors, onPick, listed, onShowList, onClear }: MatrixProps) {
  const lines = matrix(rows)
  const one = ratings.length === 1 && sectors.length === 1
  return (
    <section className="lsec mv" style={at(5)} aria-label="Average move since the report">
      <div className="lh">
        <h3>Average move since the report</h3>
        {one ? (
          <span className="lsub">
            {sectors[0]}, {ratings[0]} ·{' '}
            {listed > 0 && (
              <>
                <button type="button" className="link" onClick={onShowList}>
                  See the {listed} in the list
                </button>{' '}
                ·{' '}
              </>
            )}
            <button type="button" className="link" onClick={onClear}>
              Show every sector
            </button>
          </span>
        ) : (
          <span className="lsub">by sector and rating · click a cell to filter</span>
        )}
      </div>
      {lines.length === 0 ? (
        <p className="lsub">No predictions match these filters.</p>
      ) : (
        <table className="ftab mx">
          <thead>
            <tr>
              <th>Sector</th>
              {RATINGS.map((r) => (
                <th key={r} className="c">
                  <Rate rating={r} />
                </th>
              ))}
              <th className="r">All</th>
            </tr>
          </thead>
          <tbody>
            {lines.map((l) => (
              <tr key={l.sector}>
                <td>{l.sector}</td>
                {l.cells.map((c, i) => {
                  const rating = RATINGS[i]
                  if (!c) {
                    return (
                      <td key={rating} className="cell none">
                        —
                      </td>
                    )
                  }
                  const on = one && sectors[0] === l.sector && ratings[0] === rating
                  return (
                    <td key={rating} className={`cell ${wayOf(c.average)}`} style={{ ['--k' as string]: `${c.heat}%` }}>
                      <button type="button" className={on ? 'on' : undefined} aria-pressed={on} aria-label={`${l.sector}, ${rating}: ${c.count} ${c.count === 1 ? 'prediction' : 'predictions'}`} title={`Only ${l.sector}, ${rating}`} onClick={() => onPick(l.sector, rating)}>
                        <Move v={c.average} />
                        <span className="mono">{c.count}</span>
                      </button>
                    </td>
                  )
                })}
                <td className="r">
                  <Move v={l.average} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  )
}
