// Dig deeper: the research step for one stock, after its report and before buying anywhere. Today's
// picture beside the report: the sector, the market, the peers, the analysts, insiders and news,
// all worked out by the engine (engine dig/) and saved as a dated snapshot. It opens from the stock
// menu, a Watchlist company's panel and the report's toolbar, whose place it takes: the way back to
// the report, the page's name, and Write a take (dig/DigBar.tsx). The parts lie flat on the main
// sheet, as the report, the Watchlist and the prediction log do: today's numbers, the range and the
// year, peers and news, the AI take, then the sector's line, the analysts, insiders, the market and
// the sources, with hairlines between them and no boxes (dig/dig.css).

import { useCallback, useEffect, useState, type HTMLAttributes, type ReactNode } from 'react'

import type { DigPage, DigSnapshot, WatchLevels } from '../../shared/protocol'
import { ADVICE_SHORT } from '../../shared/wording'
import { closeNote, compact, dayOf, FIRST_ROWS, gatheredLine, metricText, needsRefresh, partNote, plainPct, rangeSpots, toneLine, tradeLine, YEAR_PEERS, yearBars, type PartState, type YearBar } from '../dig/dig'
import '../dig/dig.css'
import type { DigTop, TakeTool } from '../dig/DigBar'
import { RangeBar, type Mark } from '../dig/RangeBar'
import { SectorChart } from '../dig/SectorChart'
import { Take } from '../dig/Take'
import { riskLabel, signedPct } from '../log/screen'
import { shortDate } from '../nav'
import { ordinal } from '../report/bar'
import { Spinner } from '../setup/parts'
import { money } from '../shell/Sidebar'
import { useStockMenu, type StockMenu } from '../stock/StockMenu'
import { flipOf } from '../watch/watch'

export interface DigProps {
  cik: number
  // The ticker the surface knew, until the engine's answer names the company.
  ticker: string
  // For the toolbar: the company and its report, and what Write a take can do now.
  onTop: (top: DigTop) => void
  onTake: (take: TakeTool | null) => void
}

const why = (r: { error?: { message?: string } }) => r.error?.message ?? 'Tearsheet’s engine didn’t answer.'
const usd = (v: number | null | undefined) => (v === null || v === undefined ? '—' : money.format(v))
const tone = (v: number | null | undefined) => (v == null ? '' : v >= 0 ? 'up' : 'down')

export function Dig({ cik, ticker, onTop, onTake }: DigProps) {
  const [page, setPage] = useState<DigPage | null>(null)
  const [failed, setFailed] = useState<string | null>(null)
  const [tries, setTries] = useState(0)
  const [refreshing, setRefreshing] = useState(false)
  const [refreshFailed, setRefreshFailed] = useState<string | null>(null)
  const menu = useStockMenu()
  // A finished take may have fetched today's numbers first: read the page again.
  const reread = useCallback(() => setTries((n) => n + 1), [])

  const refresh = useCallback(() => {
    setRefreshing(true)
    setRefreshFailed(null)
    window.tearsheet.refreshDigDeeper(cik).then(
      (r) => {
        setRefreshing(false)
        if (r.ok && r.result) setPage(r.result)
        else setRefreshFailed(why(r))
      },
      (e) => {
        setRefreshing(false)
        setRefreshFailed(e instanceof Error ? e.message : 'Tearsheet’s engine didn’t answer.')
      }
    )
  }, [cik])

  useEffect(() => {
    let live = true
    setFailed(null)
    window.tearsheet.getDigDeeper(cik).then(
      (r) => {
        if (!live) return
        if (!r.ok || !r.result) return setFailed(why(r))
        setPage(r.result)
        if (needsRefresh(r.result)) refresh()
      },
      (e) => live && setFailed(e instanceof Error ? e.message : 'Tearsheet’s engine didn’t answer.')
    )
    return () => {
      live = false
    }
  }, [cik, tries, refresh])

  const shown = page?.ticker ?? ticker
  const name = page?.name ?? null
  const reportId = page?.snapshot?.report_id ?? null
  useEffect(() => onTop({ ticker: shown, name, reportId }), [shown, name, reportId, onTop])

  const snap = page?.snapshot ?? null
  return (
    <div className="panels digv" role="region" aria-label={`Dig deeper: ${shown}`}>
      {refreshFailed && (
        <div className="notice error dfail">
          <span>Couldn’t get today’s numbers: {refreshFailed}</span>
          {!snap && (
            <button className="btn2" onClick={refresh}>
              Try again
            </button>
          )}
        </div>
      )}
      {failed ? (
        <div className="notice error dfail">
          <span>Dig deeper didn’t load: {failed}</span>
          <button className="btn2" onClick={reread}>
            Try again
          </button>
        </div>
      ) : !page ? (
        <p className="loading fine">
          <Spinner />
          Loading…
        </p>
      ) : !page.has_report ? (
        <div className="empty">
          <b>No report on {shown} yet. Write one first, then dig deeper beside it.</b>
        </div>
      ) : snap ? (
        <Parts snap={snap} older={page.older} refreshing={refreshing} onRefresh={refresh} menu={menu} onTakeDone={reread} onTake={onTake} />
      ) : refreshing ? (
        <p className="fine loading">
          <Spinner />
          {GATHERING}
        </p>
      ) : null}
    </div>
  )
}

