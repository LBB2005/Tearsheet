// When a line starts (home/when.ts): tonight at 11:00 pm, past 11 at night, the usage reset that may
// not be known, the finish time, and what a company added to a line under way does.

import { describe, expect, it } from 'vitest'

import type { LineItem, LineState } from '../../shared/protocol'
import { joins, joinsText, tonight, whenChoices, whenText } from './when'

const at = (h: number, m = 0, day = 15) => new Date(2026, 11, day, h, m)
const item = (ticker: string): LineItem => ({ ticker, name: ticker, official: true })
const state = (over: Partial<LineState> = {}): LineState => ({ waiting: [], writing: null, finished: [], paused: null, typical: null, ...over })
const paused = (code: string, wait_until: string | null = null): LineState => state({ waiting: [item('O')], paused: { code, message: 'x', wait_until } })

describe('tonight', () => {
  it('is 11:00 pm today, and tomorrow once that has passed', () => {
    expect(tonight(at(9))).toEqual({ at: at(23), tomorrow: false })
    expect(tonight(at(22, 59))).toEqual({ at: at(23), tomorrow: false })
    expect(tonight(at(23))).toEqual({ at: at(23, 0, 16), tomorrow: true })
    expect(tonight(at(23, 40))).toEqual({ at: at(23, 0, 16), tomorrow: true })
  })
})

describe('the choices', () => {
  it('are now, tonight and the usage reset, with the time each starts', () => {
    const resets = at(14, 2).toISOString()
    expect(whenChoices(resets, at(12)).map((c) => [c.key, c.label, c.at, c.off])).toEqual([
      ['now', 'Start now', null, null],
      ['tonight', 'Tonight', at(23).toISOString(), null],
      ['resets', 'When usage resets', resets, null]
    ])
    expect(whenChoices(null, at(23, 5))[1]).toMatchObject({ label: 'Tomorrow night', at: at(23, 0, 16).toISOString() })
  })

  it('leave the reset out of reach when it isn’t known or has passed, and say why', () => {
    for (const resets of [null, undefined, at(11).toISOString()]) {
      expect(whenChoices(resets, at(12))[2]).toEqual({ key: 'resets', label: 'When usage resets', at: null, off: 'Your usage reset time isn’t known until a report has run.' })
    }
  })

  it('say when the reports are done, or how long a very long line takes', () => {
    const [now, night] = whenChoices(null, at(12))
    expect(whenText(now, 480, at(12))).toBe('Starts now, done about 12:08 pm.')
    expect(whenText(night, 480, at(12))).toBe('Starts at 11:00 pm, done about 11:08 pm.')
    expect(whenText(night, 2 * 3600, at(12))).toBe('Starts at 11:00 pm, done about 1:00 am tomorrow.')
    expect(whenText(night, 14 * 3600, at(12))).toBe('Starts at 11:00 pm, takes about 14 hours.')
    expect(whenText(whenChoices(null, at(23, 30))[1], 480, at(23, 30))).toBe('Starts at 11:00 pm tomorrow, done about 11:08 pm tomorrow.')
  })
})

describe('companies added to a line', () => {
  it('start their own, wait their turn, start at the set time, or wait for a paused one', () => {
    expect(joins(null, false)).toBe('fresh')
    expect(joins(state({ finished: [item('A')] }), false)).toBe('fresh')
    expect(joins(paused('REOPENED'), false)).toBe('fresh')
    expect(joins(state(), true)).toBe('going')
    expect(joins(state({ waiting: [item('O')] }), false)).toBe('going')
    expect(joins(paused('SCHEDULED', at(23).toISOString()), false)).toBe('scheduled')
    expect(joins(paused('AUTH_EXPIRED'), false)).toBe('paused')
  })

  it('are told which', () => {
    expect(joinsText('going', null, 1)).toBe('It starts once the reports before it are done.')
    expect(joinsText('going', null, 3)).toBe('They start once the reports before them are done.')
    expect(joinsText('paused', null, 1)).toBe('The line is paused. It starts once it carries on.')
    expect(joinsText('paused', null, 2)).toBe('The line is paused. They start once it carries on.')
    expect(joinsText('scheduled', paused('SCHEDULED', at(23).toISOString()), 2, at(12))).toBe('They join the line that starts at 11:00 pm.')
  })
})
