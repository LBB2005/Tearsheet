import { describe, expect, test } from 'vitest'

import type { WatchPage, WatchRow } from '../../shared/protocol'
import type { LinePlan } from '../../shared/protocol'
import { WATCH_ROWS } from '../test/watch'
import { ageWords, asClause, attention, averageSince, barEnd, barSpot, byReason, flipOf, groups, inOrder, liveKey, loadKey, loadOrder, loadPick, movePct, moveTone, needsLook, nothingToQueue, readable, rowsOf, saveKey, saveOrder, savePick, takeWords, toQueue, toTake, topReason, upAndDown, watchCsv, watchCsvName } from './watch'

const { AMD, MU, LULU, TSLA } = WATCH_ROWS
const page = (rows: WatchRow[], lists: { id: number; name: string; ciks: number[] }[]): WatchPage => ({
  lists: lists.map((l, i) => ({ list_id: l.id, name: l.name, position: i, count: l.ciks.length, ciks: l.ciks })),
  rows: rows.map((r) => ({ ...r, lists: lists.filter((l) => l.ciks.includes(r.cik)).map((l) => l.id) })),
  counts: { watched: rows.length, needs_look: 0, no_report: 0 },
  as_of: '2026-11-11',
  prices_note: null
})
const P = page([AMD, MU, LULU, TSLA], [
  { id: 1, name: 'Core', ciks: [MU.cik, AMD.cik] },
  { id: 2, name: 'Chips', ciks: [MU.cik] }
])

describe('lists', () => {
  test('a list keeps its own order; smart lists pick by state', () => {
    expect(rowsOf(P, 1).map((r) => r.ticker)).toEqual(['MU', 'AMD'])
    expect(rowsOf(P, 'all').map((r) => r.ticker)).toEqual(['AMD', 'MU', 'LULU', 'TSLA'])
    expect(rowsOf(P, 'look').map((r) => r.ticker)).toEqual(['AMD', 'MU'])
    expect(rowsOf(P, 'norep').map((r) => r.ticker)).toEqual(['LULU'])
    expect(rowsOf(P, 99)).toEqual([])
  })
  test('a deleted list falls back to All watched', () => {
    expect(liveKey(P, 2)).toBe(2)
    expect(liveKey(P, 7)).toBe('all')
    expect(liveKey(P, 'look')).toBe('look')
  })
  test('All watched groups by list, a company under each of its lists, then those in no list', () => {
    expect(groups(P).map((g) => [g.name, g.rows.map((r) => r.ticker)])).toEqual([
      ['Core', ['MU', 'AMD']],
      ['Chips', ['MU']],
      ['In no list', ['LULU', 'TSLA']]
    ])
  })
})

describe('what needs a look', () => {
  test('an unseen alert or a reason the engine gives; no report and stale prices are facts, not news', () => {
    expect(needsLook(AMD)).toBe(true)
    expect(needsLook(MU)).toBe(true)
    expect(needsLook(LULU)).toBe(false)
    expect(needsLook(TSLA)).toBe(false)
    expect(needsLook({ ...TSLA, unseen: 2 })).toBe(true)
  })
  test('the strip puts unseen alerts first, each company once', () => {
    const rows = [MU, AMD, AMD]
    expect(attention(rows).map((a) => a.row.ticker)).toEqual(['AMD', 'MU'])
    expect(attention(rows)[0].reason?.text).toBe("Up 23.1% in the 4 days since the 7 Nov 2026 report, 19.8 points ahead of the S&P 500. It's rated Hold.")
  })
  test('companies with the same reason share its sentence, and those with only a new alert come last', () => {
    const open = [{ kind: 'slot_open' as const, text: 'A new report now would be an official prediction.' }]
    const looks = attention([{ ...TSLA, cik: 1, ticker: 'NEW', unseen: 1 }, { ...TSLA, cik: 2, ticker: 'GD', reasons: open }, MU, { ...TSLA, cik: 3, ticker: 'MAR', reasons: open }])
    expect(byReason(looks).map((p) => [p.text, p.looks.map((l) => l.row.ticker)])).toEqual([
      ['up 17.6% since the Nov 8 report', ['MU']],
      ['a new report now would be an official prediction', ['GD', 'MAR']],
      [null, ['NEW']]
    ])
  })
  test('the first reason shown is the most urgent kind', () => {
    const row = { ...TSLA, reasons: [{ kind: 'stale' as const, text: 'Old price.' }, { kind: 'outside' as const, text: 'Below its low.' }] }
    expect(topReason(row)?.text).toBe('Below its low.')
    expect(topReason(TSLA)).toBeNull()
  })
})