const GATHERING = 'Gathering today’s numbers…'

// ---------- the parts ----------

interface PartProps extends Pick<HTMLAttributes<HTMLElement>, 'onContextMenu' | 'onKeyDown'> {
  title: string
  part?: { state: PartState; note: string | null; as_of: string | null }
  source?: string
  wide?: boolean
  // The second part of a two-part row: it gets the hairline down the middle.
  right?: boolean
  // The quiet words at the right of the heading, in place of the part's date.
  aside?: string | null
  children: ReactNode
}

function Part({ title, part, source, wide, right, aside, children, ...rest }: PartProps) {
  const note = part && source ? partNote(part, source) : null
  const beside = aside ?? (part?.as_of && part.state !== 'stale' ? dayOf(part.as_of) : null)
  return (
    <section className={wide ? 'dpart wide' : right ? 'dpart right' : 'dpart'} aria-label={title} {...rest}>
      <h3>
        <span>{title}</span>
        {beside && <small>{beside}</small>}
      </h3>
      {note && <p className={part?.state === 'stale' ? 'fine hold' : 'fine'}>{note}</p>}
      {children}
    </section>
  )
}

interface PartsProps {
  snap: DigSnapshot
  older: number
  refreshing: boolean
  onRefresh: () => void
  menu: StockMenu
  onTakeDone: () => void
  onTake: (take: TakeTool | null) => void
}

function Parts({ snap, older, refreshing, onRefresh, menu, onTakeDone, onTake }: PartsProps) {
  const h = snap.header
  const year = yearBars(snap.peers.rows)
  return (
    <div className="dgrid">
      <Today snap={snap} older={older} refreshing={refreshing} onRefresh={onRefresh} menu={menu} />
      {/* Without a year to draw, the range has the row to itself. */}
      <Range levels={h.levels} close={h.close} wide={!year.length} />
      {year.length > 0 && <Year bars={year} sector={h.sector} ticker={h.ticker} />}
      <Peers snap={snap} menu={menu} />
      <News snap={snap} />
      <Take cik={snap.cik} onDone={onTakeDone} onTool={onTake} />
      <Sector snap={snap} />
      <Analysts snap={snap} />
      <Insiders snap={snap} />
      <Market snap={snap} />
      <Part title="Sources" wide>
        <ul className="dsrc">
          {snap.sources.filter((s, i, all) => all.findIndex((o) => o.name === s.name) === i).map((s) => (
            <li key={s.part}>
              <span>{s.name}</span>
              <small>{s.state === 'ok' ? (s.as_of ? dayOf(s.as_of) : '') : s.state === 'stale' ? `from ${s.as_of ? dayOf(s.as_of) : 'earlier'}` : s.state === 'off' ? 'not used' : 'didn’t answer'}</small>
            </li>
          ))}
        </ul>
        <p className="fine">Peers’ numbers are as of the report. News tone is Massive’s and never enters a score.</p>
        <p className="fine">{ADVICE_SHORT}</p>
      </Part>
    </div>
  )
}

