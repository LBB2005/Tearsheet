// The log's totals, batch by batch (pages/Log.tsx), drawn from one get_log_totals answer, which also
// carries the label in the page's notice, so no figure is on screen without it. A batch is the
// predictions made under one method version in one half-year. Only its 12-month result is judged
// (docs/how-we-will-judge-it.md); the 3- and 6-month columns say they are not.

import type { ReactNode } from 'react'

import type { LogBatch, LogSpan, LogTotals, Margin } from '../../shared/protocol'
import { shortDate } from '../nav'
import { at, Spinner } from '../setup/parts'
import { pointsText } from './log'

const share = (v: number) => `${Math.round(v * 100)}%`
const withMargin = (m: Margin | null, text: (v: number) => string) => (m ? `${text(m.value)} (${text(m.low)} to ${text(m.high)})` : '—')

interface Row {
  name: string
  figure?: (s: LogSpan) => ReactNode
  // Set in, under the row above it.
  under?: boolean
}

const ROWS: Row[] = [
  { name: 'Hit rate', figure: (s) => withMargin(s.hit_rate, share) },
  { name: 'Random ratings', figure: (s) => (s.random_ratings === null ? '—' : share(s.random_ratings)), under: true },
  { name: '“Always Hold”', figure: (s) => (s.always_hold === null ? '—' : share(s.always_hold)), under: true },
  { name: 'Gap to peers' },
  { name: 'Buys', figure: (s) => withMargin(s.buys_vs_peers, pointsText), under: true },
  { name: 'Sells', figure: (s) => withMargin(s.sells_vs_peers, pointsText), under: true },
  { name: 'Buys minus Sells', figure: (s) => withMargin(s.buys_minus_sells, pointsText), under: true },
  { name: 'Gap to the fund' },
  { name: 'Buys', figure: (s) => withMargin(s.buys_vs_fund, pointsText), under: true },
  { name: 'Sells', figure: (s) => withMargin(s.sells_vs_fund, pointsText), under: true },
  {
    name: 'Price in the range',
    figure: (s) =>
      s.range_coverage ? (
        <>
          {withMargin(s.range_coverage, share)}
          <span className="sub">Aim: {share(s.range_aim)}</span>
          {s.range_in_band === false && <span className="sub">Outside the 70% to 90% band.</span>}
        </>
      ) : (
        '—'
      )
  }
]

function Batch({ b }: { b: LogBatch }) {
  // With nothing graded in any time span there are no figures to name.
  const rows = b.spans.some((s) => s.graded > 0) ? ROWS : []
  return (
    <div className="batch">
      <h3>
        Method version {b.method_code_version} · {b.half_year} · started {shortDate(b.start_date)}
      </h3>
      <p className="lsub">
        {b.predictions} {b.predictions === 1 ? 'prediction' : 'predictions'} (each company’s first prediction)
      </p>
      <p className="bline">
        <b>{b.result}.</b> {b.line}
      </p>
      {b.note && <p className="lsub">{b.note}</p>}
      <div className="bscroll">
        <table className="ftab btab">
          <thead>
            <tr>
              <th />
              {b.spans.map((s) => (
                <th key={s.months} className="r" scope="col">
                  {s.months} months
                  {s.months !== 12 && <span className="sub">not judged</span>}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            <tr>
              <th scope="row">Graded</th>
              {b.spans.map((s) => (
                <td key={s.months} className="r">
                  {s.graded > 0 ? s.graded : 'None graded yet.'}
                </td>
              ))}
            </tr>
            {rows.map((row, i) => (
              <tr key={i}>
                <th scope="row" className={row.under ? 'under' : undefined}>
                  {row.name}
                </th>
                {b.spans.map((s) => (
                  <td key={s.months} className="r">
                    {row.figure && s.graded > 0 ? row.figure(s) : null}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

export function Totals({ totals, failed, onRetry }: { totals: LogTotals | null; failed: string | null; onRetry: () => void }) {
  if (failed)
    return (
      <div className="notice error mv lfail" role="alert" style={at(1)}>
        <span>The totals didn’t load. {failed}</span>
        <button className="btn2" type="button" onClick={onRetry}>
          Try again
        </button>
      </div>
    )
  if (!totals)
    return (
      <p className="loading fine">
        <Spinner />
        Working out the totals…
      </p>
    )
  return (
    <section className="lsec totals mv" style={at(1)} aria-labelledby="log-totals">
      <p id="log-totals" className="bopen">
        Only a batch’s 12-month result is judged. The 3- and 6-month figures are shown early and are not a verdict.
      </p>
      {totals.batches.map((b) => (
        <Batch key={`${b.method_code_version} ${b.half_year}`} b={b} />
      ))}
      <p className="lsub">Gaps are in percentage points. A gap to peers is the company’s return minus its peers’ average return. The two tests are Buys minus Sells on the gap to peers, and the hit rate.</p>
    </section>
  )
}
