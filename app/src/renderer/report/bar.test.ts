import { readFileSync } from 'node:fs'

import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'

import type { CompanyRow, ReportBar as BarNumbers } from '../../shared/protocol'
import { dayMove, FOLDS, foldToFit, gap, listBar, ordinal, peersNote, rangeMarks, ratingNote } from './bar'
import { ReportBar } from './ReportBar'

// Nvidia's report of Nov 5, with the close of Nov 6 (the stored numbers).
const NVDA: BarNumbers = {
  close: 186.64,
  close_date: '2026-11-06',
  previous_close: 183.23,
  rating: 'Hold',
  capped: true,
  red_flags: ['Risk-factor change'],
  range: { bear: 130.16, base: 233.7, bull: 419.62 },
  percentile: 74,
  peers: 40
}

const drawn = (bar: BarNumbers) => renderToStaticMarkup(createElement(ReportBar, { ticker: 'NVDA', name: 'NVIDIA CORP', bar }))
const css = readFileSync(new URL('./report.css', import.meta.url), 'utf8')

describe('dayMove', () => {
  it('gives the move from the close before in dollars and %', () => {
    expect(dayMove(186.64, 183.23)).toEqual({ dollars: '+$3.41', percent: '+1.9%', dir: 'up' })
    expect(dayMove(342.37, 344.0425)).toEqual({ dollars: '−$1.67', percent: '−0.5%', dir: 'down' })
  })

  it('calls under half a cent no move', () => {
    expect(dayMove(100, 100.004)).toEqual({ dollars: '$0.00', percent: '0.0%', dir: 'flat' })
  })

  it('has nothing to say without both closes', () => {
    expect(dayMove(186.64, null)).toBeNull()
    expect(dayMove(null, 183.23)).toBeNull()
    expect(dayMove(186.64, 0)).toBeNull()
  })
})

describe('gap and ordinal', () => {
  it('puts the base case against the last close', () => {
    expect(gap(233.7, 186.64)).toEqual({ text: '+25.2%', dir: 'up' })
    expect(gap(394.02, 449.04)).toEqual({ text: '−12.3%', dir: 'down' })
    expect(gap(100, 0)).toBeNull()
  })

  it('writes percentiles as people say them', () => {
    expect([1, 2, 3, 4, 11, 12, 13, 21, 22, 74, 101, 111].map(ordinal)).toEqual(['1st', '2nd', '3rd', '4th', '11th', '12th', '13th', '21st', '22nd', '74th', '101st', '111th'])
  })
})

describe('rangeMarks', () => {
  it('places the marks between the bear and bull ends', () => {
    const m = rangeMarks(NVDA.range!, 186.64)
    expect(m.bear).toBe(0)
    expect(m.bull).toBe(1)
    expect(m.close).toBeCloseTo((186.64 - 130.16) / (419.62 - 130.16))
    expect(m.base).toBeGreaterThan(m.close)
  })

  it('widens the scale for a close outside the range', () => {
    const below = rangeMarks({ bear: 100, base: 150, bull: 200 }, 50)
    expect(below.close).toBe(0)
    expect(below.bear).toBeCloseTo(1 / 3)
    const above = rangeMarks({ bear: 100, base: 150, bull: 200 }, 250)
    expect(above.close).toBe(1)
    expect(above.bull).toBeCloseTo(2 / 3)
  })
})

describe('the notes on pointing at a part', () => {
  it('names the red flag behind a capped Hold', () => {
    expect(ratingNote(NVDA)).toBe('Capped at Hold by a red flag: risk-factor change')
    expect(ratingNote({ ...NVDA, capped: false, rating: 'Buy' })).toBe('Against its peer group over the next 12 months')
  })

  it('counts the peers when the group is known', () => {
    expect(peersNote(NVDA)).toBe('Scores in the 74th percentile of its 40 peers')
    expect(peersNote({ ...NVDA, peers: null })).toBe('Scores in the 74th percentile of its peer group')
  })
})

