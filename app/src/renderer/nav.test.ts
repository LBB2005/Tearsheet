import { describe, expect, it } from 'vitest'

import type { CompanyRow, SearchHit } from '../shared/protocol'
import type { LockdownState } from '../shared/protocol'
import { dayText, dayFirstToMonthFirst, freshHits, localDate, localDay, nextCompany, peerRule, safetyFailed, safetyUnfinished, shortDate, statusLine } from './nav'
import { safetyStarted, type SafetyState } from './setup/state/safety'

const row = (ticker: string): CompanyRow => ({
  cik: ticker.length,
  ticker,
  name: `${ticker} Inc.`,
  report_id: `r-${ticker}`,
  report_date: '2026-11-05',
  reports: 1,
  price: 100,
  price_date: '2026-11-05',
  created_at: '2026-11-05T14:00:00Z',
  report_ids: [`r-${ticker}`],
  since_report: null,
  move_note: null,
  rating: null,
  official: false,
  sector: null,
  pinned: false
})

const LIST = [row('NVDA'), row('AAPL'), row('JPM')]

describe('nextCompany', () => {
  it('moves to the next and the previous company', () => {
    expect(nextCompany(LIST, 'NVDA', 1)).toBe('AAPL')
    expect(nextCompany(LIST, 'JPM', -1)).toBe('AAPL')
  })

  it('wraps around at both ends', () => {
    expect(nextCompany(LIST, 'JPM', 1)).toBe('NVDA')
    expect(nextCompany(LIST, 'NVDA', -1)).toBe('JPM')
  })

  it('gives nothing for an empty list', () => {
    expect(nextCompany([], null, 1)).toBeNull()
    expect(nextCompany([], 'NVDA', -1)).toBeNull()
  })

  it('starts at the first company going forward, and the last going back, with no current company', () => {
    expect(nextCompany(LIST, null, 1)).toBe('NVDA')
    expect(nextCompany(LIST, null, -1)).toBe('JPM')
  })

  it('treats a company not in the list as no current company', () => {
    expect(nextCompany(LIST, 'MSFT', 1)).toBe('NVDA')
    expect(nextCompany(LIST, 'MSFT', -1)).toBe('JPM')
  })

  it('stays on the only company', () => {
    expect(nextCompany([row('NVDA')], 'NVDA', 1)).toBe('NVDA')
    expect(nextCompany([row('NVDA')], 'NVDA', -1)).toBe('NVDA')
  })
})

// A run 60% of the way, by time.
const JPM = { ticker: 'JPM', progress: 0.6, left: 'about 2 min left' }

