// The list being put together on the New report page (home/compose.ts): parts with a plan each read
// as one, with every company once, what was left out, and how each is sent.

import { describe, expect, it } from 'vitest'

import type { LineItem, LinePlan, LineSkip, LineState } from '../../shared/protocol'
import { canWriteAnyway, composed, partExisting, type Part } from './compose'
import type { Existing } from './line'

const LINE: LineState = { waiting: [], writing: null, finished: [], paused: null, typical: null }
const item = (ticker: string, over: Partial<LineItem> = {}): LineItem => ({ ticker, name: `${ticker} Inc.`, official: true, ...over })
const skip = (query: string, reason: string, kind: LineSkip['kind']): LineSkip => ({ query, reason, kind })
const recent = (ticker: string) => skip(ticker, `${ticker} has a report from Nov 2.`, 'recent')
const plan = (items: LineItem[], skipped: LineSkip[] = [], next_slots: LinePlan['next_slots'] = []): LinePlan => ({ items, skipped, line: LINE, next_slots })
let ids = 0
const part = (over: Partial<Part>): Part => ({ id: ++ids, ask: {}, plan: null, ...over })
const typed = (queries: string[], answer: LinePlan | null, over: Partial<Part> = {}) => part({ ask: { queries }, plan: answer, ...over })
const read = (parts: Part[], removed: string[] = [], existing: Existing = 'update') => composed(parts, new Set(removed), existing, LINE)
const chips = (parts: Part[], removed?: string[]) => read(parts, removed).tokens.map((t) => [t.ticker, t.name, t.state])

describe('the chips', () => {
  it('keep the order the companies were typed in, with the ones left out in their place', () => {
    const one = typed(['nvda', 'zz', 'jpm', 'o'], plan([item('NVDA'), item('O')], [recent('JPM'), skip('zz', "No S&P 500 company matches 'zz'.", 'unknown')]))
    expect(chips([one])).toEqual([
      ['NVDA', 'NVDA Inc.', 'in'],
      ['zz', 'Not found', 'missing'],
      ['JPM', 'Has a report', 'out'],
      ['O', 'O Inc.', 'in']
    ])
    expect(chips([typed(['united'], plan([], [skip('united', "More than one company matches 'united'. Did you mean A or B?", 'unknown')]))])).toEqual([['united', 'More than one match', 'missing']])
  })

  it('show a company typed by name under its ticker, and the words themselves while it is checked', () => {
    expect(chips([typed(['nvidia'], null)])).toEqual([['nvidia', 'Checking…', 'checking']])
    expect(chips([typed(['nvidia'], plan([item('NVDA')]))])).toEqual([['NVDA', 'NVDA Inc.', 'in']])
    expect(chips([part({ ask: { group: 'sector', sector: 'Energy' } }), part({ ask: { group: 'watchlist' } })])).toEqual([
      ['Energy', 'Checking…', 'checking'],
      ['Your watchlist', 'Checking…', 'checking']
    ])
  })

  it('keep their key from being checked to the answer, so a chip doesn’t come in twice', () => {
    const asking = typed(['nvda', 'o'], null)
    const before = read([asking]).tokens.map((t) => t.key)
    expect(read([{ ...asking, plan: plan([item('NVDA'), item('O')]) }]).tokens.map((t) => t.key)).toEqual(before)
  })

  it('hold every company once, and not one taken out', () => {
    const parts = [typed(['nvda'], plan([item('NVDA')])), part({ ask: { group: 'all' }, plan: plan([item('AAPL'), item('NVDA'), item('O')], [recent('JPM')]) })]
    expect(chips(parts).map(([t]) => t)).toEqual(['NVDA', 'AAPL', 'O', 'JPM'])
    expect(chips(parts, ['NVDA', 'JPM']).map(([t]) => t)).toEqual(['AAPL', 'O'])
    // Taken out by what was typed, too.
    expect(chips([typed(['zz'], plan([], [skip('zz', "No S&P 500 company matches 'zz'.", 'unknown')]))], ['ZZ'])).toEqual([])
    expect(read([typed(['o', 'o'], plan([item('O')], [skip('o', 'O is listed twice.', 'twice')]))]).plan.skipped).toEqual([])
  })
})

describe('the plan', () => {
  it('adds up the parts, and their official slots by day', () => {
    const all = read([
      typed(['nvda'], plan([item('NVDA')], [], [{ day: '2026-12-09', count: 1 }])),
      typed(['o', 'jpm'], plan([item('O')], [recent('JPM')], [{ day: '2026-12-08', count: 2 }, { day: '2026-12-09', count: 3 }]))
    ])
    expect(all.plan.items.map((i) => i.ticker)).toEqual(['NVDA', 'O'])
    expect(all.plan.skipped.map((s) => s.query)).toEqual(['JPM'])
    expect(all.plan.next_slots).toEqual([
      { day: '2026-12-08', count: 2 },
      { day: '2026-12-09', count: 4 }
    ])
  })

  it('sends each company as it was planned: Out of date only updates, and Write it anyway is whole', () => {
    const anyway = typed(['JPM'], plan([item('JPM')]), { full: true })
    const outOfDate = part({ ask: { group: 'out_of_date' }, plan: plan([item('MSFT', { kind: 'update' })]) })
    const first = typed(['nvda', 'jpm'], plan([item('NVDA')], [recent('JPM')]))
    const all = read([first, anyway, outOfDate], [], 'leave')
    expect(all.batches).toEqual([
      { tickers: ['NVDA'], existing: 'leave' },
      { tickers: ['JPM'], existing: 'full' },
      { tickers: ['MSFT'], existing: 'update' }
    ])
    expect(all.plan.skipped).toEqual([])
    expect(partExisting(anyway, 'update')).toBe('full')
    expect(partExisting(outOfDate, 'full')).toBe('update')
  })

  it('takes a company off the left-out list as soon as Write it anyway is asked', () => {
    const all = read([typed(['jpm', 'o'], plan([item('O')], [recent('JPM')])), typed(['JPM'], null, { full: true })])
    expect(all.plan.skipped).toEqual([])
    expect(all.tokens.map((t) => [t.ticker, t.state])).toEqual([
      ['O', 'in'],
      ['JPM', 'checking']
    ])
  })

  it('offers the choice only when a company has a report, or the choice was already changed', () => {
    const fresh = typed(['nvda'], plan([item('NVDA')]))
    expect(read([fresh]).choice).toBe(false)
    expect(read([fresh], [], 'full').choice).toBe(true)
    expect(read([typed(['jpm'], plan([item('JPM', { kind: 'update' })]))]).choice).toBe(true)
    expect(read([typed(['jpm'], plan([], [recent('JPM')]))]).choice).toBe(true)
    expect(read([part({ ask: { group: 'out_of_date' }, plan: plan([item('JPM', { kind: 'update' })]) })]).choice).toBe(false)
  })
})

describe('Write it anyway', () => {
  it('is for a company with a report, not one that isn’t found or is in the line', () => {
    expect((['recent', 'has_report', 'up_to_date', 'unknown', 'in_line', 'unchecked'] as const).map((kind) => canWriteAnyway(skip('JPM', 'x', kind)))).toEqual([true, true, true, false, false, false])
  })
})
