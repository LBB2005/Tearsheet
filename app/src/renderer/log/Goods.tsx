// The prediction log's good picks (pages/Log.tsx): the predictions that meet the consensus set at
// the left, the first two rows of them until Show all. A click puts one on the chart.

import { useState } from 'react'

import { at } from '../setup/parts'
import type { StockMenu } from '../stock/StockMenu'
import { Move, Rate, Squares } from './parts'
import { type LogRow } from './screen'

const SHOWN = 8

export interface GoodsProps {
  // The list's rows, the best picks first (pages/Log.tsx).
  rows: LogRow[]
  need: number
  ticked: (r: LogRow) => boolean
  onTick: (cik: number) => void
  menuOf: (r: LogRow) => ReturnType<StockMenu['bind']>
}

export function Goods({ rows, need, ticked, onTick, menuOf }: GoodsProps) {
  const [everyRow, setEveryRow] = useState(false)
  const [more, setMore] = useState(false)
  const good = rows.filter((r) => r.good)
  const cards = everyRow ? rows : good
  return (
    <section className="lsec mv" style={at(3)} aria-label="Good picks">
      <div className="lh">
        <div>
          <h3>★ {everyRow ? `All in the list · ${cards.length}` : `Good picks · ${good.length}`}</h3>
          <p className="lsub">{need} of 4 checks agree · upside from today’s price to the base case · click one to put it on the chart</p>
        </div>
        <label className="lall">
          <input type="checkbox" checked={everyRow} onChange={() => setEveryRow((v) => !v)} />
          Show all as cards
        </label>
      </div>
      {cards.length === 0 ? (
        <p className="lsub">No prediction meets {need} of the 4 checks with these filters. Lower a number in the consensus, or ask for fewer checks.</p>
      ) : (
        <div className="goods">
          {(more ? cards : cards.slice(0, SHOWN)).map((r) => {
            const on = ticked(r)
            return (
              <button
                key={r.p.prediction_id}
                type="button"
                className={on ? 'pcard pickrow on' : 'pcard pickrow'}
                aria-pressed={on}
                disabled={!r.newest}
                onClick={() => onTick(r.p.cik)}
                title={!r.newest ? 'An older prediction for this company' : on ? `Take ${r.p.ticker} off the chart` : `Add ${r.p.ticker} to the chart`}
                {...menuOf(r)}
              >
                <span className="pl">
                  <b className="tk">{r.p.ticker}</b>
                  <Rate rating={r.p.rating} />
                </span>
                <span className="big">
                  <Move v={r.up} digits={0} />
                </span>
                <span className="pl">
                  <Squares row={r} />
                  <span className="lsub mono">{r.met} of 4</span>
                </span>
              </button>
            )
          })}
        </div>
      )}
      {cards.length > SHOWN && (
        <div className="lmore">
          <button className="link" type="button" aria-expanded={more} onClick={() => setMore((v) => !v)}>
            {more ? 'Show fewer' : `Show all ${cards.length}`}
          </button>
        </div>
      )}
    </section>
  )
}