describe('fitting the bar to the toolbar', () => {
  it('folds the range first, then the buttons’ words, and the day’s move and the rating last', () => {
    expect(FOLDS).toEqual(['range', 'labels', 'peers', 'base', 'space', 'move', 'rating'])
  })

  it('takes the fewest steps that fit, and every one when none does', () => {
    // How wide the toolbar is with each number of steps taken.
    const widths = [900, 820, 700, 600, 540, 500, 420, 380]
    const steps = (room: number) => {
      const tried: number[] = []
      const k = foldToFit(
        (n) => tried.push(n),
        () => widths[tried[tried.length - 1]] <= room
      )
      // The last one tried is the one left on the page.
      expect(tried[tried.length - 1]).toBe(k)
      return k
    }
    expect(steps(1000)).toBe(0)
    expect(steps(820)).toBe(1)
    expect(steps(819)).toBe(2)
    expect(steps(400)).toBe(7)
    expect(steps(200)).toBe(FOLDS.length)
  })

  it('has a rule for every step, and none that hides the ticker or the price', () => {
    for (const fold of FOLDS) expect(css, fold).toContain(`[data-fold~="${fold}"]`)
    for (const rule of css.match(/[^}]*data-fold[^}]*\}/g) ?? []) expect(rule).not.toMatch(/rbar-(tk|px)[^}]*display: none/)
  })
})

describe('the bar', () => {
  it('shows the price and the day’s move, then the report’s call', () => {
    const html = drawn(NVDA)
    expect(html).toContain('<h1 class="rbar-tk" title="NVIDIA CORP" aria-label="NVDA, NVIDIA CORP">NVDA</h1>')
    expect(html).toContain('$186.64')
    expect(html).toContain('+$3.41 (+1.9%)')
    expect(html).toContain('<b>Hold</b><small>capped</small>')
    expect(html).toContain('$233.70')
    expect(html).toContain('+25.2%')
    expect(html).toContain('$130')
    expect(html).toContain('$420')
    expect(html).toContain('<b>74th</b>')
  })

  it('says what each part means when you point at it', () => {
    const html = drawn(NVDA)
    expect(html).toContain('title="Close on Nov 6"')
    expect(html).toContain('title="Change from the close before, $183.23"')
    expect(html).toContain('title="Capped at Hold by a red flag: risk-factor change"')
    expect(html).toContain('title="12-month range: bear $130.16, base $233.70, bull $419.62. The dot is the last close."')
  })

  it('leaves out what it does not know, with no empty box', () => {
    const html = drawn({ ...NVDA, previous_close: null, range: null, percentile: null })
    expect(html).not.toContain('rbar-mv')
    expect(html).not.toContain('rbar-base')
    expect(html).not.toContain('rbar-rng')
    expect(html).not.toContain('rbar-peers')
    expect(html).toContain('<b>Hold</b>')
    expect(drawn({ ...NVDA, rating: null, range: null, percentile: null })).not.toContain('rbar-box')
  })
})

describe('listBar', () => {
  const row: CompanyRow = { cik: 1045810, ticker: 'NVDA', name: 'NVIDIA CORP', report_id: 'rep-1', report_date: '2026-11-05', reports: 1, price: 186.64, price_date: '2026-11-06', created_at: '2026-11-05T14:00:00Z', report_ids: ['rep-1'], since_report: null, move_note: null, rating: 'Hold', official: false, sector: null, pinned: false }

  it('starts from the sidebar’s last close and the list’s rating while the report loads', () => {
    expect(listBar(row, 'Hold')).toEqual({ ...NVDA, previous_close: null, capped: false, red_flags: [], range: null, percentile: null, peers: null })
    expect(drawn(listBar(row, 'Hold'))).toContain('$186.64')
  })

  it('ignores a rating it does not know, and works with no row at all', () => {
    expect(listBar(row, 'Strong buy').rating).toBeNull()
    expect(listBar(undefined, null).close).toBeNull()
  })
})

// The toolbar drags the window, and Chromium only lets a part take the pointer (and so show what
// it means) when it is no-drag.
describe('the bar and the window drag', () => {
  it('lets its parts take the pointer', () => {
    expect(css).toMatch(/\.top \.rbar > \*, \.top \.rbar-box > span \{ -webkit-app-region: no-drag; \}/)
    expect(css).toMatch(/\.top \.rdate \{[^}]*-webkit-app-region: no-drag/)
  })
})
