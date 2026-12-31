import { describe, expect, it } from 'vitest'

import { USUAL } from '../../shared/pace'
import type { LineItem, LinePlan, LineState } from '../../shared/protocol'
import {
  aboutLong,
  callsPerReportOf,
  checkingText,
  clockTime,
  doneCount,
  inLine,
  isList,
  joinNames,
  lineGoing,
  linePlace,
  lineProgress,
  lineTime,
  newlyUnstarted,
  officialCount,
  officialNote,
  officialWarning,
  outcomeText,
  pastedList,
  perReportOf,
  planCost,
  planSummary,
  safetyPause,
  safetyPauseText,
  SECONDS_PER_CALL,
  severalMatch,
  skipGroups,
  skipReason,
  skipTicker,
  someNames,
  splitQueries,
  UPDATE_CODE_SECONDS,
  updateSeconds,
  usualReport,
  waitsByItself,
  waitsForCheck,
  waitText,
  writesAgain
} from './line'

const item = (ticker: string, over: Partial<LineItem> = {}): LineItem => ({ ticker, name: ticker, official: true, run_id: null, outcome: null, report_id: null, code: null, message: null, ...over })
const state = (over: Partial<LineState> = {}): LineState => ({ waiting: [], writing: null, finished: [], paused: null, typical: null, ...over })

describe('a typed list', () => {
  it('is any text with a comma, semicolon or new line, and names keep their spaces', () => {
    expect(isList('JPM')).toBe(false)
    expect(isList('Bank of America')).toBe(false)
    expect(isList('JPM, O')).toBe(true)
    expect(isList('JPM,')).toBe(true)
    expect(splitQueries(' JPM, Bank of America ;O\nXOM,, ')).toEqual(['JPM', 'Bank of America', 'O', 'XOM'])
  })

  it('takes tickers in capitals with spaces between them, and pasted columns', () => {
    expect(isList('AAPL MSFT NVDA')).toBe(true)
    expect(isList('BRK.B  JPM')).toBe(true)
    expect(isList('Ford Motor')).toBe(false)
    expect(isList('aapl msft')).toBe(false)
    expect(isList('AAPL\tMSFT')).toBe(true)
    expect(splitQueries('AAPL MSFT, Bank of America, BRK.B JPM')).toEqual(['AAPL', 'MSFT', 'Bank of America', 'BRK.B', 'JPM'])
    expect(pastedList('AAPL\r\nMSFT\n\n NVDA \tJPM\n')).toBe('AAPL, MSFT, NVDA, JPM')
  })
})

