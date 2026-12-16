// The report page's top bar, in the toolbar: the ticker, the last close and the day's move, then
// the report's call in one rounded box. Pointing at a part says what it means; the space between
// them still drags the window. The whole toolbar is one row that folds to fit (useFold, bar.ts).

import { useLayoutEffect, type RefObject } from 'react'

import type { PriceRange, ReportBar as BarNumbers } from '../../shared/protocol'
import { localDate } from '../nav'
import { baseNote, closeNote, dayMove, FOLDS, foldToFit, gap, money, moveNote, ordinal, peersNote, rangeMarks, rangeNote, ratingNote, wholeDollars } from './bar'

// The 12-month range as a small line: bear to bull, a tick at the base case and a dot at the
// last close.
function RangeLine({ range, close }: { range: PriceRange; close: number }) {
  const m = rangeMarks(range, close)
  const at = (f: number) => `${(f * 100).toFixed(1)}%`
  return (
    <span className="rline" aria-hidden="true">
      <i className="span" style={{ left: at(m.bear), width: at(m.bull - m.bear) }} />
      <i className="tick" style={{ left: at(m.base) }} />
      <i className="now" style={{ left: at(m.close) }} />
    </span>
  )
}

export function ReportBar({ ticker, name, bar }: { ticker: string; name: string | null; bar: BarNumbers }) {
  const move = dayMove(bar.close, bar.previous_close)
  const base = bar.range && bar.close !== null ? gap(bar.range.base, bar.close) : null
  return (
    <div className="rbar">
      <h1 className="rbar-tk" title={name ?? undefined} aria-label={name ? `${ticker}, ${name}` : ticker}>
        {ticker}
      </h1>
      {bar.close !== null && (
        <span className="rbar-px" title={closeNote(bar)}>
          {money.format(bar.close)}
        </span>
      )}
      {move && (
        <span className={`rbar-mv ${move.dir}`} title={moveNote(bar)}>
          {move.dollars} ({move.percent})
        </span>
      )}
      {(bar.rating || base || bar.percentile !== null) && (
        <span className="rbar-box">
          {bar.rating && (
            <span className={`rbar-rate ${bar.rating.toLowerCase()}`} title={ratingNote(bar)}>
              <b>{bar.rating}</b>
              {bar.capped && <small>capped</small>}
            </span>
          )}
          {bar.range && base && (
            <span className="rbar-base" title={baseNote(bar.range)}>
              <small>Base</small>
              <b>{money.format(bar.range.base)}</b>
              <span className={base.dir}>{base.text}</span>
            </span>
          )}
          {bar.range && bar.close !== null && (
            <span className="rbar-rng" title={rangeNote(bar.range)}>
              <small>{wholeDollars.format(bar.range.bear)}</small>
              <RangeLine range={bar.range} close={bar.close} />
              <small>{wholeDollars.format(bar.range.bull)}</small>
            </span>
          )}
          {bar.percentile !== null && (
            <span className="rbar-peers" title={peersNote(bar)}>
              <small>Peers</small>
              <b>{ordinal(bar.percentile)}</b>
            </span>
          )}
        </span>
      )}
    </div>
  )
}

// Keeps the report's toolbar on one row: it takes the fewest fold steps (bar.ts FOLDS) that let
// everything in it fit, and looks again after every render, and whenever the toolbar or anything
// in it changes size (the window, the sidebar, the find field, the Numbers / Text switch). The
// observer runs before the frame is drawn, so nothing sits cut off as the window is resized. With
// `on` false (any other page) the toolbar is left alone.
export function useFold(header: RefObject<HTMLElement>, on: boolean): void {
  const fit = () => {
    const el = header.current
    if (!el) return
    if (!on) return void el.removeAttribute('data-fold')
    foldToFit(
      (k) => el.setAttribute('data-fold', FOLDS.slice(0, k).join(' ')),
      () => {
        const room = el.clientWidth - parseFloat(getComputedStyle(el).paddingRight || '0')
        return Array.from(el.children).every((c) => !(c instanceof HTMLElement) || c.offsetLeft + c.offsetWidth <= room + 1)
      }
    )
  }
  useLayoutEffect(fit)
  useLayoutEffect(() => {
    const el = header.current
    if (!el || !on) return
    const watch = new ResizeObserver(fit)
    watch.observe(el)
    for (const c of el.children) watch.observe(c)
    return () => watch.disconnect()
  })
}

// The label of the menu of the company's other reports: the report's date, the local day it was
// written (as the subtitle reads).
export function reportDateLabel(createdAt: string, now: Date = new Date()) {
  return localDate(createdAt, now)
}
