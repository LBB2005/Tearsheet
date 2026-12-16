import { describe, expect, it } from 'vitest'

import type { PredictionSummary } from '../../shared/protocol'
import { DEFAULT_RULE, logRows, type LogRow } from './screen'
import { averageMove, barScale, furthest, matrix, moveText, ranked, scoreboard, sinceOf, towardBase, twoEnds, wayOf } from './since'

const p = (ticker: string, from: number | null, now: number | null, over: Partial<PredictionSummary> = {}): PredictionSummary => ({
  prediction_id: `p-${ticker}`,
  cik: ticker.charCodeAt(0) * 100 + (ticker.charCodeAt(1) || 0),
  ticker,
  run_at: '2026-11-08T03:00:00+00:00',
  rating: 'Hold',
  bear: 50,
  base: 120,
  bull: 200,
  grades: [],
  sector: 'Energy',
  price: now,
  report_price: from,
  ...over
})
const rows = (...ps: PredictionSummary[]): LogRow[] => logRows(ps, DEFAULT_RULE)
const names = (xs: LogRow[]) => xs.map((r) => r.p.ticker)

describe('the move since the report', () => {
  it('is today’s close over the report’s, less one', () => {
    expect(sinceOf(p('A', 100, 104))).toBeCloseTo(0.04)
    expect(sinceOf(p('A', 100, 90))).toBeCloseTo(-0.1)
  })

  it('is unknown without both closes', () => {
    expect(sinceOf(p('A', null, 104))).toBeNull()
    expect(sinceOf(p('A', 100, null))).toBeNull()
    expect(sinceOf(p('A', 0, 104))).toBeNull()
    expect(moveText(null)).toBe('—')
  })

  it('never has a signed zero, nor a zero in green or red', () => {
    expect(moveText(0.0004)).toBe('0.0%')
    expect(moveText(-0.0004)).toBe('0.0%')
    expect([wayOf(0.0004), wayOf(-0.0004), wayOf(0), wayOf(null)]).toEqual(['flat', 'flat', 'flat', 'flat'])
    expect(moveText(0.0006)).toBe('+0.1%')
    expect(moveText(-0.027)).toBe('−2.7%')
    expect(wayOf(-0.027)).toBe('down')
    // In whole percents, as the upside is written.
    expect(moveText(-0.004, 0)).toBe('0%')
    expect(wayOf(-0.004, 0)).toBe('flat')
    expect(moveText(0.57, 0)).toBe('+57%')
  })
})

describe('the scoreboard', () => {
  const board = scoreboard(
    rows(p('UP', 100, 110, { rating: 'Buy' }), p('DN', 100, 94, { rating: 'Buy' }), p('EVEN', 100, 100.01), p('NONE', null, 100), p('S', 100, 80, { rating: 'Sell' }))
  )

  it('has a line for every prediction and for each rating', () => {
    expect(board.map((l) => [l.rating, l.count])).toEqual([
      ['All', 5],
      ['Buy', 2],
      ['Hold', 2],
      ['Sell', 1]
    ])
  })

  it('averages what has moved, and counts a 0.0% as neither up nor down', () => {
    expect(board[1]).toMatchObject({ up: 1, down: 1, flat: 0 })
    expect(board[1].average).toBeCloseTo(0.02)
    expect(board[2]).toMatchObject({ up: 0, down: 0, flat: 1 })
    expect(board[0].best?.p.ticker).toBe('UP')
    expect(board[0].worst?.p.ticker).toBe('S')
  })

  it('is empty, not wrong, with nothing to go on', () => {
    expect(scoreboard([])[0]).toEqual({ rating: 'All', count: 0, average: null, up: 0, down: 0, flat: 0, best: null, worst: null })
    expect(averageMove(rows(p('NONE', null, 100)))).toBeNull()
  })
})

describe('ranked', () => {
  const seven = rows(...[1, 7, 3, 5, 2, 6, 4].map((n) => p(`T${n}`, 100, 100 + n)))
  it('gives the best, and the worst with the worst first', () => {
    expect(names(ranked(seven, 3).best)).toEqual(['T7', 'T6', 'T5'])
    expect(names(ranked(seven, 3).worst)).toEqual(['T1', 'T2', 'T3'])
    expect(ranked(seven, 3).total).toBe(7)
  })

  it('never puts a row in both', () => {
    expect(names(ranked(seven, 5).best)).toEqual(['T7', 'T6', 'T5', 'T4', 'T3'])
    expect(names(ranked(seven, 5).worst)).toEqual(['T1', 'T2'])
    expect(ranked(seven.slice(0, 2), 5).worst).toEqual([])
  })
})

