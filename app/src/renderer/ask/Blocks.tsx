// What an answer draws beside its words: tables, the score parts, price ranges, line and bar
// charts, and a page of a filing. The engine worked out every figure; nothing is computed here
// but where it goes.

import { useEffect, useLayoutEffect, useRef, useState } from 'react'

import type { AskBlock } from '../../shared/protocol'
import { shortDate } from '../nav'
import { cellTone, figure, lineChart, pointsOf, rangeScale, say, spread, usd } from './reading'

type Colour = (who: string) => string | null

export function Block({ block: b, colour }: { block: AskBlock; colour: Colour }) {
  if (b.kind === 'passage')
    return (
      <figure className="afig">
        <div className="apaper">
          <header>{say(b.title)}</header>
          {/* The filing's own words, never touched. */}
          <div className="apage">
            {b.note && b.text && <p className="dim">{b.note}</p>}
            <p>{b.text || b.note}</p>
          </div>
        </div>
      </figure>
    )
  // A table of companies says what it is by itself.
  const bare = b.kind === 'table' && b.tickers.length > 0
  return (
    <figure className={bare ? 'afig bare' : 'afig'}>
      {!bare && <figcaption>{say(b.title)}</figcaption>}
      {b.kind === 'table' ? <Table b={b} colour={colour} /> : b.kind === 'score_parts' ? <Parts b={b} /> : b.kind === 'ranges' ? <Ranges b={b} /> : b.kind === 'bars' ? <Bars b={b} /> : <Line b={b} colour={colour} />}
      {b.note && <small>{say(b.note)}</small>}
    </figure>
  )
}