describe('statusLine', () => {
  it('says nothing when nothing is going on', () => {
    expect(statusLine({ tools: 'Claude Code', signedOut: false })).toBeNull()
  })

  it('follows a run with how far it has got, paced by time, and the time left', () => {
    const line = statusLine({ run: JPM, tools: 'Claude Code', signedOut: false })
    expect(line).toEqual({ tone: 'run', text: 'Writing JPM · 60%', sub: 'about 2 min left', home: true })
  })

  it('counts the safety check', () => {
    const line = statusLine({ safety: { n: 7, total: 25 }, tools: 'Claude Code', signedOut: false })
    expect(line).toEqual({ tone: 'run', text: 'Safety check, 7 of 25' })
  })

  it('says in red when the Massive key stopped working, after a sign-out and a failed check', () => {
    expect(statusLine({ tools: 'Claude Code', signedOut: false, keyRefused: true })).toEqual({ tone: 'stop', text: 'Massive key not accepted' })
    expect(statusLine({ tools: 'Claude Code', signedOut: true, keyRefused: true })?.text).toBe('Claude Code signed out')
    expect(statusLine({ tools: 'Claude Code', signedOut: false, safetyFailed: true, keyRefused: true })?.text).toBe('Safety check didn’t pass')
    expect(statusLine({ run: JPM, tools: 'Claude Code', signedOut: false, keyRefused: true })?.text).toBe('Massive key not accepted')
  })

  it('says when the tool is signed out', () => {
    expect(statusLine({ tools: 'Claude Code', signedOut: true })).toEqual({ tone: 'stop', text: 'Claude Code signed out' })
  })

  it('says nothing of a tool that is ready', () => {
    expect(statusLine({ tools: 'Codex', signedOut: false })).toBeNull()
  })

  it('puts a run before the safety check, and the safety check before a paused line', () => {
    const both = statusLine({ run: JPM, safety: { n: 7, total: 25 }, tools: 'Claude Code', signedOut: false })
    expect(both?.text).toBe('Writing JPM · 60%')
    expect(statusLine({ run: null, safety: { n: 7, total: 25 }, tools: 'Claude Code', signedOut: false })?.text).toBe('Safety check, 7 of 25')
    expect(statusLine({ run: null, safety: null, tools: 'Claude Code', signedOut: false })?.text).toBeUndefined()
  })

  it('puts a sign-out first, in red, as the setup prototype does', () => {
    const line = statusLine({ run: JPM, safety: { n: 7, total: 25 }, tools: 'Claude Code', signedOut: true })
    expect(line).toEqual({ tone: 'stop', text: 'Claude Code signed out' })
  })

  it('says in red when the safety check didn’t pass', () => {
    expect(statusLine({ tools: 'Claude Code', signedOut: false, safetyFailed: true })).toEqual({ tone: 'stop', text: 'Safety check didn’t pass' })
  })

  it('says when past predictions are being graded', () => {
    expect(statusLine({ tools: 'Claude Code', signedOut: false, grading: true })).toEqual({ tone: 'run', text: 'Grading past predictions' })
  })

  it('puts grading after a run and the safety check, and before a paused line', () => {
    expect(statusLine({ run: JPM, tools: 'Claude Code', signedOut: false, grading: true })?.text).toBe('Writing JPM · 60%')
    expect(statusLine({ safety: { n: 7, total: 25 }, tools: 'Claude Code', signedOut: false, grading: true })?.text).toBe('Safety check, 7 of 25')
    expect(statusLine({ tools: 'Claude Code', signedOut: true, grading: true })?.text).toBe('Claude Code signed out')
  })

  it('says a paused line last', () => {
    expect(statusLine({ tools: 'Claude Code', signedOut: false, paused: 'Paused until 8:30 pm' })).toEqual({ tone: 'hold', text: 'Paused until 8:30 pm', home: true })
    expect(statusLine({ run: JPM, tools: 'Claude Code', signedOut: false, paused: 'Paused until 8:30 pm' })?.tone).toBe('run')
  })

  it('puts a failed safety check after a sign-out and before anything running', () => {
    expect(statusLine({ tools: 'Claude Code', signedOut: true, safetyFailed: true })?.text).toBe('Claude Code signed out')
    const line = statusLine({ run: JPM, safety: { n: 7, total: 25 }, tools: 'Claude Code', signedOut: false, safetyFailed: true })
    expect(line?.text).toBe('Safety check didn’t pass')
  })
})