describe('toward the base case', () => {
  it('is the move over the rise the report called for', () => {
    const [half] = rows(p('A', 100, 110, { base: 120 }))
    expect(towardBase(half)?.called).toBeCloseTo(0.2)
    expect(towardBase(half)?.part).toBeCloseTo(0.5)
  })

  it('says nothing about a report that called for no rise', () => {
    expect(towardBase(rows(p('A', 100, 90, { base: 80 }))[0])).toBeNull()
    expect(towardBase(rows(p('A', 100, 90, { base: null }))[0])).toBeNull()
    expect(towardBase(rows(p('A', null, 90))[0])).toBeNull()
  })

  it('lists the furthest first; past the base case, the bigger move', () => {
    const xs = rows(p('AWAY', 100, 90), p('HALF', 100, 110), p('THERE', 100, 121), p('FAR', 100, 140), p('NOCALL', 100, 150, { base: 90 }))
    expect(furthest(xs).map((x) => x.row.p.ticker)).toEqual(['FAR', 'THERE', 'HALF', 'AWAY'])
    expect(furthest(xs, 2)).toHaveLength(2)
  })
})

describe('the list', () => {
  it('shares one bar scale: the biggest move, and at least 8%', () => {
    expect(barScale(rows(p('A', 100, 101), p('B', 100, 98)))).toBe(0.08)
    expect(barScale(rows(p('A', 100, 101), p('B', 100, 60)))).toBeCloseTo(0.4)
    expect(barScale([])).toBe(0.08)
  })

  it('shows both ends of a long ranking, and every row in between once asked', () => {
    const ten = rows(...Array.from({ length: 10 }, (_, i) => p(`T${i}`, 100, 120 - i)))
    const ends = twoEnds(ten, 3)
    expect(names(ends.top)).toEqual(['T0', 'T1', 'T2'])
    expect(names(ends.bottom)).toEqual(['T7', 'T8', 'T9'])
    expect(ends.hidden).toBe(4)
    expect(twoEnds(ten, 5)).toEqual({ top: ten, hidden: 0, bottom: [] })
  })

  it('counts a row with no move among the hidden, and shows it with the rest', () => {
    const xs = [...rows(p('A', 100, 120), p('B', 100, 110), p('C', 100, 90)), ...rows(p('NONE', null, 100))]
    expect(twoEnds(xs, 1).hidden).toBe(2)
    expect(names(twoEnds(xs, 1).bottom)).toEqual(['C'])
    expect(names(twoEnds(xs, 2).top)).toEqual(['A', 'B', 'C', 'NONE'])
  })
})

describe('the matrix', () => {
  const lines = matrix(
    rows(
      p('A', 100, 104, { sector: 'Utilities', rating: 'Buy' }),
      p('B', 100, 100, { sector: 'Utilities', rating: 'Buy' }),
      p('C', 100, 60, { sector: 'Energy', rating: 'Sell' }),
      p('D', 100, 100.01, { sector: 'Energy' }),
      p('E', 100, 99.9, { sector: null })
    )
  )

  it('averages each sector and rating, sectors A to Z, with a gap where there is none', () => {
    expect(lines.map((l) => l.sector)).toEqual(['Energy', 'Unknown sector', 'Utilities'])
    expect(lines[2].cells[0]).toMatchObject({ count: 2, heat: 25 })
    expect(lines[2].cells[0]?.average).toBeCloseTo(0.02)
    expect(lines[2].cells[1]).toBeNull()
    expect(lines[2].average).toBeCloseTo(0.02)
  })

  it('tints from 10% to full at an 8% move, and a 0.0% not at all', () => {
    expect(lines[0].cells[2]?.heat).toBe(100)
    expect(lines[1].cells[1]?.heat).toBe(10)
    expect(lines[0].cells[1]?.heat).toBe(0)
  })
})
