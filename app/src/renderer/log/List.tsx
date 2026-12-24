// The prediction log's list (pages/Log.tsx), one flat line a prediction. It has two faces: Moves
// (the day made, the bar around the report price, the move, and both prices) and Checks and grades
// (the tick for the chart, the four checks, the peer score, the bear-to-bull bar, the upside and
// the next grade). The first 25 show, then 25 more a click; ranked by the move, both ends show.
//
// Every row shares its face's column template (log.css), so no row waits on the others to size
// itself, and rows out of view skip layout and paint, which keeps a long list quick.

import { useState, type MouseEvent, type ReactNode } from 'react'

import { shortDate } from '../nav'
import { at } from '../setup/parts'
import { Menu } from '../shell/Menu'
import type { StockMenu } from '../stock/StockMenu'
import { gradeCells, nextGrade } from './log'
import { Move, MoveBar, price, Rate, RangeBar, Squares, ThenNow, Ticker } from './parts'
import { BAR_TICKS, companyName, MORE_SORTS, ORDERS, riskLabel, type LogRow, type SortKey } from './screen'
import { averageMove, barScale, twoEnds } from './since'

export type Face = 'moves' | 'checks'

// Rows at first, and for each Show more; ranked by the move, how many at each end.
const STEP = 25
const ENDS = 15

export interface ListProps {
  title: string
  rows: LogRow[]
  // How many predictions are logged in all.
  total: number
  sort: SortKey
  onSort: (sort: SortKey) => void
  face: Face
  onFace: (face: Face) => void
  // Rows asked for past the first ones; back to 0 when the list changes (pages/Log.tsx).
  more: number
  onMore: (more: number) => void
  ticked: (r: LogRow) => boolean
  onTick: (cik: number) => void
  onOpen?: (reportId: string) => void
  menuOf: (r: LogRow) => ReturnType<StockMenu['bind']>
  onClear: () => void
  // Export and Grade what is due, and what they said.
  actions: ReactNode
  said: ReactNode
}

const pctOf = (v: number | null | undefined) => (v === null || v === undefined ? '—' : `${Math.round(v * 100)}%`)
const about = (r: LogRow) => `${companyName(r.p.name ?? r.p.ticker)} · ${r.p.sector ?? 'Unknown sector'} · ${riskLabel(r.p.uncertainty).toLowerCase()} risk${r.newest ? '' : ' · an older prediction'}`

function Grades({ r, now }: { r: LogRow; now: Date }) {
  return gradeCells(r.p, now).graded.map((g) => (
    <span key={g.months} className={`gr ${g.verdict}`} title={[g.label, g.detail].filter(Boolean).join(': ')}>
      {g.months} mo {g.text}
    </span>
  ))
}

function Tick({ r, on, onTick }: { r: LogRow; on: boolean; onTick: ListProps['onTick'] }) {
  return <input type="checkbox" checked={on} disabled={!r.newest} onChange={() => onTick(r.p.cik)} aria-label={`Compare ${r.p.ticker}`} title={!r.newest ? 'An older prediction for this company' : on ? `Take ${r.p.ticker} off the chart` : `Add ${r.p.ticker} to the chart`} />
}

function MoveCells({ r, on, scale, repeated, graded, now, onTick, onOpen }: { r: LogRow; on: boolean; scale: number; repeated: boolean; graded: boolean; now: Date; onTick: ListProps['onTick']; onOpen: ListProps['onOpen'] }) {
  return (
    <>
      <span role="none" className="c-co" title={about(r)}>
        <span role="cell" aria-label={r.p.ticker}>
          <Ticker p={r.p} onOpen={onOpen} />
        </span>
        <span role="cell">
          <Rate rating={r.p.rating} />
        </span>
        {/* Out of sight until the row is pointed at, focused or ticked (log.css). */}
        <span role="cell" className="c-tick">
          {r.newest && <Tick r={r} on={on} onTick={onTick} />}
        </span>
      </span>
      <span role="cell" className={repeated ? 'c-made mono rep' : 'c-made mono'}>
        {shortDate(r.p.run_at.slice(0, 10), now)}
      </span>
      {/* The prices are in a column of their own when there is room. */}
      <span role="cell" className="c-bar" title={`${price(r.p.report_price)} at the report, ${price(r.p.price)} now`}>
        <MoveBar v={r.since} scale={scale} />
      </span>
      <span role="cell" className="r">
        <Move v={r.since} />
      </span>
      {graded && (
        <span role="cell" className="c-gr">
          <Grades r={r} now={now} />
        </span>
      )}
      <span role="cell" className="r c-tn">
        <ThenNow p={r.p} />
      </span>
    </>
  )
}