function Table({ b, colour }: { b: AskBlock; colour: Colour }) {
  // Dots only when a chart in the answer gave every company here a colour.
  const dots = b.tickers.length > 0 && b.tickers.every((t) => colour(t))
  return (
    <div className="asktable" tabIndex={0} role="region" aria-label={b.title}>
      <table>
        <thead>
          <tr>
            {b.columns.map((c, i) => (
              <th key={i} scope="col">
                {say(c)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {b.rows.map((row, r) => (
            <tr key={r}>
              <td>
                {dots && <i className="dot" style={{ background: colour(b.tickers[r]) ?? undefined }} />}
                {b.tickers[r] ? (
                  <>
                    <b>{row[0]}</b>
                    <small>{b.tickers[r]}</small>
                  </>
                ) : (
                  say(row[0])
                )}
              </td>
              {row.slice(1).map((v, i) => {
                const tone = cellTone(v)
                return (
                  <td key={i} className={tone === 'rating' ? undefined : (tone ?? undefined)}>
                    {tone === 'rating' ? <span className={`tag4 ${v.toLowerCase()}`}>{v}</span> : say(v)}
                  </td>
                )
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

// The report score's parts, 0 to 100, higher is better: the stronger the fill, the higher the score.
function Parts({ b }: { b: AskBlock }) {
  return (
    <div className="asktable" tabIndex={0} role="region" aria-label={b.title}>
      <table className="aparts">
        <thead>
          <tr>
            {b.columns.map((c, i) => (
              <th key={i} scope="col">
                {c}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {b.rows.map((row, r) => (
            <tr key={r}>
              <th scope="row">{row[0]}</th>
              {row.slice(1).map((v, i) =>
                /^\d+$/.test(v) ? (
                  <td key={i} style={{ '--v': (0.05 + (Number(v) / 100) * 0.5).toFixed(2) } as React.CSSProperties}>
                    {v}
                  </td>
                ) : (
                  <td key={i} className="none" title={v}>
                    –
                  </td>
                )
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function Ranges({ b }: { b: AskBlock }) {
  const box = useRef<HTMLDivElement>(null)
  const scale = rangeScale(b)
  // The three prices under each range are kept apart and inside it, by their widths as drawn.
  useLayoutEffect(() => {
    const el = box.current
    if (!el) return
    const lay = () => {
      const track = el.querySelector<HTMLElement>('.t')
      const width = track?.clientWidth ?? 0
      if (width === 0) return
      const head = el.querySelector<HTMLElement>('.today span')
      if (head) head.style.left = `${Math.max(0, Math.min(width - head.offsetWidth, (scale.now / 100) * width - head.offsetWidth / 2))}px`
      el.querySelectorAll<HTMLElement>('.t').forEach((t, i) => {
        const spans = [...t.querySelectorAll<HTMLElement>('span')]
        const row = scale.rows[i]
        const at = [row.low, row.middle, row.high].map((p) => (p / 100) * width) as [number, number, number]
        spread(at, spans.map((s) => s.offsetWidth) as [number, number, number], width).forEach((x, k) => (spans[k].style.left = `${x}px`))
      })
    }
    lay()
    const watch = new ResizeObserver(lay)
    watch.observe(el)
    return () => watch.disconnect()
  })
  return (
    <div ref={box} className="aranges" style={{ '--now': `${scale.now}%` } as React.CSSProperties}>
      <div className="today">
        <span>Today’s price</span>
      </div>
      {b.ranges.map((r, i) => {
        const { low, middle, high } = scale.rows[i]
        return (
          <div key={r.ticker} className="arange">
            <div className="n">
              <b>{r.name}</b>
              <span>{usd(r.price)} today</span>
            </div>
            <div className="t" role="img" aria-label={`${r.name}: low ${usd(r.low)}, middle ${usd(r.middle)}, high ${usd(r.high)}, price ${usd(r.price)}`}>
              <i style={{ left: `${low}%`, width: `${high - low}%` }} />
              <u style={{ left: `${middle}%` }} />
              <span>{usd(r.low)}</span>
              <span className="m">{usd(r.middle)}</span>
              <span>{usd(r.high)}</span>
            </div>
          </div>
        )
      })}
    </div>
  )
}

function Bars({ b }: { b: AskBlock }) {
  const most = Math.max(...b.bars.map((x) => Math.abs(x.value ?? 0))) || 1
  return (
    <div className="abars">
      {b.bars.map((x, i) => (
        <div key={i}>
          <span className="n">{x.label}</span>
          {x.value === null ? (
            <span className="none">{x.text || 'No figure'}</span>
          ) : (
            <span className="t">
              <i className={x.value < 0 ? 'neg' : undefined} style={{ width: `${Math.max(1, (Math.abs(x.value) / most) * 68)}%` }} />
              {say(x.text)}
            </span>
          )}
        </div>
      ))}
    </div>
  )
}

const DEFAULT_WIDTH = 740

function Line({ b, colour }: { b: AskBlock; colour: Colour }) {
  const box = useRef<HTMLDivElement>(null)
  const tip = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(DEFAULT_WIDTH)
  const [day, setDay] = useState<string | null>(null)
  // Drawn at the width it has, so its words stay the size of the page's.
  useLayoutEffect(() => {
    const el = box.current
    if (!el) return
    const measure = () => el.clientWidth > 0 && setWidth(el.clientWidth)
    measure()
    const watch = new ResizeObserver(measure)
    watch.observe(el)
    return () => watch.disconnect()
  }, [])
  const c = lineChart(b, width)
  const x = c && day ? c.x(day) : 0
  useLayoutEffect(() => {
    const el = tip.current
    if (!el) return
    el.style.left = `${Math.max(0, x > width / 2 ? x - el.offsetWidth - 12 : x + 12)}px`
  }, [x, width])
  // A chart scrolled away or redrawn forgets where the pointer was.
  useEffect(() => setDay(null), [b])
  if (!c) return <p className="fine">There are no prices to draw.</p>
  const many = c.lines.length > 1
  const slim = width < 560
  const paint = (who: string) => (many ? (colour(who) ?? 'var(--muted)') : 'var(--accent)')
  const drawn = b.series.filter((s) => s.points.length > 0)
  const values = day
    ? drawn
        .map((s) => ({ s, v: pointsOf(s).find((p) => p[0] === day)?.[1] }))
        .filter((p): p is { s: (typeof drawn)[number]; v: number } => p.v !== undefined)
        .sort((a, z) => z.v - a.v)
    : []
  const short = (l: { name: string; who: string }) => (slim ? l.who : l.name.length > 17 ? `${l.name.slice(0, 16).trim()}…` : l.name)
  return (
    <div
      ref={box}
      className="aplot"
      onPointerMove={(e) => {
        const r = box.current!.getBoundingClientRect()
        setDay(c.dayAt(e.clientX - r.left))
      }}
      onPointerLeave={() => setDay(null)}
    >
      <svg width={c.width} height={c.height} viewBox={`0 0 ${c.width} ${c.height}`} role="img" aria-label={`${b.title}: ${drawn.map((s) => `${s.name} ${figure(b.unit, pointsOf(s).at(-1)![1], true)}`).join(', ')}`}>
        {c.ticks.map((t) => (
          <g key={t.y}>
            <line x1={c.left} x2={c.right} y1={t.y} y2={t.y} className={t.zero ? 'zero' : 'grid'} />
            <text x={c.left - 8} y={t.y + 4} textAnchor="end" className="n">
              {t.text}
            </text>
          </g>
        ))}
        <text x={c.left} y={c.height - 6}>
          {shortDate(c.first)}
        </text>
        <text x={c.right} y={c.height - 6} textAnchor="end">
          {shortDate(c.last)}
        </text>
        {c.marks.map((m, i) => (
          <line key={i} x1={m.x} x2={m.x} y1={c.top} y2={c.bottom} className="when">
            <title>{`${m.label}, ${shortDate(m.date)}`}</title>
          </line>
        ))}
        {c.lines.map((l) => (
          <path key={l.who} d={l.path} fill="none" stroke={paint(l.who)} strokeWidth={2} strokeLinejoin="round" />
        ))}
        {many &&
          c.lines.map((l) => (
            <g key={l.who}>
              <circle cx={c.right + 9} cy={l.y} r={4} fill={paint(l.who)} />
              <text x={c.right + 17} y={l.y + 4.5} className="end">
                {short(l)}
              </text>
            </g>
          ))}
        {day && <line x1={x} x2={x} y1={c.top} y2={c.bottom} className="rule" />}
      </svg>
      {day && (
        <div ref={tip} className="atip">
          <b>{shortDate(day)}</b>
          {values.map(({ s, v }) => (
            <div key={s.ticker || s.name}>
              <i style={{ background: paint(s.ticker || s.name) }} />
              {many && `${s.name} `}
              {figure(b.unit, v, true)}
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
