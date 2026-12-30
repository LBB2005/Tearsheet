import { describe, expect, it } from 'vitest'

import type { Tally } from '../../shared/protocol'
import { REPORT_STEPS } from '../../shared/steps'
import { GROUP_COMPANIES, LINE_GROUPS } from '../test/bridge'
import { boxScene, caption, listScene, membersOf, runScene, type Scene } from './globeScene'
import { freshNotes, type RunState } from './run'

const at = (steps: number, over: Partial<RunState> = {}, tally: Tally | null = null): RunState => ({
  runId: 'r',
  ticker: 'JPM',
  name: 'JPMorgan Chase',
  ...freshNotes(0),
  steps: Object.fromEntries(REPORT_STEPS.slice(0, steps).map((s) => [s, 'done'])),
  reportId: null,
  failure: null,
  tally,
  ...over
})

describe('the lists', () => {
  it('light the companies each quick add stands for', () => {
    expect(membersOf(LINE_GROUPS, { group: 'watchlist' })).toEqual(['NVDA', 'JPM'])
    expect(membersOf(LINE_GROUPS, { group: 'peers' })).toEqual(['NVDA', 'AVGO'])
    expect(membersOf(LINE_GROUPS, { group: 'out_of_date' })).toEqual(['MSFT'])
    expect(membersOf(LINE_GROUPS, { group: 'rest' })).toHaveLength(6)
    expect(membersOf(LINE_GROUPS, { group: 'all' })).toHaveLength(8)
    expect(listScene(LINE_GROUPS, { group: 'sector', sector: 'Energy' })).toEqual({ kind: 'some', tickers: ['XOM', 'CVX'], sector: 'Energy' })
    expect(listScene(null, { group: 'all' })).toEqual({ kind: 'rest' })
    expect(membersOf(LINE_GROUPS, {})).toEqual([])
  })

  it('show one company up close and several raised', () => {
    expect(boxScene([])).toEqual({ kind: 'rest' })
    expect(boxScene(['JPM'])).toEqual({ kind: 'one', ticker: 'JPM' })
    expect(boxScene(['JPM', 'BAC'], 'Financials')).toEqual({ kind: 'some', tickers: ['JPM', 'BAC'], sector: 'Financials' })
  })
})

describe('a run', () => {
  it('shows only what the engine has counted', () => {
    expect(runScene(at(0, { ticker: null }), false)).toEqual({ kind: 'rest' })
    expect(runScene(at(1), false)).toMatchObject({ kind: 'run', stage: 0, part: 0, of: 5 })
    expect(runScene(at(1, {}, { prices: true, facts: 12, filings: null }), false)).toMatchObject({ stage: 0, part: 2 })
    expect(runScene(at(5), false)).toMatchObject({ stage: 1, part: 5, of: 5 })
    expect(runScene(at(9), false)).toMatchObject({ stage: 2, part: 0, of: 0 })
    expect(runScene(at(9, {}, { reads_done: 3, reads_total: 9 }), false)).toMatchObject({ stage: 2, part: 3, of: 9 })
    expect(runScene(at(10, {}, { sections_done: 2, sections_total: 7 }), false)).toMatchObject({ stage: 3, part: 2, of: 7 })
    expect(runScene(at(12, {}, { checks_total: 7 }), false)).toMatchObject({ stage: 4, part: 0, of: 7 })
  })

  it('spells the rating once it is written, or stays on the company without one', () => {
    expect(runScene(at(14, { reportId: 'x' }, { rating: 'Hold' }), true)).toEqual({ kind: 'done', ticker: 'JPM', rating: 'Hold' })
    expect(runScene(at(14, { reportId: 'x' }), true)).toEqual({ kind: 'one', ticker: 'JPM' })
  })

  it('says how it stopped', () => {
    expect(runScene(at(10, { failure: { message: '', code: 'USAGE_LIMIT', step: 'narrate' } }), false)).toMatchObject({ stage: 3, stopped: 'hold' })
    expect(runScene(at(1, { failure: { message: '', code: 'NETWORK', step: 'fetch' } }), false)).toMatchObject({ stage: 0, stopped: 'bad' })
  })
})

describe('the words under the globe', () => {
  const said = (scene: Scene, reports = 2) => caption(scene, GROUP_COMPANIES, reports)
  const run = (stage: number, part: number, of: number): Scene => ({ kind: 'run', ticker: 'JPM', stage, part, of, stopped: 'no' })

  it('say how much of the S&P 500 it is', () => {
    expect(said({ kind: 'rest' })).toEqual({ text: '2 of 8 have a report', share: 0.25 })
    expect(said({ kind: 'rest' }, 0)).toEqual({ text: '8 companies', share: 0 })
    expect(caption({ kind: 'rest' }, [], 0)).toEqual({ text: '0 companies', share: 0 })
    expect(said({ kind: 'some', tickers: ['JPM', 'BAC'] })).toEqual({ text: '2 of 8 companies', share: 0.25 })
    expect(said({ kind: 'sectors', on: 'Information Technology' })).toEqual({ text: '4 of 8 companies', share: 0.5 })
    expect(said({ kind: 'sectors', on: null }).text).toBe('2 of 8 have a report')
    expect(said({ kind: 'found', ticker: 'JPM', among: [] })).toEqual({ text: 'Financials', share: 0.125 })
    expect(said({ kind: 'found', ticker: 'ZZ', among: [] }).text).toBe('')
    expect(said({ kind: 'none' }).text).toBe('No match')
  })

  it('count what a run has done, in the run’s own words', () => {
    expect(said(run(0, 2, 5)).text).toBe('')
    expect(said(run(2, 0, 0)).text).toBe('')
    expect(said(run(2, 3, 9)).text).toBe('3 of 9 AI reads done')
    expect(said(run(2, 1, 1)).text).toBe('1 of 1 AI read done')
    expect(said(run(3, 2, 7)).text).toBe('2 of 7 sections written')
    expect(said(run(4, 2, 7)).text).toBe('2 of 7 sections checked')
    expect(said({ kind: 'one', ticker: 'JPM' }).text).toBe('')
    expect(said({ kind: 'done', ticker: 'JPM', rating: 'Buy' }).text).toBe('')
  })
})