describe('a big line', () => {
  const typical = { seconds: 240, ai_calls: 34, runs: 20 }

  it('takes one report’s time and AI calls from Liam’s own runs, or the usual ones', () => {
    expect(perReportOf(state({ typical }))).toBe(240)
    expect(perReportOf(state(), 300)).toBe(300)
    expect(perReportOf(null, 300)).toBe(300)
    expect(callsPerReportOf(state({ typical }))).toBe(34)
    expect(callsPerReportOf(null)).toBe(35)
  })

  it('says how far it has got and about how long is left', () => {
    const big = state({ finished: Array.from({ length: 37 }, (_, i) => item(`D${i}`)), writing: item('W'), waiting: Array.from({ length: 174 }, (_, i) => item(`T${i}`)) })
    expect(lineProgress(big, 240)).toBe('37 of 212 done, about 12 hours left')
    expect(lineProgress(state({ finished: [item('A'), item('B')] }), 240)).toBe('2 of 2 done')
  })

  it('times each update waiting by its own calls, not as a full report', () => {
    // 312 updates waiting, at 75 s and 5.5 s a call each (30,220 s), and 12 full reports at 240 s
    // (2,880 s): about 9 hours, as the plan card said. The update being written counts as half.
    const typical = { seconds: 240, ai_calls: 30, runs: 20, code_seconds: 75 }
    const update = (ticker: string, calls: number | null) => item(ticker, { kind: 'update', sections: null, calls })
    const waiting = [...Array.from({ length: 305 }, (_, i) => update(`N${i}`, 4)), ...Array.from({ length: 4 }, (_, i) => update(`Q${i}`, 5)), ...Array.from({ length: 3 }, (_, i) => update(`S${i}`, 0)), ...Array.from({ length: 12 }, (_, i) => item(`F${i}`, { kind: 'full' }))]
    expect(lineProgress(state({ typical, waiting }), 240)).toBe('0 of 324 done, about 9 hours left')
    // Writing a 10-call update with one 4-call update waiting: half of 130 s, then 97 s.
    expect(lineProgress(state({ typical, writing: update('W', 10), waiting: [update('A', 4)] }), 240)).toBe('0 of 2 done, about 3 min left')
    // Several side by side share the time: 4 half done and 8 waiting at 4 minutes each, 4 at once.
    const four = ['A', 'B', 'C', 'D'].map((t) => item(t, { run_id: t }))
    const beside = state({ writing: four[0], together: four, side_by_side: 4, waiting: Array.from({ length: 8 }, (_, i) => item(`T${i}`)) })
    expect(lineProgress(beside, 240)).toBe('0 of 12 done, about 10 min left')
    expect(linePlace(beside, 'C')).toEqual({ at: 3, total: 12 })
    expect(lineTime(50, 120, 4)).toBe('about 25 min')
    expect(lineTime(1, 120, 4)).toBe('about 2 min')
    // An update saved without its calls is timed as the numbers only; a full one as a report.
    expect(lineProgress(state({ waiting: [update('A', null), item('B')] }), 240)).toBe('0 of 2 done, about 5 min left')
  })

  it('says when slots open again when none of the full reports can be official', () => {
    const now = new Date(2026, 10, 28, 12, 0)
    const rated = [item('A', { official: false }), item('B', { official: false })]
    expect(officialNote(rated, { day: '2026-12-08', count: 20 }, now)).toBe('None will be a new official prediction: A and B were rated in the last 30 days; the next 20 open Dec 8.')
    expect(officialNote(rated.slice(0, 1), { day: '2026-12-07', count: 1 }, now)).toBe('None will be a new official prediction: A was rated in the last 30 days; the next one opens Dec 7.')
    expect(officialNote(rated)).toBe('None will be a new official prediction: A and B were rated in the last 30 days.')
    // With some official, the note is as before.
    expect(officialNote([item('X'), ...rated], { day: '2026-12-08', count: 20 }, now)).toBe('1 of these will be a new official prediction in your log. A and B were rated in the last 30 days, so they won’t be.')
  })

  it('counts long times in hours, then days', () => {
    expect(aboutLong(600)).toBe('about 10 min')
    expect(aboutLong(5 * 3600)).toBe('about 5 hours')
    expect(aboutLong(35 * 3600)).toBe('about 35 hours')
    expect(aboutLong(100 * 3600)).toBe('about 4 days')
    expect(lineTime(500, 250)).toBe('about 35 hours')
  })

  it('warns how many new official predictions a line will log', () => {
    expect(officialWarning([item('A'), item('B'), item('C', { official: false })])).toBe('Each first report is an official prediction for 30 days. 2 new ones will be logged.')
    expect(officialWarning([item('A')])).toBe('Each first report is an official prediction for 30 days. 1 new one will be logged.')
    expect(officialWarning([item('A', { official: false })])).toBe('')
    const many = Array.from({ length: 20 }, (_, i) => item(`T${i}`, { official: false }))
    expect(officialNote([item('X'), ...many])).toBe('1 of these will be a new official prediction in your log. T0, T1, T2, T3, T4, T5 and 14 more were rated in the last 30 days, so they won’t be.')
  })

  it('names a few, and counts the rest', () => {
    expect(someNames(['A', 'B', 'C'])).toBe('A, B and C')
    expect(someNames(['A', 'B', 'C', 'D', 'E', 'F', 'G'])).toBe('A, B, C, D, E, F and G')
    expect(someNames(['A', 'B', 'C', 'D', 'E', 'F', 'G', 'H'], 2)).toBe('A, B and 6 more')
  })

  it('says why one company was left out, to read after its ticker', () => {
    const recent = { query: 'jpm', reason: 'JPM has a report from Nov 2.', kind: 'recent' as const }
    expect([skipTicker(recent), skipReason(recent)]).toEqual(['JPM', 'has a report from Nov 2'])
    const current = { query: 'JPM', reason: 'JPM is up to date.', kind: 'up_to_date' as const }
    expect([skipTicker(current), skipReason(current)]).toEqual(['JPM', 'is up to date'])
    const unknown = { query: 'zz', reason: "No S&P 500 company matches 'zz'.", kind: 'unknown' as const }
    expect([skipTicker(unknown), skipReason(unknown)]).toEqual(['zz', 'not in the S&P 500'])
    const several = { query: 'united', reason: "More than one company matches 'united'. Did you mean United Rentals or United Airlines?", kind: 'unknown' as const }
    expect(severalMatch(several)).toBe(true)
    expect([skipTicker(several), skipReason(several)]).toEqual(['united', 'matches more than one company. Did you mean United Rentals or United Airlines?'])
    expect(severalMatch(unknown)).toBe(false)
    // Any other reason is the engine's own sentence.
    expect(skipReason({ query: 'T8', reason: "SEC's filing list didn't answer for T8, so it wasn't checked. Try again later.", kind: 'unchecked' })).toBe("SEC's filing list didn't answer for T8, so it wasn't checked. Try again later")
  })

  it('counts the official predictions, and when the next open', () => {
    const now = new Date(2026, 10, 28, 12, 0)
    expect(officialCount([item('A'), item('B'), item('C', { official: false })])).toBe('2 will be official predictions.')
    expect(officialCount([item('A')])).toBe('1 will be an official prediction.')
    expect(officialCount([item('A', { official: false })], { day: '2026-12-08', count: 20 }, now)).toBe('None will be official predictions; the next 20 open Dec 8.')
  })

  it('groups what was left out by why', () => {
    const groups = skipGroups([
      { query: 'MSFT', reason: 'MSFT is already in the line.', kind: 'in_line' },
      { query: 'JPM', reason: 'JPM has a report from Nov 2.', kind: 'recent' },
      { query: 'O', reason: 'O has a report from Nov 3.', kind: 'recent' },
      { query: 'zz', reason: 'No match.', kind: 'unknown' }
    ])
    expect(groups.map((g) => [g.kind, g.head, g.skips.length])).toEqual([
      ['unknown', '1 company wasn’t found', 1],
      ['recent', '2 companies have a report from the last 30 days', 2],
      ['in_line', '1 company is already in the line', 1]
    ])
    expect(skipGroups([])).toEqual([])
  })

  it('groups the plan’s companies with a report: SEC not answering first, then left out, then up to date', () => {
    const groups = skipGroups([
      { query: 'T5', reason: 'T5 is up to date.', kind: 'up_to_date' },
      { query: 'T6', reason: 'T6 is up to date.', kind: 'up_to_date' },
      { query: 'T7', reason: 'T7 has a report from Nov 2.', kind: 'has_report' },
      { query: 'T8', reason: "SEC's filing list didn't answer for T8, so it wasn't checked. Try again later.", kind: 'unchecked' },
      { query: 'zz', reason: 'No match.', kind: 'unknown' }
    ])
    expect(groups.map((g) => [g.kind, g.head, g.skips.length])).toEqual([
      ['unknown', '1 company wasn’t found', 1],
      ['unchecked', '1 company couldn’t be checked', 1],
      ['has_report', '1 company has a report', 1],
      ['up_to_date', '2 companies are up to date', 2]
    ])
  })
})

