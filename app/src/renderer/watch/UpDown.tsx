// "Up and down", right under the Watchlist's list: how many of the companies on show are up and
// down since their report, the average and the biggest move each way, then both sides company by
// company, the biggest move first. A row picks its company, as in the list. Companies with no
// report have no move, and one that shows as 0.0% is counted as flat, on neither side.

import type { KeyboardEvent, ReactNode } from 'react'

import type { WatchRow } from '../../shared/protocol'
import { shortDate } from '../nav'
import { money } from '../shell/Sidebar'
import type { StockMenu } from '../stock/StockMenu'
import { averageSince, movePct, upAndDown } from './watch'

export interface UpDownProps {
  // The list's name, its rows, and the day its prices are from.
  name: string
  rows: WatchRow[]
  asOf: string | null
  picked: number | null
  onPick: (cik: number) => void
  onKeyDown: (e: KeyboardEvent<HTMLElement>) => void
  menuOf: (r: WatchRow) => ReturnType<StockMenu['bind']>
}

const companies = (n: number) => `${n} ${n === 1 ? 'company' : 'companies'}`

// The report's price, then the price now.
export function ThenNow({ row }: { row: WatchRow }) {
  if (row.price === null) return <small className="wtn mono">—</small>
  const then = row.levels?.report_price ?? null
  return (
    <small className="wtn mono">
      {then !== null && <>{money.format(then)} → </>}
      <b>{money.format(row.price)}</b>
    </small>
  )
}

export function UpDown({ name, rows, asOf, picked, onPick, onKeyDown, menuOf }: UpDownProps) {
  const { up, down, flat } = upAndDown(rows)
  const n = up.length + down.length + flat.length
  // One company's move is already its row's.
  if (n < 2) return null
  const share = (k: number) => Math.round((k / n) * 100)
  const stat = (tone: 'up' | 'down', label: string, value: string, under: ReactNode, part?: number) => (
    <div className={`wstat ${value === '—' ? 'flat' : tone}`}>
      <span>{label}</span>
      <b className="mono">{value}</b>
      {under}
      {part !== undefined && (
        <i aria-hidden="true">
          <s style={{ width: `${share(part)}%` }} />
        </i>
      )}
    </div>
  )
  const side = (tone: 'up' | 'down', label: string, all: WatchRow[]) => {
    const most = Math.max(...all.map((r) => Math.abs(r.since_report!)))
    return (
      <div className={`wside ${tone}`}>
        <h5>
          {label} <span className="mono">{all.length}</span>
        </h5>
        {all.length === 0 ? (
          <p className="fine">None</p>
        ) : (
          <div className="hair">
            {all.map((r) => (
              <button key={r.cik} data-cik={r.cik} className={`wudr pickrow${picked === r.cik ? ' on' : ''}`} onClick={() => onPick(r.cik)} {...menuOf(r)}>
                <b>{r.ticker}</b>
                <i aria-hidden="true">
                  <s style={{ width: `${((Math.abs(r.since_report!) / most) * 100).toFixed(1)}%` }} />
                </i>
                <b className="mono">{movePct(r.since_report)}</b>
                <ThenNow row={r} />
                <small className="mono">{r.levels ? shortDate(r.levels.report_date) : ''}</small>
              </button>
            ))}
          </div>
        )}
      </div>
    )
  }
  const best = up[0]
  const worst = down[0]
  return (
    <section className="wud" aria-label="Up and down since the report" onKeyDown={onKeyDown}>
      <div className="wudh">
        <div>
          <h4>Up and down since the report</h4>
          <p className="fine">
            {name} · each report’s price to the {asOf ? `${shortDate(asOf)} close` : 'last close'}
          </p>
        </div>
        <div className="wbal">
          <span className="wbalb" aria-hidden="true">
            {up.length > 0 && <i className="up" style={{ flex: up.length }} />}
            {flat.length > 0 && <i className="flat" style={{ flex: flat.length }} />}
            {down.length > 0 && <i className="down" style={{ flex: down.length }} />}
          </span>
          <span className="mono">
            <b className={up.length ? 'up' : 'flat'}>
              {up.length} up · {share(up.length)}%
            </b>
            {flat.length > 0 && <b className="flat">{flat.length} flat</b>}
            <b className={down.length ? 'down' : 'flat'}>
              {down.length} down · {share(down.length)}%
            </b>
          </span>
        </div>
      </div>
      <div className="wstats">
        {stat('up', 'Average up', movePct(averageSince(up)), <span>{companies(up.length)}</span>, up.length)}
        {stat('down', 'Average down', movePct(averageSince(down)), <span>{companies(down.length)}</span>, down.length)}
        {stat('up', 'Biggest gain', best ? `${best.ticker} ${movePct(best.since_report)}` : '—', best ? <ThenNow row={best} /> : <span>None up</span>)}
        {stat('down', 'Biggest drop', worst ? `${worst.ticker} ${movePct(worst.since_report)}` : '—', worst ? <ThenNow row={worst} /> : <span>None down</span>)}
      </div>
      <div className="wsides">
        {side('up', 'Up since the report', up)}
        {side('down', 'Down since the report', down)}
      </div>
    </section>
  )
}