// Whole dollars, for the range in one figure; the range card has the cents.
const whole = (v: number | null) => (v === null ? '—' : `$${Math.round(v).toLocaleString('en-US')}`)

// The company's figures at a glance. Its right-click menu opens anywhere on the card.
function Today({ snap, older, refreshing, onRefresh, menu }: { snap: DigSnapshot; older: number; refreshing: boolean; onRefresh: () => void; menu: StockMenu }) {
  const h = snap.header
  const lv = h.levels
  const past = (period: string) => snap.sector.returns.find((r) => r.period === period)?.stock ?? null
  const ranged = lv !== null && (lv.bear !== null || lv.base !== null || lv.bull !== null)
  // `look`: the colour of a gain or a loss, or words set in the page's own type.
  const facts: { label: string; value: ReactNode; look?: string }[] = [
    { label: 'Price', value: usd(h.close) },
    { label: `Since the ${lv?.source === 'prediction' ? 'prediction' : 'report'}`, value: signedPct(h.since_report, 1), look: tone(h.since_report) },
    { label: 'Past month', value: signedPct(past('1M'), 1), look: tone(past('1M')) },
    { label: 'Past year', value: signedPct(past('12M'), 1), look: tone(past('12M')) },
    { label: lv ? `Rating, as of ${shortDate(lv.report_date)}` : 'Rating', value: lv?.rating ?? 'Withheld', look: lv?.rating ? `words ${lv.rating.toLowerCase()}` : 'words' },
    { label: 'Score against peers', value: lv?.score_percentile == null ? '—' : ordinal(Math.round(lv.score_percentile)) },
    // A report with no range stored gets one dash, set like the other blanks, not three in a row.
    { label: 'Low – base – high', value: ranged ? `${whole(lv.bear)} – ${whole(lv.base)} – ${whole(lv.bull)}` : '—', look: ranged ? undefined : 'words' },
    { label: 'Uncertainty', value: riskLabel(lv?.uncertainty), look: 'words' }
  ]
  return (
    <Part title="Today’s numbers" aside={closeNote(snap)} wide {...menu.bind({ ticker: h.ticker, cik: h.cik }, { here: 'dig' })}>
      <dl className="dfacts">
        {facts.map((f) => (
          <div key={f.label}>
            <dt>{f.label}</dt>
            <dd className={f.look || undefined}>{f.value}</dd>
          </div>
        ))}
      </dl>
      <div className="dfoot">
        {refreshing ? (
          <p className="fine" role="status">
            <Spinner />
            {GATHERING}
          </p>
        ) : (
          <p className="fine">{gatheredLine(snap, older)}</p>
        )}
        <button className="plain sm" onClick={onRefresh} disabled={refreshing}>
          Refresh
        </button>
      </div>
    </Part>
  )
}

const RANGE = 'Where the price sits in the range'