describe('moves since the report', () => {
  const at = (ticker: string, since: number | null, day = '2026-11-07'): WatchRow => ({ ...AMD, ticker, since_report: since, levels: since === null ? null : { ...AMD.levels!, report_date: day } })
  const tickers = (rows: WatchRow[]) => rows.map((r) => r.ticker)

  test('a move that shows as zero has no sign and is flat', () => {
    expect([0.0451, -0.0802, 0, -0, 0.0004, -0.0004, 0.0005].map((v) => movePct(v))).toEqual(['+4.5%', '−8.0%', '0.0%', '0.0%', '0.0%', '0.0%', '+0.1%'])
    expect([0.0451, -0.0802, 0, 0.0004, -0.0004].map((v) => moveTone(v))).toEqual(['up', 'down', 'flat', 'flat', 'flat'])
    // The colour goes by what is written: a whole percent rounds further.
    expect([movePct(-0.004, 0), moveTone(-0.004, 0), movePct(0.41, 0)]).toEqual(['0%', 'flat', '+41%'])
    expect([movePct(null), moveTone(null), movePct(undefined)]).toEqual(['—', '', '—'])
  })
  test('by move: the best first, down to the worst, and no report last', () => {
    expect(tickers(inOrder([at('A', -0.08), at('N', null), at('B', 0.045), at('C', -0.016)], 'move'))).toEqual(['B', 'C', 'A', 'N'])
  })
  test('by report: the newest first, the same day by move, and no report last', () => {
    const rows = [at('A', 0.01, '2026-11-04'), at('N', null), at('B', -0.02, '2026-11-20'), at('C', 0.03, '2026-11-20')]
    expect(tickers(inOrder(rows, 'date'))).toEqual(['C', 'B', 'A', 'N'])
    expect(tickers(rows)).toEqual(['A', 'N', 'B', 'C'])
  })
  test('the bars’ ends are the largest move as a whole percent, and never under 8%', () => {
    expect(barEnd([at('A', 0.03), at('N', null)])).toBe(0.08)
    expect(barEnd([])).toBe(0.08)
    expect(barEnd([at('A', 0.03), at('B', -0.0961)])).toBe(0.1)
    expect(barEnd([at('A', 0.11)])).toBe(0.11)
  })
  test('up and down, the biggest first each way; flat and no report on neither side', () => {
    const split = upAndDown([at('A', -0.02), at('B', 0.01), at('N', null), at('C', -0.08), at('Z', 0.0002), at('D', 0.05)])
    expect([tickers(split.up), tickers(split.down), tickers(split.flat)]).toEqual([['D', 'B'], ['C', 'A'], ['Z']])
  })
  test('how long ago a report was, by the calendar', () => {
    const now = new Date(2026, 10, 25, 0, 30)
    expect(['2026-11-25', '2026-11-24', '2026-11-04', '2026-11-26'].map((d) => ageWords(d, now))).toEqual(['today', '1 day ago', '21 days ago', 'today'])
    expect(ageWords('soon', now)).toBe('')
  })
})