describe('the plan card’s summary', () => {
  const NOW = new Date(2026, 10, 28, 12, 0)
  const range = (n: number, prefix: string) => Array.from({ length: n }, (_, i) => `${prefix}${i}`)
  // An update entry as the engine plans it: whatever is out of date at its turn (sections null),
  // with the calls that takes today. 0 calls: the numbers only (its official slot is open).
  const update = (ticker: string, calls: number, official = false) => item(ticker, { kind: 'update', sections: null, statuses: [], calls, calls_max: calls, official })
  const full = (ticker: string, official = false) => item(ticker, { kind: 'full', official })
  const upToDate = (ticker: string) => ({ query: ticker, reason: `${ticker} is up to date.`, kind: 'up_to_date' as const })
  const unchecked = (ticker: string) => ({ query: ticker, reason: `SEC's filing list didn't answer for ${ticker}, so it wasn't checked. Try again later.`, kind: 'unchecked' as const })

  // The spec's example (§5). 312 updates: 305 rewrite News (3 calls and 1 for the link search),
  // 4 rewrite Risks after a new 10-Q (3 calls and 2 for the new filing), and 3 are the numbers
  // only, the three official ones. 12 full reports, for companies whose last run was rated but
  // didn't finish, so none is official. 176 up to date. Calls: 305 × 4 + 4 × 5 + 12 × 30 =
  // 1,600. Liam's typical report takes 240 s for 30 calls, 75 s of it in the steps without AI,
  // so 5.5 s an AI call. Each update runs those 75 s, then its calls: 312 × 75 + 1,240 × 5.5 =
  // 30,220 s, and the full reports 12 × 240 = 2,880 s; 33,100 s in all, about 9 hours. 20
  // companies' 30 days end on Dec 8.
  const PLAN_312_12_176: LinePlan = {
    items: [...range(305, 'N').map((t) => update(t, 4)), ...range(4, 'Q').map((t) => update(t, 5)), ...range(3, 'S').map((t) => update(t, 0, true)), ...range(12, 'F').map((t) => full(t))],
    skipped: range(176, 'U').map(upToDate),
    line: state({ typical: { seconds: 240, ai_calls: 30, runs: 20, code_seconds: 75 } }),
    next_slots: [
      { day: '2026-12-08', count: 20 },
      { day: '2026-12-09', count: 94 }
    ]
  }

  it('counts each kind and says when slots open', () => {
    expect(planSummary(PLAN_312_12_176, 240, 30, NOW)).toBe('312 updates, 12 full reports, 176 up to date. About 1,600 AI calls, about 9 hours. 3 will be official predictions; the next 20 open Dec 8.')
  })

  it('times an update by its steps without AI and its calls, 60 s and 4 s a call until a typical report is known', () => {
    // 2 × (60 s + 9 calls at 4 s), and one full report of 35 calls at the usual 250 s: 192 s + 250 s.
    const plan: LinePlan = { items: [update('A', 9, true), update('B', 9, true), full('C', true)], skipped: [], line: state(), next_slots: [] }
    expect(planSummary(plan, 250, 35, NOW)).toBe('2 updates, 1 full report. About 53 AI calls, about 7 min. 3 will be official predictions.')
  })

  it('says one in the singular, and how many SEC didn’t answer for', () => {
    const plan: LinePlan = { items: [update('A', 7, true)], skipped: [unchecked('B')], line: state(), next_slots: [{ day: '2026-12-07', count: 1 }] }
    expect(planSummary(plan, 250, 35, NOW)).toBe('1 update. About 7 AI calls, about a minute. 1 will be an official prediction; the next one opens Dec 7. 1 couldn’t be checked: SEC’s filing list didn’t answer.')
    const two: LinePlan = { ...plan, skipped: [unchecked('B'), unchecked('C')] }
    expect(planSummary(two, 250, 35, NOW)).toMatch(/ 2 couldn’t be checked: SEC’s filing list didn’t answer\.$/)
  })

  it('says when slots open again when none can be official', () => {
    const plan: LinePlan = { items: [update('A', 4)], skipped: [upToDate('B'), upToDate('C')], line: state(), next_slots: [{ day: '2026-12-08', count: 20 }] }
    expect(planSummary(plan, 250, 35, NOW)).toBe('1 update, 2 up to date. About 4 AI calls, about a minute. None will be official predictions; the next 20 open Dec 8.')
  })

  it('says the numbers only take no AI calls, and how long their steps without AI take', () => {
    // 2 × 60 s before a typical report is known; 2 × 75 s with Liam's.
    const plan: LinePlan = { items: [update('A', 0, true), update('B', 0, true)], skipped: [], line: state(), next_slots: [] }
    expect(planSummary(plan, 250, 35, NOW)).toBe('2 updates. No AI calls, about 2 min. 2 will be official predictions.')
    const typical: LinePlan = { ...plan, items: [update('A', 0, true)], line: state({ typical: { seconds: 240, ai_calls: 30, runs: 20, code_seconds: 75 } }) }
    expect(planSummary(typical, 240, 30, NOW)).toBe('1 update. No AI calls, about a minute. 1 will be an official prediction.')
  })

  it('adds up what the updates and the full reports take', () => {
    const typical = { seconds: 240, ai_calls: 30, runs: 20, code_seconds: 75 }
    expect(planCost([update('A', 4), update('B', 0), full('C')], 240, 30, typical)).toEqual({ updates: 2, full: 1, calls: 34, seconds: 97 + 75 + 240 })
    expect(planCost([], 240, 30, null)).toEqual({ updates: 0, full: 0, calls: 0, seconds: 0 })
  })

  it('with nothing to write, says what is up to date and when the next slot opens', () => {
    const plan: LinePlan = { items: [], skipped: range(11, 'U').map(upToDate), line: state(), next_slots: [{ day: '2026-12-09', count: 3 }] }
    expect(planSummary(plan, 250, 35, NOW)).toBe('11 up to date. The next 3 official slots open Dec 9.')
    expect(planSummary({ ...plan, next_slots: [{ day: '2026-12-09', count: 1 }] }, 250, 35, NOW)).toBe('11 up to date. The next official slot opens Dec 9.')
    expect(planSummary({ ...plan, next_slots: [] }, 250, 35, NOW)).toBe('11 up to date.')
  })

  it('says how far the plan’s SEC check has got', () => {
    expect(checkingText(null)).toBe('Checking…')
    expect(checkingText({ done: 120, total: 500 })).toBe('Checking 120 of 500 companies…')
    expect(checkingText({ done: 0, total: 1 })).toBe('Checking 0 of 1 company…')
    expect(checkingText({ done: 1200, total: 1500 })).toBe('Checking 1,200 of 1,500 companies…')
  })

  it('times an update by Liam’s typical report: its steps without AI, then its calls (R28)', () => {
    const typical = { seconds: 240, ai_calls: 30, runs: 20, code_seconds: 75 }
    // 75 s, then (240 − 75) / 30 = 5.5 s an AI call.
    expect(updateSeconds(4, typical)).toBe(75 + 4 * 5.5)
    // The numbers only still fetch the data and work out the numbers.
    expect(updateSeconds(0, typical)).toBe(75)
    // Without a typical report with its step times: 60 s and 4 s a call.
    expect(updateSeconds(4, null)).toBe(UPDATE_CODE_SECONDS + 4 * SECONDS_PER_CALL)
    expect(updateSeconds(4, undefined)).toBe(76)
    expect(updateSeconds(4, { seconds: 240, ai_calls: 30, runs: 20 })).toBe(76)
    expect(updateSeconds(4, { ...typical, code_seconds: null })).toBe(76)
    // Nothing it can't use: no time, no calls, or steps without AI longer than the whole report.
    expect(updateSeconds(4, { ...typical, seconds: 0 })).toBe(76)
    expect(updateSeconds(4, { ...typical, ai_calls: 0 })).toBe(76)
    expect(updateSeconds(4, { ...typical, code_seconds: 300 })).toBe(76)
    expect(updateSeconds(4, { ...typical, code_seconds: -5 })).toBe(76)
  })
})