describe('safetyFailed', () => {
  const stored = (over: Partial<LockdownState> = {}): LockdownState => ({ version: '2.1.317', passed: true, form: 'full', checked_at: '2026-11-05T19:00:00+00:00', blocked_reason: null, ...over })
  const finished = (passed: boolean): SafetyState => ({ ...safetyStarted('claude'), n: passed ? 25 : 9, done: true, passed, reason: passed ? null : 'It tried to use a tool.' })

  it('goes by this session’s check when it ran for the tool', () => {
    expect(safetyFailed(finished(false), 'claude', stored())).toBe(true)
    expect(safetyFailed(finished(true), 'claude', stored({ passed: false, blocked_reason: 'lockdown_failed' }))).toBe(false)
  })

  it('counts a check still running as not failed', () => {
    expect(safetyFailed(safetyStarted('claude'), 'claude', stored({ passed: false, blocked_reason: 'lockdown_failed' }))).toBe(false)
  })

  it('else goes by the last stored check', () => {
    expect(safetyFailed(null, 'claude', stored({ passed: false, blocked_reason: 'lockdown_failed' }))).toBe(true)
    expect(safetyFailed(null, 'claude', stored())).toBe(false)
    expect(safetyFailed(null, 'claude', undefined)).toBe(false)
  })

  it('ignores a check for the other tool', () => {
    expect(safetyFailed({ ...finished(false), tool: 'codex' }, 'claude', stored())).toBe(false)
  })

  it('doesn’t count a newer version or a one-off tool attempt as failed, since the engine checks those again itself', () => {
    expect(safetyFailed(null, 'claude', stored({ version: '2.0.1' }))).toBe(false)
    expect(safetyFailed(null, 'claude', stored({ passed: false, blocked_reason: 'tool_use_attempt' }))).toBe(false)
  })
})

describe('shortDate', () => {
  const now = new Date(2026, 10, 6)

  it('gives the month and day for a date this year', () => {
    expect(shortDate('2026-11-05', now)).toBe('Nov 5')
  })

  it('adds the year for another year', () => {
    expect(shortDate('2025-11-05', now)).toBe('Nov 5, 2025')
  })

  it('reads the date as a calendar day, not a UTC moment', () => {
    expect(shortDate('2026-01-01', now)).toBe('Jan 1')
  })

  it('passes anything else through', () => {
    expect(shortDate('soon', now)).toBe('soon')
  })
})

describe('freshHits', () => {
  const hit = (ticker: string): SearchHit => ({ ticker, name: ticker, sector: null, cik: ticker.length, report_id: null, report_date: null })
  const old = [hit('AAPL')]

  it('gives the hits only when they answer the text in the field now', () => {
    expect(freshHits('aapl', 'aapl', old)).toBe(old)
    expect(freshHits(' aapl ', 'aapl', old)).toBe(old)
  })

  it('gives none while the answer for newer text is on its way, so Return never picks an older hit', () => {
    expect(freshHits('jpm', 'aapl', old)).toEqual([])
    expect(freshHits('', '', old)).toEqual([])
  })
})

describe('a safety check that stopped part way', () => {
  const stored = (over: Partial<LockdownState> = {}): LockdownState => ({ version: '2.1.317', passed: true, form: 'full', checked_at: '2026-11-05T19:00:00+00:00', blocked_reason: null, ...over })
  const stopped: SafetyState = { ...safetyStarted('claude'), n: 9, done: true, passed: false, stopped: true, reason: 'The check couldn’t finish: usage limit' }

  it('is not a failure: the last stored check still counts', () => {
    expect(safetyFailed(stopped, 'claude', stored())).toBe(false)
    expect(safetyFailed(stopped, 'claude', undefined)).toBe(false)
    expect(safetyFailed(stopped, 'claude', stored({ passed: false, blocked_reason: 'lockdown_failed' }))).toBe(true)
  })

  it('shows as not finished, for this tool only', () => {
    expect(safetyUnfinished(stopped, 'claude')).toBe(true)
    expect(safetyUnfinished(stopped, 'codex')).toBe(false)
    expect(safetyUnfinished({ ...stopped, stopped: false }, 'claude')).toBe(false)
    expect(safetyUnfinished(null, 'claude')).toBe(false)
  })

  it('leaves the status line ready, not red', () => {
    expect(statusLine({ tools: 'Claude Code', signedOut: false, safetyFailed: safetyFailed(stopped, 'claude', stored()) })).toBeNull()
  })
})