describe('numbers', () => {
  test('the average move since the report leaves out companies with none', () => {
    expect(averageSince([AMD, MU, LULU])).toBeCloseTo((0.2313 + 0.1758) / 2)
    expect(averageSince([LULU])).toBeNull()
  })
  test('a row’s bar: low, base, high, now and then on one log scale inside 0–100', () => {
    const s = barSpot(AMD)!
    expect(s.bear).toBeLessThan(s.then!)
    expect(s.then!).toBeLessThan(s.now)
    expect(s.now).toBeLessThan(s.bull)
    for (const v of [s.bear, s.base, s.bull, s.now]) expect(v).toBeGreaterThanOrEqual(0)
    expect(barSpot(LULU)).toBeNull()
  })
  test('a price past the high stays on the bar', () => {
    const s = barSpot({ ...TSLA, price: 900 })!
    expect(s.now).toBeLessThanOrEqual(100)
    expect(s.now).toBeGreaterThan(s.bull)
  })
  test('the rating-change price: only one the price can reach, and what the rating would turn to', () => {
    expect(flipOf(AMD)).toEqual({ price: 297.54, above: false, to: 'Sell' })
    expect(flipOf(MU)).toEqual({ price: 2119.78, above: true, to: 'Hold' })
    expect(flipOf(TSLA)).toBeNull()
    expect(flipOf(LULU)).toBeNull()
  })
  test('every company not in the line can be queued, recent report or not', () => {
    expect(toQueue([AMD, LULU, MU, TSLA, { ...TSLA, slot_open: true }]).map((r) => r.ticker)).toEqual(['AMD', 'MU', 'TSLA'])
    expect(toQueue([{ ...LULU, queued: null }]).map((r) => r.ticker)).toEqual(['LULU'])
    expect(toQueue([LULU])).toEqual([])
  })
})

describe('nothing to queue', () => {
  const skip = (query: string, kind: string) => ({ query, reason: `${query} ${kind}`, kind })
  const plan = (skipped: object[], next_slots?: { day: string; count: number }[]) => ({ items: [], skipped, line: {}, next_slots }) as unknown as LinePlan
  const NOW = new Date('2026-11-28T12:00:00')
  const eleven = Array.from({ length: 11 }, (_, i) => skip(`T${i}`, 'up_to_date'))
  test('says every company is up to date, and when the next slot opens', () => {
    expect(nothingToQueue(plan(eleven, [{ day: '2026-12-09', count: 3 }]), 11, NOW)).toBe('All 11 are up to date. The next 3 official slots open Dec 9.')
    expect(nothingToQueue(plan(eleven, [{ day: '2026-12-09', count: 1 }]), 11, NOW)).toBe('All 11 are up to date. The next official slot opens Dec 9.')
  })
  test('ends after "up to date." without a slot', () => {
    expect(nothingToQueue(plan(eleven), 11, NOW)).toBe('All 11 are up to date.')
  })
  test('one company is named', () => {
    expect(nothingToQueue(plan([skip('AAPL', 'up_to_date')], [{ day: '2026-12-09', count: 1 }]), 1, NOW)).toBe('AAPL is up to date. The next official slot opens Dec 9.')
    expect(nothingToQueue(plan([], undefined), 1, NOW)).toBe('Nothing to queue.')
  })
  test('says what happened when not all were up to date', () => {
    const text = nothingToQueue(plan([skip('A', 'up_to_date'), skip('B', 'unchecked'), skip('C', 'in_line')], [{ day: '2026-12-09', count: 1 }]), 3, NOW)
    expect(text).toBe('1 company couldn’t be checked. 1 company is up to date. 1 company is already in the line. The next official slot opens Dec 9.')
    expect(text).not.toMatch(/^All/)
  })
})

describe('kept choices', () => {
  const store = () => {
    const m = new Map<string, string>()
    return { getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, v: string) => void m.set(k, v) }
  }
  test('the list and the company come back; anything else is All watched and nothing', () => {
    const s = store()
    saveKey(3, s)
    savePick(2488, s)
    expect(loadKey(s)).toBe(3)
    expect(loadPick(s)).toBe(2488)
    saveKey('norep', s)
    expect(loadKey(s)).toBe('norep')
    s.setItem('watch.list', 'nonsense')
    expect(loadKey(s)).toBe('all')
    expect(loadKey(null)).toBe('all')
    expect(loadPick(store())).toBeNull()
  })
  test('the order comes back; anything else is by move', () => {
    const s = store()
    expect(loadOrder(s)).toBe('move')
    saveOrder('date', s)
    expect(loadOrder(s)).toBe('date')
    s.setItem('watch.order', 'nonsense')
    expect(loadOrder(s)).toBe('move')
    expect(loadOrder(null)).toBe('move')
  })
  test('storage that throws is ignored', () => {
    const bad = { getItem: () => { throw new Error('no') }, setItem: () => { throw new Error('no') } }
    expect(loadKey(bad)).toBe('all')
    expect(loadOrder(bad)).toBe('move')
    expect(() => saveKey(1, bad)).not.toThrow()
    expect(() => saveOrder('date', bad)).not.toThrow()
  })
})