describe('waiting for the plan', () => {
  const now = new Date(2026, 10, 8, 14, 0)
  const at = (h: number, m = 0, day = 8) => new Date(2026, 10, day, h, m).toISOString()

  it('says times on Liam’s clock, with the day when it isn’t today', () => {
    expect(clockTime(at(15, 40), now)).toBe('3:40 pm')
    expect(clockTime(at(9, 5, 9), now)).toBe('9:05 am tomorrow')
    expect(clockTime(at(9, 5, 11), now)).toBe('9:05 am on Wed, Nov 11')
    expect(clockTime('soon', now)).toBe('soon')
  })

  it('says what a paused line waits for', () => {
    const pause = { code: 'USAGE_LIMIT', message: 'Limit.', reset_at: '3:40pm', fix_command: null, run_id: 'r1', wait_until: at(15, 42), used: null }
    expect(waitsByItself(pause)).toBe(true)
    expect(waitsByItself({ ...pause, wait_until: null })).toBe(false)
    expect(waitsByItself(null)).toBe(false)
    expect(waitText(pause, now)).toBe('Waiting for your usage limit to reset at 3:42 pm. The line carries on by itself then.')
    expect(waitText({ ...pause, reset_at: null, wait_until: at(15) }, now)).toBe('Your plan’s usage limit is reached. Trying again at 3:00 pm.')
    expect(waitText({ ...pause, code: 'USAGE_HIGH', used: 0.84, wait_until: at(16, 2) }, now)).toBe(
      'Your plan’s 5-hour usage is at 84%. Waiting for it to reset at 4:02 pm, so you keep the rest. The line carries on by itself then.'
    )
    expect(waitText({ ...pause, code: 'USAGE_WEEK', used: 0.81, wait_until: null }, now)).toBe('Your plan’s weekly usage is at 81%. Carry on writing the line?')
    expect(waitText({ ...pause, code: 'USAGE_WEEK', used: null, wait_until: null }, now)).toBe('Your plan’s weekly usage is close to its limit. Carry on writing the line?')
    expect(waitText({ ...pause, code: 'AUTH_EXPIRED', wait_until: null }, now)).toBe('Limit.')
    expect(waitText({ ...pause, code: 'SCHEDULED', wait_until: at(23) }, now)).toBe('The line starts by itself at 11:00 pm.')
  })
})