function Range({ levels, close, wide }: { levels: WatchLevels | null; close: number | null; wide: boolean }) {
  const spots = levels && close !== null ? rangeSpots(levels, close) : null
  const flip = levels && close !== null ? flipOf({ levels, price: close }) : null
  if (!levels || close === null || !spots)
    return (
      <Part title={RANGE} wide={wide}>
        <p className="fine">The report has no range to place today’s close on.</p>
      </Part>
    )
  const marks: Mark[] = [
    { key: 'base', at: spots.base, title: `Base ${usd(levels.base)}` },
    ...(spots.sell !== null ? [{ key: 'sell', at: spots.sell, title: `Sell line ${usd(levels.sell_trigger)}` }] : []),
    ...(spots.buy !== null ? [{ key: 'buy', at: spots.buy, title: `Buy line ${usd(levels.buy_trigger)}` }] : []),
    ...(spots.then !== null ? [{ key: 'then', at: spots.then, title: `At the report ${usd(levels.report_price)}` }] : []),
    { key: 'now', at: spots.now, title: `Close ${usd(close)}` }
  ]
  const label = `Close ${usd(close)} against the report’s low ${usd(levels.bear)}, base ${usd(levels.base)} and high ${usd(levels.bull)}`
  return (
    <Part title={RANGE} aside={spots.buy !== null || spots.sell !== null ? 'rating-change prices marked' : null} wide={wide}>
      <div className="drange">
        <RangeBar from={spots.bear} to={spots.bull} marks={marks} label={label} />
        <div className="dends">
          <span>Low {usd(levels.bear)}</span>
          <span>Base {usd(levels.base)}</span>
          <span>High {usd(levels.bull)}</span>
        </div>
      </div>
      <dl className="dprices">
        <div>
          <dt>
            <i className="key now" aria-hidden="true" />
            Today
          </dt>
          <dd>{usd(close)}</dd>
        </div>
        {spots.then !== null && (
          <div>
            <dt>
              <i className="key then" aria-hidden="true" />
              At the report
            </dt>
            <dd>{usd(levels.report_price)}</dd>
          </div>
        )}
        <div>
          <dt>
            {flip && <i className={`key line ${flip.price === levels.sell_trigger ? 'sell' : 'buy'}`} aria-hidden="true" />}
            Rating changes at
          </dt>
          <dd>{flip ? `${flip.above ? 'above' : 'below'} ${usd(flip.price)} → ${flip.to}` : levels.rating ? 'not by price alone' : '—'}</dd>
        </div>
      </dl>
    </Part>
  )
}

// The past year against its peers, one bar each from the middle line.
function Year({ bars, sector, ticker }: { bars: YearBar[]; sector: string | null; ticker: string }) {
  const peers = bars.length - 1
  return (
    <Part title={sector ? `${sector}, past year` : 'The past year'} aside={`total return, ${ticker} and ${peers === YEAR_PEERS ? `its ${peers} highest-scored peers` : 'its peers'}`} right>
      <ul className="dyear">
        {bars.map((b) => (
          <li key={b.cik} className={b.me ? 'me' : undefined}>
            <span>{b.ticker}</span>
            <span className="dtrack" aria-hidden="true">
              <i className={b.value < 0 ? 'neg' : undefined} style={{ width: `${b.width.toFixed(1)}%` }} />
            </span>
            <span className="r">{signedPct(b.value, 1)}</span>
          </li>
        ))}
      </ul>
    </Part>
  )
}

