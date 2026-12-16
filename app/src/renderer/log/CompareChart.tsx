// The prediction log's compare chart: the ticked companies against the S&P 500 (log/compare.ts
// works the lines out). Colours are the app's names, so every look and light mode work.

import { COMPARE_RANGES, plot, type CompareRange, type CompareSeries } from './compare'
import { shortDate } from '../nav'
import { at, Spinner } from '../setup/parts'
import { useStockMenu } from '../stock/StockMenu'
import { Move } from './parts'

const W = 730
const H = 200

export interface CompareChartProps {
  series: CompareSeries
  range: CompareRange
  loading: boolean
  // The lines shown are the last chart's, kept up while the new prices load.
  stale?: boolean
  picked: number
  onRange: (range: CompareRange) => void
  onRemove: (key: string) => void
}

export function CompareChart({ series, range, loading, stale = false, picked, onRange, onRemove }: CompareChartProps) {
  // A company's line in the legend has the stock menu too; its Stop comparing takes the line off.
  const stockMenu = useStockMenu()
  const drawn = plot(series, W, H, (x) => (x.startsWith('day ') ? x : shortDate(x)))
  return (
    <section className={stale ? 'lsec mv compare stale' : 'lsec mv compare'} style={at(4)} aria-label="Compare" aria-busy={loading}>
      <div className="lh">
        <div>
          <h3>
            Compared with the S&P 500
            {loading && <Spinner />}
          </h3>
          <p className="lsub">
            {range === 'since' ? 'Lead over the S&P 500 since each prediction' : '% return'} · {picked} of 6 ticked
          </p>
        </div>
        <div className="segc" role="group" aria-label="Range">
          {COMPARE_RANGES.map(([key, label]) => (
            <button key={key} type="button" className={range === key ? 'on' : undefined} aria-pressed={range === key} onClick={() => onRange(key)}>
              {label}
            </button>
          ))}
        </div>
      </div>
      {series.empty || drawn.paths.length === 0 ? (
        <p className={loading ? 'cempty loading' : 'cempty'}>{loading ? 'Loading prices…' : series.empty}</p>
      ) : (
        <svg viewBox={`0 0 ${W + 56} ${H + 34}`} className="cplot" role="img" aria-label={`${series.lines.map((l) => l.label).join(', ')}: ${range === 'since' ? 'lead over the S&P 500' : 'percent return'}`}>
          <g transform="translate(46 8)">
            {drawn.yTicks.map((t) => (
              <g key={t.label}>
                <line className={t.zero ? 'gz' : 'gy'} x1={0} x2={W} y1={t.y} y2={t.y} />
                <text className="gl" x={-8} y={t.y} dy={4} textAnchor="end">
                  {t.label}
                </text>
              </g>
            ))}
            {drawn.paths.map((p) => (
              <path key={p.key} d={p.d} className={p.spy ? 'spy' : 'line'} style={{ stroke: p.colour }} />
            ))}
            {drawn.xTicks.map((t, i) => (
              <text key={i} className="gl" x={t.x} y={H + 20} textAnchor={t.anchor}>
                {t.label}
              </text>
            ))}
          </g>
        </svg>
      )}
      {series.lines.length > 0 && (
        <ul className="legend">
          {series.lines.map((l) => (
            <li key={l.key} {...(l.spy ? {} : stockMenu.bind({ ticker: l.label, cik: Number(l.key) }, { compare: { on: true, toggle: () => onRemove(l.key) } }))}>
              <i className={l.spy ? 'spy' : undefined} style={{ color: l.colour }} aria-hidden="true" />
              <b>{l.label}</b>
              <Move v={l.last} />
              {!l.spy && (
                <button type="button" className="x" aria-label={`Remove ${l.label} from the chart`} onClick={() => onRemove(l.key)}>
                  ×
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