function CheckCells({ r, on, now, onTick, onOpen }: { r: LogRow; on: boolean; now: Date; onTick: ListProps['onTick']; onOpen: ListProps['onOpen'] }) {
  const next = nextGrade(r.p, now)
  return (
    <>
      <span role="cell">
        <Tick r={r} on={on} onTick={onTick} />
      </span>
      <span role="cell" aria-label={r.p.ticker}>
        <Ticker p={r.p} onOpen={onOpen} />
      </span>
      <span role="cell" className="c-name" title={about(r)}>
        <span>{companyName(r.p.name ?? r.p.ticker)}</span>
        <span className="sub">
          {r.p.sector ?? 'Unknown sector'} · {riskLabel(r.p.uncertainty).toLowerCase()} risk
        </span>
      </span>
      <span role="cell">
        <Rate rating={r.p.rating} />
      </span>
      <span role="cell" className="c-checks">
        <Squares row={r} />
        {r.good && (
          <span className="star" role="img" aria-label="Good pick" title="Good pick">
            ★
          </span>
        )}
      </span>
      <span role="cell" className="r c-peer mono">
        {r.p.score == null ? '—' : Math.round(r.p.score)}
        <span className="sub">{pctOf(r.p.probability)}</span>
      </span>
      <span role="cell" className="c-range">
        <RangeBar p={r.p} />
      </span>
      <span role="cell" className="r upv">
        <Move v={r.up} digits={0} />
      </span>
      <span role="cell" className="c-next">
        <span>
          <Grades r={r} now={now} />
          {next ? <span title={`The ${next.months}-month grade`}>{next.when === 'due now' ? 'Due now' : next.when}</span> : r.p.left_out ? <span className="gone">Could not be graded</span> : !r.graded && '—'}
        </span>
        <span className="sub">
          Made {shortDate(r.p.run_at.slice(0, 10), now)}
          {!r.newest && ' · older'}
        </span>
      </span>
    </>
  )
}

function Heads({ face, scale, graded }: { face: Face; scale: number; graded: boolean }) {
  if (face === 'moves') {
    const end = (scale * 100).toFixed(0)
    return (
      <>
        <span role="none">
          <span role="columnheader">Company</span>
          <span role="columnheader" className="sr">
            Rating
          </span>
          <span role="columnheader" className="sr">
            Compare
          </span>
        </span>
        <span role="columnheader" className="c-made">
          Made
        </span>
        <span role="columnheader" className="c-bar axis">
          <span aria-hidden="true">−{end}%</span>
          <span>Report price</span>
          <span aria-hidden="true">+{end}%</span>
        </span>
        <span role="columnheader" className="r" title="The move since the report">
          Since
        </span>
        {graded && (
          <span role="columnheader" className="c-gr">
            Grades
          </span>
        )}
        <span role="columnheader" className="r c-tn">
          Report price → now
        </span>
      </>
    )
  }
  return (
    <>
      <span role="columnheader">
        <span className="sr">Compare</span>
      </span>
      <span role="columnheader">Ticker</span>
      <span role="columnheader">Company</span>
      <span role="columnheader">Rating</span>
      <span role="columnheader" className="c-checks">
        Checks
      </span>
      <span role="columnheader" className="r c-peer" title="Peer score, and the chance of beating its peers">
        Peer
      </span>
      <span role="columnheader" className="c-range">
        <span className="ticks" aria-hidden="true">
          {BAR_TICKS.map((t) => (
            <span key={t.label} style={{ left: `${t.x}%` }}>
              {t.label}
            </span>
          ))}
        </span>
        <span className="sr">Bear, base and bull against today’s price</span>
      </span>
      <span role="columnheader" className="r">
        Upside
      </span>
      <span role="columnheader">Next grade</span>
    </>
  )
}

