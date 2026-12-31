import { describe, expect, test } from 'vitest'

import { block, line, source } from '../test/ask'
import { cellTone, colourOf, dateText, figure, labelText, lineChart, partsOf, rangeScale, richParts, say, sourceName, spread } from './reading'

const lines = (unit: 'price' | 'percent', ...series: [string, [string, number][]][]) =>
  block({ kind: 'line', unit, series: series.map(([ticker, points]) => ({ name: ticker, ticker, points })) as never })

describe('the words', () => {
  test('a minus sign is a true minus, and a range or a hyphen is left alone', () => {
    expect(say('Down -4.1% and (-$3.20), 10-15%, year-end')).toBe('Down −4.1% and (−$3.20), 10-15%, year-end')
  })

  test('only two stars make bold; markup stays as text', () => {
    expect(richParts('**Buy** <b>x</b> ** y')).toEqual([
      { text: 'Buy', bold: true },
      { text: ' <b>x</b> ** y', bold: false }
    ])
  })

  test('a label ends as a sentence, once', () => {
    expect([labelText('Why'), labelText('Why?')]).toEqual(['Why.', 'Why?'])
  })

  test('a source is named by what it is and its date', () => {
    expect(sourceName(source())).toMatch(/^10-K, Oct 31\b/)
    expect(sourceName(source({ kind: 'report', date: '2026-11-05' }))).toMatch(/^Report, Nov 5\b/)
    expect(sourceName(source({ kind: 'figures', title: 'Prices', date: null } as never))).toBe('Saved figures')
  })
})

describe('the parts of an answer', () => {
  test('points in a row are one list, general lines one note, and a block with nothing to draw is left out', () => {
    const parts = partsOf(
      [
        line(1, { style: 'lead' }),
        line(2, { style: 'point' }),
        line(3, { kind: 'gap', style: 'point' }),
        undefined,
        line(5, { kind: 'show', block: 'b1' }),
        line(6, { kind: 'show', block: 'gone' }),
        line(7, { kind: 'general' }),
        line(8, { kind: 'general' }),
        line(9, { kind: 'head', text: 'Risks' })
      ],
      { b1: block() }
    )
    expect(parts.map((p) => p.kind)).toEqual(['para', 'list', 'block', 'general', 'head'])
    expect(parts[1]).toMatchObject({ lines: [{ n: 2 }, { n: 3 }] })
  })

  test('a company keeps its colour across charts, and a seventh has none', () => {
    const day: [string, number][] = [['2026-01-02', 1]]
    const colour = colourOf([lines('price', ['A', day], ['B', day]), lines('price', ['B', day], ['C', day], ['D', day], ['E', day], ['F', day], ['G', day])])
    expect([colour('A'), colour('B'), colour('F'), colour('G'), colour('Z')]).toEqual(['var(--c1)', 'var(--c2)', 'var(--c6)', null, null])
  })
})

describe('the figures', () => {
  test('read by their unit', () => {
    expect([figure('price', 1234.5), figure('percent', 0.1234, true), figure('percent', -0.02), figure('percent', 0.0001), figure('amount', -2.5e9), figure('ratio', 31.256)]).toEqual(['$1,234.50', '+12.3%', '−2.0%', '0%', '−$2.5B', '31.26'])
  })

  test('a cell says whether it rose, fell, is a rating or is missing', () => {
    expect(['+3.0%', '-3.0%', '−3.0%', 'Buy', 'Not available', '$12.00', '10-15%'].map(cellTone)).toEqual(['rose', 'fell', 'fell', 'rating', 'none', null, null])
  })
})

describe('the line chart', () => {
  const two = lines('percent', ['A', [['2026-01-02', 0], ['2026-02-02', 0.1], ['2026-03-02', 0.2]]], ['B', [['2026-01-02', 0], ['2026-03-02', 0.199]]])

  test('is drawn at its width, with zero on the scale and at most seven steps', () => {
    const c = lineChart(two, 740)!
    expect(c.width).toBe(740)
    expect(c.ticks.length).toBeLessThanOrEqual(7)
    expect(c.ticks.find((t) => t.zero)?.text).toBe('0%')
    for (const l of c.lines) for (const [, x, y] of l.path.matchAll(/([\d.]+) ([\d.]+)/g)) expect(Number(x) >= c.left && Number(x) <= c.right + 0.1 && Number(y) >= c.top - 0.1 && Number(y) <= c.bottom + 0.1).toBe(true)
  })

  test('names at the end stay clear of each other and inside the drawing', () => {
    const many = lines('price', ...(['A', 'B', 'C', 'D', 'E', 'F'].map((t, i) => [t, [['2026-01-02', 10], ['2026-03-02', i / 100]]]) as [string, [string, number][]][]))
    const ys = lineChart(many, 740)!.lines.map((l) => l.y).sort((a, b) => a - b)
    for (let i = 1; i < ys.length; i++) expect(ys[i] - ys[i - 1]).toBeGreaterThanOrEqual(16.9)
    expect(ys.at(-1)).toBeLessThanOrEqual(lineChart(many, 740)!.bottom)
  })

  test('the pointer finds the nearest day', () => {
    const c = lineChart(two, 740)!
    expect([c.dayAt(0), c.dayAt(c.x('2026-02-02') + 3), c.dayAt(9999)]).toEqual(['2026-01-02', '2026-02-02', '2026-03-02'])
  })

  test('one price, a flat price and no prices all draw without a broken number', () => {
    for (const b of [lines('price', ['A', [['2026-01-02', 5]]]), lines('price', ['A', [['2026-01-02', 5], ['2026-01-05', 5]]]), lines('percent', ['A', [['2026-01-02', 0]]])]) expect(JSON.stringify(lineChart(b, 740))).not.toMatch(/NaN|null|Infinity/)
    expect(lineChart(lines('price', ['A', []]), 740)).toBeNull()
  })
})

test('ranges share one scale, with today’s price on it even when every range is above it', () => {
  const b = block({ kind: 'ranges', ranges: [{ ticker: 'A', name: 'A', low: 110, middle: 120, high: 150, price: 100 }] as never })
  expect(rangeScale(b)).toMatchObject({ now: 0, rows: [{ high: 100 }] })
})

test('three prices under a range never touch or leave it', () => {
  const [a, m, z] = spread([48, 50, 52], [60, 60, 60], 300)
  expect(a).toBeGreaterThanOrEqual(0)
  expect(m - (a + 60)).toBeGreaterThanOrEqual(8)
  expect(z - (m + 60)).toBeGreaterThanOrEqual(8)
  expect(z + 60).toBeLessThanOrEqual(300)
})

describe('dates', () => {
  // The app's other pages leave this year out; an answer can be about any year, so it never does.
  test('every date in an answer has its year, this year’s too', () => {
    const year = new Date().getFullYear()
    expect(say(`Filed 3 Nov ${year}, for the year ended 26 Sep ${year - 1}.`)).toBe(`Filed Nov 3, ${year}, for the year ended Sep 26, ${year - 1}.`)
    expect(sourceName(source({ kind: 'report', date: `${year}-11-05` }))).toBe(`Report, Nov 5, ${year}`)
    expect(dateText(`${year}-01-02`)).toBe(`Jan 2, ${year}`)
    expect(dateText('soon')).toBe('soon')
  })
})