describe('the line', () => {
  it('goes while a report is written or waiting, and not while paused', () => {
    expect(lineGoing(null)).toBe(false)
    expect(lineGoing(state())).toBe(false)
    expect(lineGoing(state({ waiting: [item('O')] }))).toBe(true)
    expect(lineGoing(state({ writing: item('JPM', { run_id: 'r1' }) }))).toBe(true)
    expect(lineGoing(state({ waiting: [item('O')], paused: { code: 'USAGE_LIMIT', message: 'x' } }))).toBe(false)
  })

  it('knows its own runs, being written or finished', () => {
    const line = state({ writing: item('O', { run_id: 'r2' }), finished: [item('JPM', { run_id: 'r1', outcome: 'ready' })] })
    expect(inLine(line, 'r1')).toBe(true)
    expect(inLine(line, 'r2')).toBe(true)
    expect(inLine(line, 'r3')).toBe(false)
    expect(inLine(null, 'r1')).toBe(false)
    expect(inLine(line, null)).toBe(false)
  })

  it('knows which company Carry on writes again: one that failed and can’t resume, or never started', () => {
    const pause = (run_id: string | null, code = 'SEC_BLOCKED') => ({ code, message: 'x', run_id })
    const failed = item('NVDA', { run_id: 'r1', outcome: 'failed', code: 'SEC_BLOCKED', resumable: false })
    expect(writesAgain(state({ finished: [failed], paused: pause(null) }))).toBe(failed)
    expect(writesAgain(state({ finished: [failed], paused: pause(null) }), 'r1')).toBe(failed)
    expect(writesAgain(state({ finished: [failed], paused: pause(null) }), 'r9')).toBeNull()
    const unstarted = item('O', { outcome: 'failed', code: 'NO_TOOL' })
    expect(writesAgain(state({ finished: [unstarted], paused: pause(null, 'NO_TOOL') }))).toBe(unstarted)
    // A stopped report Resume carries on, a pause of the line's own, or no pause: none.
    const stopped = item('NVDA', { run_id: 'r1', outcome: 'stopped', code: 'USAGE_LIMIT', resumable: true })
    expect(writesAgain(state({ finished: [stopped], paused: pause('r1', 'USAGE_LIMIT') }))).toBeNull()
    expect(writesAgain(state({ finished: [failed], paused: pause(null, 'LINE_ERROR') }))).toBeNull()
    expect(writesAgain(state({ finished: [failed] }))).toBeNull()
    expect(writesAgain(null)).toBeNull()
  })

  it('counts the report being written with those done and waiting', () => {
    expect(linePlace(state({ finished: [item('A')], writing: item('B'), waiting: [item('C'), item('D')] }))).toEqual({ at: 2, total: 4 })
    expect(linePlace(state({ waiting: [item('C')] }))).toEqual({ at: 0, total: 1 })
  })

  it('says about how long reports take', () => {
    const one = Object.values(USUAL).reduce((a, b) => a + b, 0)
    expect(usualReport()).toBeCloseTo(one)
    expect(lineTime(1, 300)).toBe('about 5 min')
    expect(lineTime(10, 150)).toBe('about 25 min')
    expect(lineTime(2)).toBe(`about ${Math.round((2 * one) / 60)} min`)
  })
})

