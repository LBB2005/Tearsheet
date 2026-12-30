import { describe, expect, test } from 'vitest'

import { answer, block, line, message, source } from '../test/ask'
import { applyAskNote, doneWords, failTurn, savedTurn, startTurn, took, type Turn } from './turns'

const start = () => startTurn('q1', 'Should I buy Apple?', { question: 'Should I buy Apple?', mode: 'fast' }, null, 1000)
const note = (turn: Turn, method: string, params: Record<string, unknown>, at = 2000) => applyAskNote(turn, { method, params }, at)

describe('the notes of an answer under way', () => {
  test('each step ends the one before it, and a repeated step only changes its words', () => {
    let t = note(start(), 'ask_step', { step: 'understand', text: 'x' }, 1500)
    expect(t.steps).toHaveLength(1)
    t = note(t, 'ask_step', { step: 'download', text: 'Checking Apple at SEC' }, 3000)
    t = note(t, 'ask_step', { step: 'download', text: 'Checking Tesla at SEC' }, 4000)
    expect(t.steps.map((s) => [s.name, s.at, s.end])).toEqual([
      ['understand', 1000, 3000],
      ['download', 3000, null]
    ])
    expect(t.steps[1].words).toBe('Checking Tesla at SEC…')
    expect(doneWords(t.steps[1])).toBe('Checked SEC for new filings')
  })

  test('lines land by number, with their sources and block', () => {
    let t = note(start(), 'ask_line', { line: line(2, { sources: ['s1'] }), sources: [source()], block: null })
    t = note(t, 'ask_line', { line: line(1, { kind: 'show', block: 'b1' }), sources: [], block: block() })
    expect(t.lines.map((l) => l?.n)).toEqual([1, 2])
    expect(Object.keys(t.sources)).toEqual(['s1'])
    expect(Object.keys(t.blocks)).toEqual(['b1'])
  })

  test('a struck line keeps its place without its words, and a corrected one takes it', () => {
    let t = note(start(), 'ask_line', { line: line(1, { text: 'Wrong.' }), sources: [], block: null })
    t = note(t, 'ask_struck', { n: 1, reason: 'number' })
    expect(t.lines[0]).toMatchObject({ kind: 'gap', text: '' })
    t = note(t, 'ask_line', { line: line(1, { text: 'Right.' }), sources: [], block: null })
    expect(t.lines[0]).toMatchObject({ kind: 'fact', text: 'Right.' })
    expect(note(t, 'ask_cleared', {}).lines).toEqual([])
  })

  test('the end puts the finished answer in place of what was shown, and says how long it took', () => {
    const t = note(start(), 'ask_done', { status: 'done', message: null, answer: answer({ lines: [line(1, { text: 'Final.' })] }) }, 9400)
    expect(t).toMatchObject({ running: false, secs: 8, error: null })
    expect(t.lines[0]?.text).toBe('Final.')
  })

  test('an answer that failed says why', () => {
    const t = note(start(), 'ask_done', { status: 'failed', message: 'The plan’s limit was reached.', answer: answer({ lines: [] }) })
    expect(t).toMatchObject({ running: false, error: 'The plan’s limit was reached.' })
    expect(failTurn(start(), 'No engine.')).toMatchObject({ running: false, error: 'No engine.' })
  })
})

describe('a saved question', () => {
  test('a ready-made one can be asked again the same way', () => {
    const t = savedTurn(message({ question: 'Compare: AAPL, MSFT: margins', skill: 'compare', subject: 'margins', companies: [1, 2], mode: 'depth' }), 'c1', 0)
    expect(t.shown).toBe('Compare: AAPL, MSFT: margins')
    expect(t.asked).toEqual({ question: 'margins', mode: 'depth', skill: 'compare', ciks: [1, 2] })
  })

  test('one with no answer is running only while the engine says so', () => {
    expect(savedTurn(message({ status: 'running', answer: null }), 'c1', 0).running).toBe(true)
    expect(savedTurn(message({ status: 'stopped', answer: null }), 'c1', 0)).toMatchObject({ running: false, steps: [] })
  })
})

test('a time reads in seconds, then minutes', () => {
  expect([400, 8000, 65000].map(took)).toEqual(['', '8s', '1m 5s'])
})