function Sector({ snap }: { snap: DigSnapshot }) {
  const s = snap.sector
  const year = s.returns.find((r) => r.period === '12M')
  const label = year
    ? `${snap.header.ticker} ${signedPct(year.stock, 1)} over 12 months, the sector’s median ${signedPct(year.sector_median, 1)}, SPY ${signedPct(year.spy, 1)}`
    : `${snap.header.ticker}, its sector and SPY over 12 months`
  return (
    <Part title={`${snap.header.ticker}, its sector and SPY`} part={s} source="Prices" wide>
      {s.state !== 'off' && s.state !== 'down' && (
        <div className="dsector">
          <SectorChart part={s} ticker={snap.header.ticker} label={label} />
          <div>
            <table className="t compact small">
              <thead>
                <tr>
                  <th />
                  <th className="r">{snap.header.ticker}</th>
                  <th className="r">Sector median</th>
                  <th className="r">SPY</th>
                </tr>
              </thead>
              <tbody>
                {s.returns.map((r) => (
                  <tr key={r.period}>
                    <td>{r.period}</td>
                    <td className={`r ${tone(r.stock)}`}>{signedPct(r.stock, 1)}</td>
                    <td className="r">{signedPct(r.sector_median, 1)}</td>
                    <td className="r">{signedPct(r.spy, 1)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {s.rank !== null && s.rank_of !== null && (
              <p className="fine">
                Ranks {s.rank} of {s.rank_of} in {s.sector} over 12 months.
              </p>
            )}
            {s.left_out > 0 && <p className="fine">The sector line leaves out {s.left_out} {s.left_out === 1 ? 'member' : 'members'} without a year of prices.</p>}
          </div>
        </div>
      )}
    </Part>
  )
}

function Market({ snap }: { snap: DigSnapshot }) {
  const m = snap.market
  const r = snap.rates
  return (
    <Part title="Market" part={m} source="Prices" wide>
      <dl className="kv dmarket">
        <div>
          <dt>SPY, 12 months</dt>
          <dd className={tone(m.spy_12m)}>{signedPct(m.spy_12m, 1)}</dd>
        </div>
        <div>
          <dt>SPY’s 1-month swings</dt>
          <dd>{m.volatility_percentile === null ? '—' : `${ordinal(Math.round(m.volatility_percentile))} percentile of the last two years`}</dd>
        </div>
        {r.rates.map((x) => (
          <div key={x.id}>
            <dt>{x.label}</dt>
            <dd>
              {plainPct(x.value, 1)} <small>{shortDate(x.date)}</small>
            </dd>
          </div>
        ))}
      </dl>
      {m.scaling_note && <p className="fine">{m.scaling_note}</p>}
      {partNote(r, 'FRED') && <p className={r.state === 'stale' ? 'fine hold' : 'fine'}>{partNote(r, 'FRED')}</p>}
    </Part>
  )
}

// The peers, half a row: how each scores and has done. All their numbers opens the card across the
// page with the report's key figures for each.
function Peers({ snap, menu }: { snap: DigSnapshot; menu: StockMenu }) {
  const p = snap.peers
  const [all, setAll] = useState(false)
  const [full, setFull] = useState(false)
  const peerCount = p.rows.filter((r) => !r.is_company).length
  const shownRows = all ? p.rows : p.rows.filter((r, i) => r.is_company || i <= FIRST_ROWS)
  // A number no member has (the ratios the method leaves out for banks and insurers) gets no column.
  const columns = p.columns.filter((c) => p.rows.some((r) => (r.numbers[c.key] ?? null) !== null))
  const shownColumns = full ? columns : []
  return (
    <Part title="Peers" part={p} source="The report’s stored numbers" aside={p.rows.length > 0 ? `numbers as of the report${p.report_date ? ` of ${shortDate(p.report_date)}` : ''}; returns to today` : null} wide={full}>
      {p.rows.length > 0 && (
        <>
          <div className="dscroll">
            <table className="t compact small dpeers">
              <thead>
                <tr>
                  <th>Company</th>
                  <th>Our rating</th>
                  <th className="r">Score</th>
                  {shownColumns.map((c) => (
                    <th key={c.key} className="r">
                      {c.label}
                    </th>
                  ))}
                  <th className="r">Since the report</th>
                  <th className="r">12 months</th>
                </tr>
              </thead>
              <tbody>
                {shownRows.map((r) => (
                  <tr key={r.cik} className={r.is_company ? 'me' : undefined} {...menu.bind({ ticker: r.ticker, cik: r.cik }, r.is_company ? { here: 'dig' } : undefined)}>
                    <th scope="row">
                      {/* The company's menu (its report, Dig deeper, the watchlist), as a right-click on the row gives. */}
                      <button className="link" aria-haspopup="menu" aria-label={`${r.ticker} options`} onClick={(e) => menu.openBelow({ ticker: r.ticker, cik: r.cik }, e.currentTarget, r.is_company ? { here: 'dig' } : undefined)}>
                        {r.ticker}
                      </button>
                      <span>{r.name}</span>
                    </th>
                    <td>{r.rating ? <span className={`rate ${r.rating.toLowerCase()}`}>{r.rating}</span> : <span className="faint">—</span>}</td>
                    <td className="r">{r.score === null ? '—' : Math.round(r.score)}</td>
                    {shownColumns.map((c) => (
                      <td key={c.key} className="r">
                        {metricText(c.key, r.numbers[c.key] ?? null)}
                      </td>
                    ))}
                    <td className={`r ${tone(r.since_report)}`}>{signedPct(r.since_report, 1)}</td>
                    <td className={`r ${tone(r.return_12m)}`}>{signedPct(r.return_12m, 1)}</td>
                  </tr>
                ))}
              </tbody>
              <tfoot>
                <tr>
                  <th scope="row">Peers’ median</th>
                  <td />
                  <td className="r">{p.median.score === undefined || p.median.score === null ? '—' : Math.round(p.median.score)}</td>
                  {shownColumns.map((c) => (
                    <td key={c.key} className="r">
                      {metricText(c.key, p.median[c.key] ?? null)}
                    </td>
                  ))}
                  <td className="r">{signedPct(p.median.since_report ?? null, 1)}</td>
                  <td className="r">{signedPct(p.median.return_12m ?? null, 1)}</td>
                </tr>
              </tfoot>
            </table>
          </div>
          <div className="dmores">
            {columns.length > 0 && (
              <button className="link dmore" aria-expanded={full} onClick={() => setFull((f) => !f)}>
                {full ? 'Fewer numbers' : 'All their numbers'}
              </button>
            )}
            {!all && peerCount > FIRST_ROWS && (
              <button className="link dmore" onClick={() => setAll(true)}>
                Show all {peerCount} peers
              </button>
            )}
          </div>
          {p.recomputed_note && <p className="fine">{p.recomputed_note}</p>}
        </>
      )}
    </Part>
  )
}

function Analysts({ snap }: { snap: DigSnapshot }) {
  const a = snap.analysts
  const v = a.view
  const t = v?.target
  const ours = a.ours
  let bar: ReactNode = null
  if (t && t.low !== null && t.high !== null && t.high > t.low && t.low > 0) {
    const values = [t.low, t.high, ...(ours?.base ? [ours.base] : []), ...(snap.header.close ? [snap.header.close] : [])]
    const lo = Math.log(Math.min(...values) * 0.96)
    const hi = Math.log(Math.max(...values) * 1.04)
    const x = (p: number) => ((Math.log(p) - lo) / (hi - lo)) * 100
    const marks: Mark[] = [
      ...(t.mean !== null ? [{ key: 'avg', at: x(t.mean), title: `Their average ${usd(t.mean)}` }] : []),
      ...(ours?.base ? [{ key: 'ours', at: x(ours.base), title: `Our base ${usd(ours.base)}` }] : []),
      ...(snap.header.close ? [{ key: 'now', at: x(snap.header.close), title: `Close ${usd(snap.header.close)}` }] : [])
    ]
    bar = <RangeBar plain from={x(t.low)} to={x(t.high)} marks={marks} label={`Analysts’ targets ${usd(t.low)} to ${usd(t.high)}, average ${usd(t.mean)}; our base ${usd(ours?.base)}`} />
  }
  return (
    <Part title="Analysts" part={a} source="analystdb">
      {a.state !== 'off' && a.state !== 'down' && v && (
        <>
          {bar}
          <dl className="kv dkeys">
            <dt>Firms</dt>
            <dd>{v.n_firms ?? '—'}</dd>
            <dt>Ratings</dt>
            <dd>{v.sides ? `${v.sides.buy} Buy, ${v.sides.hold} Hold, ${v.sides.sell} Sell` : '—'}</dd>
            <dt>
              <i className="key avg" aria-hidden="true" />
              Their average target
            </dt>
            <dd>{usd(t?.mean)}</dd>
            <dt>Their low – high</dt>
            <dd>{t ? `${usd(t.low)} – ${usd(t.high)}` : '—'}</dd>
            <dt>
              <i className="key ours" aria-hidden="true" />
              Our base
            </dt>
            <dd>{usd(ours?.base)}</dd>
          </dl>
          {v.changes && v.changes.length > 0 && (
            <table className="t compact small">
              <tbody>
                {v.changes.slice(0, 6).map((c, i) => (
                  <tr key={`${c.date}-${c.firm}-${i}`}>
                    <td>{c.date_text}</td>
                    <td>{c.firm}</td>
                    <td>{c.rating_text}</td>
                    <td className="r">{c.target_text}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          <p className="fine">The analysts’ view, shown beside our numbers and never part of them.</p>
        </>
      )}
    </Part>
  )
}

function Insiders({ snap }: { snap: DigSnapshot }) {
  const s = snap.insiders
  return (
    <Part title="Insiders" part={s} source="SEC Form 4 filings" right>
      {s.state !== 'off' && s.state !== 'down' && (
        <>
          <dl className="kv">
            <dt>Bought, last 6 months</dt>
            <dd>{tradeLine(s.buys)}</dd>
            <dt>Sold, last 6 months</dt>
            <dd>{tradeLine(s.sells)}</dd>
          </dl>
          {s.routine_free_buyers.length > 0 && <p className="fine">Not a yearly routine: {s.routine_free_buyers.join(', ')} bought in the last 6 months.</p>}
          {s.rows.length > 0 && (
            <table className="t compact small">
              <tbody>
                {s.rows.slice(0, 8).map((r, i) => (
                  <tr key={`${r.date}-${r.owner}-${i}`}>
                    <td>{shortDate(r.date)}</td>
                    <td>{r.owner}</td>
                    <td className={r.code === 'P' ? 'up' : 'down'}>{r.code === 'P' ? 'Bought' : 'Sold'}</td>
                    <td className="r">{r.shares === null ? '—' : r.shares.toLocaleString('en-US')}</td>
                    <td className="r">{r.price === null || r.shares === null ? '' : compact(r.price * r.shares)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </>
      )}
    </Part>
  )
}

function News({ snap }: { snap: DigSnapshot }) {
  const n = snap.news
  const [all, setAll] = useState(false)
  const items = all ? n.items : n.items.slice(0, FIRST_ROWS)
  const open = (url: string) => void window.tearsheet.openExternal(url)
  const on = n.state !== 'off' && n.state !== 'down'
  return (
    <Part title="News" part={n} source="Massive news" aside={on ? `${n.since ? `Since ${shortDate(n.since)}: ` : ''}${toneLine(n.tone)}` : null} right>
      {on && (
        <>
          <ul className="dnews">
            {items.map((item, i) => (
              <li key={`${item.url}-${i}`}>
                <small>
                  {item.publisher}
                  {item.published ? ` · ${dayOf(item.published)}` : ''}
                </small>
                <span className="dhl">
                  {item.openable ? (
                    <a
                      href={item.url}
                      onClick={(e) => {
                        e.preventDefault()
                        open(item.url)
                      }}
                    >
                      {item.title}
                    </a>
                  ) : (
                    <span>{item.title}</span>
                  )}
                  {/* An article with no tone is only counted, in the line above. */}
                  {item.tone && (
                    <span className={`dtone ${item.tone}`} title={item.tone_why ?? undefined}>
                      {item.tone}
                    </span>
                  )}
                </span>
              </li>
            ))}
          </ul>
          {!all && n.items.length > FIRST_ROWS && (
            <button className="link dmore" onClick={() => setAll(true)}>
              Show all {n.items.length} articles
            </button>
          )}
        </>
      )}
    </Part>
  )
}