describe('official predictions, said before the line starts', () => {
  it('names the companies rated in the last 30 days, which won’t be', () => {
    expect(officialNote([])).toBe('')
    expect(officialNote([item('JPM')])).toBe('It will be a new official prediction in your log.')
    expect(officialNote([item('JPM'), item('O')])).toBe('Each will be a new official prediction in your log.')
    expect(officialNote([item('JPM'), item('MU', { official: false })])).toBe('1 of these will be a new official prediction in your log. MU was rated in the last 30 days, so it won’t be.')
    expect(officialNote([item('JPM'), item('O'), item('MU', { official: false }), item('COST', { official: false })])).toBe(
      '2 of these will be new official predictions in your log. MU and COST were rated in the last 30 days, so they won’t be.'
    )
    expect(officialNote([item('MU', { official: false })])).toBe('None will be a new official prediction: MU was rated in the last 30 days.')
  })

  it('joins names in plain words', () => {
    expect(joinNames([])).toBe('')
    expect(joinNames(['A'])).toBe('A')
    expect(joinNames(['A', 'B', 'C'])).toBe('A, B and C')
  })
})

describe('how each report went', () => {
  it('in a word or two, and counted', () => {
    expect(outcomeText(item('A', { outcome: 'ready' }))).toBe('Ready')
    expect(outcomeText(item('A', { outcome: 'cancelled' }))).toBe('Cancelled')
    expect(outcomeText(item('A', { outcome: 'stopped', report_id: 'r' }))).toBe('Stopped, report so far saved')
    expect(outcomeText(item('A', { outcome: 'stopped' }))).toBe('Stopped')
    expect(outcomeText(item('A', { outcome: 'failed' }))).toBe('Didn’t finish')
    const finished = [item('A', { outcome: 'ready' }), item('B', { outcome: 'ready' }), item('C', { outcome: 'failed' }), item('D', { outcome: 'cancelled' })]
    expect(doneCount(finished)).toBe('2 ready, 1 stopped, 1 cancelled')
    expect(doneCount([])).toBe('Nothing finished')
  })

  it('finds companies the engine couldn’t start since the last note', () => {
    const before = state({ finished: [item('A', { run_id: 'r1', outcome: 'ready' })] })
    const after = state({ finished: [...before.finished, item('ZZ', { outcome: 'failed', message: 'Not found.' }), item('B', { run_id: 'r2', outcome: 'failed' })] })
    expect(newlyUnstarted(before, after).map((i) => i.ticker)).toEqual(['ZZ'])
    expect(newlyUnstarted(null, after).map((i) => i.ticker)).toEqual(['ZZ'])
    expect(newlyUnstarted(after, after)).toEqual([])
  })
})