describe('the CSV', () => {
  test('one row per company with its lists, numbers and note, safe in a spreadsheet', () => {
    const text = watchCsv([{ ...P.rows[0], note: '=SUM(A1), "really"' }, P.rows[2]], P.lists)
    const lines = text.trim().split('\n')
    expect(lines[0]).toBe('Ticker,Company,Lists,Price,Price date,Rating,Low,Base,High,Since report %,To base %,Report date,Note')
    expect(lines[1]).toBe('AMD,Advanced Micro Devices,Core,552.90,2026-11-11,Hold,176.03,394.02,881.94,23.1,-28.7,2026-11-07,"\'=SUM(A1), ""really"""')
    expect(lines[2]).toBe('LULU,Lululemon Athletica,,107.45,2026-11-11,,,,,,,,')
  })
  test('the file name says the list and the day', () => {
    expect(watchCsvName('Chips & hardware', new Date('2026-11-12T12:00:00'))).toBe('Tearsheet Chips  hardware 12 Nov 2026.csv')
    expect(watchCsvName('***', new Date('2026-11-12T12:00:00'))).toBe('Tearsheet Watchlist 12 Nov 2026.csv')
  })
})

describe('the engine’s sentences', () => {
  test('dates read as the app writes them', () => {
    const now = new Date('2026-11-12T12:00:00')
    expect(readable('Up 23.1% since the 7 Nov 2026 report.', now)).toBe('Up 23.1% since the Nov 7 report.')
    expect(readable('Its last one was made on 20 Oct 2025.', now)).toBe('Its last one was made on Oct 20, 2025.')
    expect(readable('No report yet.', now)).toBe('No report yet.')
  })
  test('after a ticker: the first sentence, without its second comparison or its full stop', () => {
    expect(asClause('Closed at $82.95, below the bear case of $98.45 and 31.2% below the base case of $120.57.')).toBe('closed at $82.95, below the bear case of $98.45')
    expect(asClause('Closed at $10.00, at its buy trigger of $10.00. Holding the score and peers fixed, it would be rated Buy.')).toBe('closed at $10.00, at its buy trigger of $10.00')
    expect(asClause('Up 12.0% since the Nov 4 report.')).toBe('up 12.0% since the Nov 4 report')
  })
})

describe('Write takes', () => {
  const NOW = new Date('2026-11-18T09:00:00Z')
  const { AMD, MU, LULU, TSLA } = WATCH_ROWS

  test('takes the companies with a report and no take from the last 7 days, once each', () => {
    const recent = { ...MU, take_at: '2026-11-15T10:00:00+00:00' }
    const old = { ...TSLA, take_at: '2026-11-10T10:00:00+00:00' }
    const queued = { ...AMD, cik: 9, take_queued: 'waiting' as const }
    expect(toTake([AMD, recent, LULU, old, AMD, queued], NOW).map((r) => r.ticker)).toEqual(['AMD', 'TSLA'])
  })

  test('a row’s line about its take: its day, or its place in the line', () => {
    const late = new Date(2026, 10, 17, 23, 30)
    expect(takeWords({ ...AMD, take_at: late.toISOString() }, late)).toBe('Take Nov 17')
    expect(takeWords({ ...AMD, take_at: late.toISOString(), take_queued: 'waiting' }, late)).toBe('Take waiting')
    expect(takeWords({ ...AMD, take_queued: 'writing' }, late)).toBe('Writing a take')
    expect(takeWords(AMD, late)).toBeNull()
  })
})