export function List({ title, rows, total, sort, onSort, face, onFace, more, onMore, ticked, onTick, onOpen, menuOf, onClear, actions, said }: ListProps) {
  const [sortAt, setSortAt] = useState<{ left: number; top: number } | null>(null)
  const now = new Date()
  const other = MORE_SORTS.find(([key]) => key === sort)
  const byMove = sort === 'move'
  const ends = byMove ? twoEnds(rows, ENDS + more) : { top: rows.slice(0, STEP + more), hidden: 0, bottom: [] }
  const shown = ends.top.length + ends.bottom.length
  const scale = barScale(rows)
  const graded = rows.some((r) => r.graded)
  const average = averageMove(rows)

  // The whole row opens the report, apart from its own button, tick and menu.
  const open = (r: LogRow) => (e: MouseEvent) => {
    if (r.p.report_id && onOpen && !(e.target as Element).closest('button, input, a')) onOpen(r.p.report_id)
  }
  const draw = (list: LogRow[]) =>
    list.map((r, i) => {
      const made = r.p.run_at.slice(0, 10)
      return (
        <div key={r.p.prediction_id} role="row" className={`lrow pickrow${ticked(r) ? ' on' : ''}${r.p.report_id && onOpen ? ' opens' : ''}`} onClick={open(r)} {...menuOf(r)}>
          {face === 'moves' ? (
            <MoveCells r={r} on={ticked(r)} onTick={onTick} scale={scale} repeated={sort === 'made' && i > 0 && list[i - 1].p.run_at.slice(0, 10) === made} graded={graded} now={now} onOpen={onOpen} />
          ) : (
            <CheckCells r={r} on={ticked(r)} now={now} onTick={onTick} onOpen={onOpen} />
          )}
        </div>
      )
    })

  return (
    <section className="lsec mv" style={at(2)} aria-label="Predictions">
      <div className="lh">
        <div>
          <h3>{title}</h3>
          <p className="lsub mono">
            {rows.length === total ? total : `${rows.length} of ${total}`}
            {average !== null && (
              <>
                {' '}
                · average <Move v={average} /> since the report
              </>
            )}
          </p>
        </div>
        <div className="acts">{actions}</div>
        <div className="lsw">
          <div className="segc" role="group" aria-label="What each row shows">
            <button type="button" className={face === 'moves' ? 'on' : undefined} aria-pressed={face === 'moves'} onClick={() => onFace('moves')}>
              Moves
            </button>
            <button type="button" className={face === 'checks' ? 'on' : undefined} aria-pressed={face === 'checks'} onClick={() => onFace('checks')}>
              Checks and grades
            </button>
          </div>
          <div className="segc" role="group" aria-label="Order the list">
            {ORDERS.map(([key, label]) => (
              <button key={key} type="button" className={sort === key ? 'on' : undefined} aria-pressed={sort === key} onClick={() => onSort(key)}>
                {label}
              </button>
            ))}
            <button
              type="button"
              className={other ? 'on' : undefined}
              aria-haspopup="menu"
              aria-expanded={sortAt !== null}
              aria-label={other ? `Sorted by: ${other[1]}. More sorts` : 'More sorts'}
              onClick={(e) => {
                const r = e.currentTarget.getBoundingClientRect()
                setSortAt(sortAt ? null : { left: r.left, top: r.bottom + 6 })
              }}
            >
              {other ? other[1] : 'More'}
              <svg className="chev" viewBox="0 0 16 16" aria-hidden="true">
                <path d="M4.5 6.5L8 10l3.5-3.5" />
              </svg>
            </button>
          </div>
        </div>
      </div>
      {sortAt && <Menu label="Sort by" at={sortAt} onClose={() => setSortAt(null)} entries={MORE_SORTS.map(([key, label]) => ({ kind: 'check' as const, radio: true, label, checked: sort === key, onSelect: () => onSort(key) }))} />}
      {said}
      {rows.length === 0 ? (
        <div className="empty">
          <b>No predictions match</b>
          <span>
            Loosen a filter, or{' '}
            <button className="link" type="button" onClick={onClear}>
              see all {total}
            </button>
            .
          </span>
        </div>
      ) : (
        <>
          <div className={`ltable ${face}${graded ? ' withg' : ''}`} role="table" aria-label="Logged predictions" aria-rowcount={rows.length + 1}>
            <div role="rowgroup">
              <div className="lrow lhead" role="row">
                <Heads face={face} scale={scale} graded={graded} />
              </div>
            </div>
            <div role="rowgroup" className="lrows">
              {draw(ends.top)}
              {ends.hidden > 0 && (
                <div role="row" className="lgap">
                  <span role="cell">
                    <button type="button" className="link" title="Show 25 more at each end" onClick={() => onMore(more + STEP)}>
                      {ends.hidden} more in the middle
                    </button>
                  </span>
                </div>
              )}
              {draw(ends.bottom)}
            </div>
          </div>
          {!byMove && shown < rows.length && (
            <div className="lmore">
              <button type="button" className="link" onClick={() => onMore(more + STEP)}>
                Show {Math.min(STEP, rows.length - shown)} more
              </button>
              <span className="lsub mono">
                {shown} of {rows.length} shown
              </span>
              <button type="button" className="link" onClick={() => onMore(rows.length)}>
                Show all
              </button>
            </div>
          )}
        </>
      )}
    </section>
  )
}