describe('the safety check and the line', () => {
  const pause = (code: string) => ({ code, message: 'm', reset_at: null, fix_command: null, run_id: null })

  it('knows the pauses only the check can lift', () => {
    for (const code of ['LOCKDOWN_FAILED', 'SAFETY_CHECK_STOPPED', 'SAFETY_CHECK_UNFINISHED']) expect(safetyPause(code)).toBe(true)
    for (const code of ['USAGE_LIMIT', 'REOPENED', '', null, undefined]) expect(safetyPause(code)).toBe(false)
  })

  it('says why each one waits', () => {
    expect(safetyPauseText('SAFETY_CHECK_STOPPED', 'You stopped the safety check.')).toBe('You stopped the safety check. Reports wait until it passes.')
    expect(safetyPauseText('SAFETY_CHECK_UNFINISHED', 'The check couldn’t finish: you hit your usage limit')).toBe('The safety check couldn’t finish: you hit your usage limit.')
    expect(safetyPauseText('SAFETY_CHECK_UNFINISHED', "The check couldn't finish: Claude Code is signed out.")).toBe('The safety check couldn’t finish: Claude Code is signed out.')
    expect(safetyPauseText('SAFETY_CHECK_UNFINISHED', 'The check stopped unexpectedly.')).toBe('The safety check couldn’t finish: The check stopped unexpectedly.')
    expect(safetyPauseText('SAFETY_CHECK_UNFINISHED', '')).toBe('The safety check couldn’t finish: it stopped part way.')
    // A failed check: this session's reason, else the engine's message.
    expect(safetyPauseText('LOCKDOWN_FAILED', 'Claude Code is blocked.', 'It read a file')).toBe('It read a file.')
    expect(safetyPauseText('LOCKDOWN_FAILED', 'Claude Code is blocked.')).toBe('Claude Code is blocked.')
    expect(safetyPauseText('LOCKDOWN_FAILED', '', null)).toBe('The safety check didn’t pass.')
  })

  it('waits for the check only with reports waiting, none written, and nothing else holding the line', () => {
    const waiting = state({ waiting: [item('NVDA')] })
    expect(waitsForCheck(waiting, true)).toBe(true)
    expect(waitsForCheck(waiting, false)).toBe(false)
    expect(waitsForCheck(null, true)).toBe(false)
    expect(waitsForCheck(state(), true)).toBe(false)
    expect(waitsForCheck(state({ waiting: [item('NVDA')], writing: item('AAPL') }), true)).toBe(false)
    expect(waitsForCheck(state({ waiting: [item('NVDA')], paused: pause('SAFETY_CHECK_STOPPED') }), true)).toBe(true)
    expect(waitsForCheck(state({ waiting: [item('NVDA')], paused: pause('USAGE_LIMIT') }), true)).toBe(false)
    expect(waitsForCheck(state({ waiting: [item('NVDA')], paused: pause('LOCKDOWN_FAILED') }), true)).toBe(false)
  })
})