describe('peerRule', () => {
  const hit = (ticker: string, peer_rule?: string | null): SearchHit => ({ ticker, name: ticker, sector: 'Materials', cik: ticker.length, report_id: null, report_date: null, peer_rule })

  it('gives the engine’s peer-group rule for the highlighted company', () => {
    const hits = [hit('LIN', 'Compared with the other 23 S&P 500 Materials companies'), hit('SHW', 'Compared with the other 23 S&P 500 Materials companies, too')]
    expect(peerRule(hits, 0)).toBe('Compared with the other 23 S&P 500 Materials companies')
    expect(peerRule(hits, 1)).toBe('Compared with the other 23 S&P 500 Materials companies, too')
  })

  it('gives nothing with no highlighted company, or none from the engine', () => {
    expect(peerRule([], 0)).toBeNull()
    expect(peerRule([hit('LIN')], 0)).toBeNull()
    expect(peerRule([hit('LIN', null)], 3)).toBeNull()
  })
})

describe('localDay and localDate', () => {
  const now = new Date(2026, 10, 28, 12)

  it('take a timestamp’s day on this Mac’s clock, not in UTC', () => {
    // 10:02 pm on 27 Nov here is 28 Nov in UTC west of Greenwich; 0:30 am is 26 Nov east of it.
    for (const at of [new Date(2026, 10, 27, 22, 2), new Date(2026, 10, 27, 0, 30)]) {
      expect(localDay(at.toISOString())).toEqual([2026, 11, 27])
      expect(localDate(at.toISOString(), now)).toBe('Nov 27')
    }
  })

  it('keep a plain date as it is, add the year when it isn’t this one, and leave the unreadable alone', () => {
    expect(localDay('2026-11-05')).toEqual([2026, 11, 5])
    expect(localDate('2026-11-05', now)).toBe('Nov 5')
    expect(localDate('2025-11-05T12:00:00', now)).toBe('Nov 5, 2025')
    expect(localDay('soon')).toBeNull()
    expect(localDate('soon', now)).toBe('soon')
  })
})

describe('dayText', () => {
  const now = new Date(2026, 10, 10)

  it('writes the engine’s "6 Nov 2026" the app’s way, month first', () => {
    expect(dayText('6 Nov 2026', now)).toBe('Nov 6')
    expect(dayText('1 Oct 2025', now)).toBe('Oct 1, 2025')
  })

  it('takes a stored date too, and leaves anything else as it is', () => {
    expect(dayText('2026-11-06', now)).toBe('Nov 6')
    expect(dayText('not stored', now)).toBe('not stored')
    expect(dayText('6 Foo 2026', now)).toBe('6 Foo 2026')
  })
})

describe('dayFirstToMonthFirst', () => {
  const now = new Date(2026, 10, 28)

  it('turns an engine-written day-first date inside a reason into the app’s month-first form', () => {
    expect(dayFirstToMonthFirst('New 10-Q on 30 Oct', now)).toBe('New 10-Q on Oct 30')
    expect(dayFirstToMonthFirst('New earnings release on 2 Nov', now)).toBe('New earnings release on Nov 2')
    expect(dayFirstToMonthFirst('New peer 10-K on 15 Feb', now)).toBe('New peer 10-K on Feb 15')
  })

  it('follows shortDate’s year rule when a year is written', () => {
    expect(dayFirstToMonthFirst('New 10-K on 30 Oct 2026', now)).toBe('New 10-K on Oct 30')
    expect(dayFirstToMonthFirst('New 10-K on 30 Oct 2025', now)).toBe('New 10-K on Oct 30, 2025')
  })

  it('leaves a reason with no date as it is', () => {
    for (const t of ['No new 10-K', '21 days old', 'Written with an older prompt', 'An error was confirmed in it', 'Not written in any version yet', 'Its figures moved more than 10%', 'Checked again against the new rating']) {
      expect(dayFirstToMonthFirst(t, now)).toBe(t)
    }
  })

  it('does not touch a number before a word that is not a month', () => {
    expect(dayFirstToMonthFirst('3 Octopus 2026', now)).toBe('3 Octopus 2026')
  })
})
