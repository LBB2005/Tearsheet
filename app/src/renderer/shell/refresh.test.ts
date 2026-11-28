// Refresh: what the confirm says before a company's report is written again (refresh.ts).

import { describe, expect, it } from 'vitest'

import type { SectionName } from '../../preload/api'
import type { LineItem, LinePlan, LineTypical, SectionStatus } from '../../shared/protocol'
import { ALWAYS_REDONE, EACH_AT_ITS_TURN } from '../../shared/wording'
import { CALLS_PER_REPORT } from '../home/line'
import { ageText, refreshNote, refreshText, sectionRows, updateCost } from './refresh'

const NOW = new Date(2026, 10, 8, 15, 0)

const item = (ticker: string, official = true): LineItem => ({ ticker, name: `${ticker} Inc.`, official, run_id: null, outcome: null, report_id: null, code: null, message: null })
const plan = (items: LineItem[], skipped: LinePlan['skipped'] = [], typical: LineTypical | null = null): LinePlan => ({
  items,
  skipped,
  line: { waiting: items, writing: null, finished: [], paused: null, typical }
})

// A company with a report, as plan_line's SEC check finds it with existing "update": four of its
// six sections out of date (the spec's drawing), each with the calls its rewrite takes.
const WRITTEN = '2026-11-05T12:00:00+00:00'
const status = (key: SectionName, title: string, out: boolean, why: string, calls = 3, from: string | null = 'r-aapl-2'): SectionStatus => ({
  key,
  title,
  written_at: WRITTEN,
  out_of_date: out,
  why,
  from_report_id: from,
  calls
})
const STATUSES: SectionStatus[] = [
  status('business', 'The business', false, 'No new 10-K'),
  status('risks', 'Risks', true, 'New 10-Q on 30 Oct', 5),
  status('results', 'Recent results', true, 'New 10-Q on 30 Oct', 5),
  status('news', 'News and views', true, '21 days old', 4),
  status('trends', 'Industry trends', false, 'No new peer 10-K'),
  status('watch', 'What to watch', true, 'New 10-Q on 30 Oct', 5)
]
const OUT: SectionName[] = ['risks', 'results', 'news', 'watch']
// The engine's own estimate for the out-of-date ones: 5 + 5 + 4 + 5, and the two carried
// sections' check and rewrite (1 + 3 each) at most.
const update = (ticker: string, over: Partial<LineItem> = {}): LineItem => ({ ...item(ticker), kind: 'update', statuses: STATUSES, calls: 19, calls_max: 27, ...over })

describe('ageText', () => {
  it('counts whole days on the calendar, not 24-hour spans', () => {
    expect(ageText('2026-11-08T09:00:00', NOW)).toBe('today')
    expect(ageText('2026-11-07T23:30:00', NOW)).toBe('yesterday')
    expect(ageText('2026-11-05T14:00:00', NOW)).toBe('3 days ago')
    expect(ageText('2026-08-02T14:00:00', NOW)).toBe('98 days ago')
  })

  it('goes by the local day, as the sidebar’s Today and Yesterday do, not the UTC date', () => {
    // 11:51 pm here is already the next day in UTC (the engine's timestamps end in Z).
    const lateLastNight = new Date(2026, 10, 7, 23, 51).toISOString()
    expect(ageText(lateLastNight, NOW)).toBe('yesterday')
    const t = refreshText([{ ticker: 'NOW', created_at: lateLastNight }], plan([item('NOW', false)]), { busy: false, now: NOW })
    expect(t.lines[0]).toBe('Your latest NOW report is from Nov 7, yesterday.')
  })

  it('says nothing odd for a date it can’t read or one in the future', () => {
    expect(ageText('not a date', NOW)).toBe('')
    expect(ageText('2026-11-09T09:00:00', NOW)).toBe('today')
  })
})

describe('refreshText for one company', () => {
  const asked = [{ ticker: 'AAPL', created_at: '2026-08-02T14:00:00' }]

  it('says how old the report is, what a new one costs, and that it will be official', () => {
    const t = refreshText(asked, plan([item('AAPL')]), { busy: false, now: NOW, perReport: 300 })
    expect(t.title).toBe('Refresh AAPL?')
    expect(t.lines).toEqual([
      'Your latest AAPL report is from Aug 2, 98 days ago.',
      `A new full report takes about 5 min and about ${CALLS_PER_REPORT} AI calls.`,
      'It will be a new official prediction in your log.',
      'Your old report stays. Switch between them from the report’s date at the top.'
    ])
    expect(t.ages).toEqual([])
    expect(t.start).toBe('Write a new report')
    expect(t.sections).toEqual([])
    expect(t.full).toBeNull()
    expect(t.ask).toEqual({ tickers: ['AAPL'], existing: 'full' })
  })

  it('counts a full report’s calls as the line’s own finished reports went', () => {
    const t = refreshText(asked, plan([item('AAPL')], [], { seconds: 240, ai_calls: 31, runs: 5 }), { busy: false, now: NOW })
    expect(t.lines[1]).toBe('A new full report takes about 4 min and about 31 AI calls.')
  })

  it('says it won’t be official inside 30 days, and that it waits when a report is being written', () => {
    const t = refreshText([{ ticker: 'MSFT', created_at: '2026-11-05T14:00:00' }], plan([item('MSFT', false)]), { busy: true, now: NOW, perReport: 300 })
    expect(t.lines).toContain('It won’t be an official prediction: MSFT was rated in the last 30 days.')
    expect(t.lines).toContain('It starts once the reports before it are done.')
    expect(t.lines[0]).toBe('Your latest MSFT report is from Nov 5, 3 days ago.')
  })

  it('a report from today says so', () => {
    const t = refreshText([{ ticker: 'AAPL', created_at: '2026-11-08T09:00:00' }], plan([item('AAPL')]), { busy: false, now: NOW })
    expect(t.lines[0]).toBe('Your latest AAPL report is from today.')
  })

  it('one that can’t be added says why, with no Start', () => {
    const t = refreshText(asked, plan([], [{ query: 'AAPL', reason: 'AAPL is already in the line.', kind: 'in_line' as const }]), { busy: true, now: NOW })
    expect(t.title).toBe('AAPL can’t be refreshed now')
    expect(t.lines).toEqual(['AAPL is already in the line.'])
    expect(t.skipped).toEqual([])
    expect(t.start).toBeNull()
  })
})

describe('refreshText for several companies', () => {
  const asked = [
    { ticker: 'AAPL', created_at: '2026-08-02T14:00:00' },
    { ticker: 'MSFT', created_at: '2026-11-05T14:00:00' },
    { ticker: 'JPM', created_at: '2026-10-01T14:00:00' }
  ]

  it('lists each one’s age, the time and calls in all, and which will be official', () => {
    // None has a finished report to update: full reports, as before.
    const t = refreshText(asked, plan([item('AAPL'), item('MSFT', false), item('JPM')]), { busy: false, now: NOW, perReport: 300 })
    expect(t.title).toBe('Refresh 3 reports?')
    expect(t.ages).toEqual([
      { ticker: 'AAPL', text: 'from Aug 2, 98 days ago' },
      { ticker: 'MSFT', text: 'from Nov 5, 3 days ago' },
      { ticker: 'JPM', text: 'from Oct 1, 38 days ago' }
    ])
    expect(t.lines).toEqual([
      `Written one after another: about 15 min in all, and about ${3 * CALLS_PER_REPORT} AI calls.`,
      '2 of these will be new official predictions in your log. MSFT was rated in the last 30 days, so it won’t be.',
      'Your old reports stay.'
    ])
    expect(t.start).toBe('Write 3 new reports')
    expect(t.full).toBeNull()
    expect(t.ask).toEqual({ tickers: ['AAPL', 'MSFT', 'JPM'], existing: 'full' })
  })

  it('says what each update rewrites, and adds up the calls and the time', () => {
    const items = [
      update('AAPL'),
      update('MSFT', { official: false, statuses: STATUSES.map((s) => ({ ...s, out_of_date: s.key === 'news' })), calls: 4, calls_max: 30 }),
      update('JPM', { statuses: STATUSES.map((s) => ({ ...s, out_of_date: false })), calls: 0, calls_max: 31 }),
      item('LULU')
    ]
    const t = refreshText([...asked, { ticker: 'LULU', created_at: null }], plan(items, [], { seconds: 300, ai_calls: 30, runs: 5, code_seconds: 90 }), { busy: false, now: NOW })
    expect(t.title).toBe('Refresh 4 reports?')
    expect(t.ages).toEqual([
      { ticker: 'AAPL', text: 'from Aug 2, 98 days ago · 4 sections' },
      { ticker: 'MSFT', text: 'from Nov 5, 3 days ago · 1 section' },
      { ticker: 'JPM', text: 'from Oct 1, 38 days ago · Numbers only' },
      { ticker: 'LULU', text: 'Full report' }
    ])
    // Each finds what is out of date when its turn comes.
    expect(t.lines[0]).toBe(EACH_AT_ITS_TURN)
    // 19 + 4 + 0 + a full report's 30 calls, at most 27 + 30 + 31 + 30. Each update runs the
    // typical report's 90 s without AI, then its calls at (300 − 90) / 30 = 7 s each, and the
    // full report takes the typical 300 s: (90 + 133) + (90 + 28) + 90 + 300 = 731 s.
    expect(t.lines[1]).toBe('About 53 AI calls (up to 118 if the rating changes), about 12 min in all.')
    // Updated, with a full report for the one without; or all four written whole.
    expect(t.start).toBe('Update 4 reports')
    expect(t.ask).toEqual({ tickers: ['AAPL', 'MSFT', 'JPM', 'LULU'], existing: 'update' })
    expect(t.full).toBe('Write full reports instead')
  })

  it('of several, one left to update says so in the singular', () => {
    const skipped = [{ query: 'MSFT', reason: 'MSFT is already in the line.', kind: 'in_line' as const }]
    const t = refreshText(asked.slice(0, 2), plan([update('AAPL')], skipped), { busy: true, now: NOW })
    expect(t.ages).toEqual([{ ticker: 'AAPL', text: 'from Aug 2, 98 days ago · 4 sections' }])
    expect(t.lines).toContain('They start once the reports before them are done.')
    expect(t.start).toBe('Update 1 report')
    expect(t.full).toBe('Write a full report instead')
    expect(t.skipped).toEqual(skipped)
  })

  it('keeps the ones left out, and only counts the ones that will be written', () => {
    const skipped = [{ query: 'MSFT', reason: 'MSFT is already in the line.', kind: 'in_line' as const }]
    const t = refreshText(asked, plan([item('AAPL'), item('JPM')], skipped), { busy: true, now: NOW, perReport: 300 })
    expect(t.title).toBe('Refresh 2 reports?')
    expect(t.ages.map((a) => a.ticker)).toEqual(['AAPL', 'JPM'])
    expect(t.skipped).toEqual(skipped)
    expect(t.lines).toContain('They start once the reports before them are done.')
    expect(t.start).toBe('Write 2 new reports')
  })

  it('none that can be added says so, with no Start', () => {
    const skipped = asked.map((a) => ({ query: a.ticker, reason: `${a.ticker} is already in the line.`, kind: 'in_line' as const }))
    const t = refreshText(asked, plan([], skipped), { busy: true, now: NOW })
    expect(t.title).toBe('None of these can be refreshed now')
    expect(t.lines).toEqual([])
    expect(t.skipped).toEqual(skipped)
    expect(t.start).toBeNull()
  })
})

describe('refreshText for a company with no report yet (a stock menu’s Write a report…)', () => {
  const asked = [{ ticker: 'LULU', created_at: null }]

  it('says there is none yet, what it costs and whether it will be official', () => {
    const t = refreshText(asked, plan([item('LULU')]), { busy: false, now: NOW, perReport: 300 })
    expect(t.title).toBe('Write a LULU report?')
    expect(t.lines).toEqual(['There’s no LULU report yet.', `A full report takes about 5 min and about ${CALLS_PER_REPORT} AI calls.`, 'It will be an official prediction in your log.'])
    expect(t.start).toBe('Write the report')
    expect(t.ask).toEqual({ tickers: ['LULU'], existing: 'full' })
  })

  it('inside 30 days it won’t be official, and while busy it waits its turn', () => {
    const t = refreshText(asked, plan([item('LULU', false)]), { busy: true, now: NOW, perReport: 300 })
    expect(t.lines.slice(2)).toEqual(['It won’t be an official prediction: LULU was rated in the last 30 days.', 'It starts once the reports before it are done.'])
  })

  it('left out by the check, says why with nothing to start', () => {
    const t = refreshText(asked, plan([], [{ query: 'LULU', reason: 'LULU is already in the line.', kind: 'in_line' }]), { busy: false, now: NOW })
    expect(t).toMatchObject({ title: 'LULU can’t be written now', lines: ['LULU is already in the line.'], start: null })
  })

  it('once in the line, has no old report to keep', () => {
    expect(refreshNote([item('LULU')], { busy: false, paused: false, fresh: true })).toEqual({ title: 'Writing LULU', text: 'It’s under “writing…” in the sidebar.' })
  })
})

describe('refreshText for one company with a report: an updated version, section by section', () => {
  const asked = [{ ticker: 'AAPL', created_at: '2026-11-05T14:00:00' }]

  it('lists each section with its date and why, ticks the out-of-date ones, and says what they cost', () => {
    const t = refreshText(asked, plan([update('AAPL')]), { busy: false, now: NOW })
    expect(t.title).toBe('Refresh AAPL?')
    expect(t.lines).toEqual(['Your latest AAPL report is from Nov 5, 3 days ago.'])
    expect(t.sections).toEqual(sectionRows(update('AAPL'), NOW))
    expect(t.sections.filter((r) => r.ticked).map((r) => r.key)).toEqual(OUT)
    expect(t.after).toEqual([
      ALWAYS_REDONE,
      // Before a typical report is known: 60 s, and 19 calls at 4 s a call.
      'About 19 AI calls (up to 27 if the rating changes), about 2 min.',
      'It will be a new official prediction in your log.',
      'Your old report stays. Switch between them from the report’s date at the top.'
    ])
    expect(t.start).toBe('Rewrite 4 sections')
    expect(t.full).toBe('Write a full report instead')
    expect(t.ask).toEqual({ tickers: ['AAPL'], existing: 'update', sections: OUT })
    // The line that follows the ticks.
    expect(t.cost).toBe(t.after[1])
  })

  it('follows the ticks, in report order, down to the numbers only', () => {
    const one = refreshText(asked, plan([update('AAPL')]), { busy: false, now: NOW, ticked: ['news'] })
    expect(one.sections.filter((r) => r.ticked).map((r) => r.key)).toEqual(['news'])
    expect(one.start).toBe('Rewrite 1 section')
    // News's 4, and at most a check and a rewrite for each of the five carried: 4 + 4 + 6 + 6 + 4 + 6.
    expect(one.after[1]).toBe('About 4 AI calls (up to 30 if the rating changes), about a minute.')
    expect(one.ask).toEqual({ tickers: ['AAPL'], existing: 'update', sections: ['news'] })

    const two = refreshText(asked, plan([update('AAPL')]), { busy: false, now: NOW, ticked: ['watch', 'business'] })
    expect(two.ask?.sections).toEqual(['business', 'watch'])
    expect(two.start).toBe('Rewrite 2 sections')

    const none = refreshText(asked, plan([update('AAPL')]), { busy: false, now: NOW, ticked: [] })
    expect(none.start).toBe('Update the numbers only')
    expect(none.after[1]).toBe('No AI calls (up to 31 if the rating changes).')
    expect(none.ask).toEqual({ tickers: ['AAPL'], existing: 'update', sections: [] })
  })

  it('times the calls as the line’s typical report went', () => {
    // 90 s without AI, then 19 calls at (300 − 90) / 30 = 7 s each: 223 s.
    const t = refreshText(asked, plan([update('AAPL')], [], { seconds: 300, ai_calls: 30, runs: 5, code_seconds: 90 }), { busy: false, now: NOW })
    expect(t.after[1]).toBe('About 19 AI calls (up to 27 if the rating changes), about 4 min.')
  })

  it('leaves out the rating’s maximum when no unticked section could be checked again', () => {
    const fresh = STATUSES.map((s) => (s.out_of_date ? s : { ...s, from_report_id: null }))
    const t = refreshText(asked, plan([update('AAPL', { statuses: fresh })]), { busy: false, now: NOW })
    expect(t.after[1]).toBe('About 19 AI calls, about 2 min.')
    const none = refreshText(asked, plan([update('AAPL', { statuses: fresh.map((s) => ({ ...s, from_report_id: null })) })]), { busy: false, now: NOW, ticked: [] })
    expect(none.after[1]).toBe('No AI calls.')
  })

  it('inside 30 days it won’t be official, and while busy it waits its turn', () => {
    const t = refreshText(asked, plan([update('AAPL', { official: false })]), { busy: true, now: NOW })
    expect(t.after.slice(2, 4)).toEqual(['It won’t be an official prediction: AAPL was rated in the last 30 days.', 'It starts once the reports before it are done.'])
  })
})

describe('sectionRows', () => {
  it('gives each section its title, the day it was written (month first), why, and a tick when out of date', () => {
    expect(sectionRows(update('AAPL'), NOW)).toEqual([
      { key: 'business', title: 'The business', written: 'Nov 5', why: 'No new 10-K', ticked: false },
      { key: 'risks', title: 'Risks', written: 'Nov 5', why: 'New 10-Q on Oct 30', ticked: true },
      { key: 'results', title: 'Recent results', written: 'Nov 5', why: 'New 10-Q on Oct 30', ticked: true },
      { key: 'news', title: 'News and views', written: 'Nov 5', why: '21 days old', ticked: true },
      { key: 'trends', title: 'Industry trends', written: 'Nov 5', why: 'No new peer 10-K', ticked: false },
      { key: 'watch', title: 'What to watch', written: 'Nov 5', why: 'New 10-Q on Oct 30', ticked: true }
    ])
  })

  it('dates a section by the local day it was written, not the UTC one', () => {
    // 10:02 pm on 4 Nov here is already 5 Nov in UTC west of Greenwich; 0:30 am on 4 Nov is
    // still 3 Nov east of it. Either way it was written on 4 Nov.
    const late = new Date(2026, 10, 4, 22, 2).toISOString()
    const early = new Date(2026, 10, 4, 0, 30).toISOString()
    const rows = sectionRows(update('AAPL', { statuses: [{ ...STATUSES[0], written_at: late }, { ...STATUSES[1], written_at: early }] }), NOW)
    expect(rows.map((r) => r.written)).toEqual(['Nov 4', 'Nov 4'])
  })

  it('marks a section never written with a dash, and a year that isn’t this one', () => {
    const rows = sectionRows(update('AAPL', { statuses: [{ ...STATUSES[0], written_at: null }, { ...STATUSES[1], written_at: '2025-12-30T12:00:00+00:00' }] }), NOW)
    expect(rows.map((r) => r.written)).toEqual(['—', 'Dec 30, 2025'])
  })

  it('writes a date inside a reason month first, and leaves the other reasons alone', () => {
    const whys = ['New 10-Q on 30 Oct', 'New earnings release on 2 Nov', 'New peer 10-K on 15 Feb', 'No new 10-K', '21 days old', 'Written with an older prompt']
    const rows = sectionRows(update('AAPL', { statuses: whys.map((why, i) => ({ ...STATUSES[0], key: STATUSES[i].key, why })) }), NOW)
    expect(rows.map((r) => r.why)).toEqual(['New 10-Q on Oct 30', 'New earnings release on Nov 2', 'New peer 10-K on Feb 15', 'No new 10-K', '21 days old', 'Written with an older prompt'])
  })

  it('has none for a full report', () => {
    expect(sectionRows(item('AAPL'))).toEqual([])
  })
})

describe('updateCost', () => {
  it('adds up the ticked sections’ calls', () => {
    expect(updateCost(update('AAPL'), OUT).calls).toBe(19)
    expect(updateCost(update('AAPL'), ['business']).calls).toBe(3)
    expect(updateCost(update('AAPL'), []).calls).toBe(0)
  })

  it('updateCost adds a check and a rewrite per carried section to the maximum', () => {
    // As the engine's update_estimate: the out-of-date ticks give its calls and calls_max.
    expect(updateCost(update('AAPL'), OUT)).toEqual({ calls: 19, max: 27 })
    // News alone: the other five are carried, each a check (1) and a rewrite (its calls).
    expect(updateCost(update('AAPL'), ['news'])).toEqual({ calls: 4, max: 4 + (1 + 3) + (1 + 5) + (1 + 5) + (1 + 3) + (1 + 5) })
    // A section with nowhere to carry it from can't be checked again, so unticked it adds nothing.
    const statuses = STATUSES.map((s) => (s.key === 'trends' ? { ...s, from_report_id: null } : s))
    expect(updateCost(update('AAPL', { statuses }), OUT)).toEqual({ calls: 19, max: 23 })
    expect(updateCost(item('AAPL'), [])).toEqual({ calls: 0, max: 0 })
  })
})

describe('refreshNote, once they are in the line', () => {
  it('says it has started, or that it is waiting its turn', () => {
    expect(refreshNote([item('AAPL')], { busy: false, paused: false })).toEqual({ title: 'Refreshing AAPL', text: 'It’s under “writing…” in the sidebar. Your old report stays.' })
    expect(refreshNote([item('AAPL')], { busy: true, paused: false })).toEqual({ title: 'AAPL is in the line', text: 'It starts once the reports before it are done.' })
    expect(refreshNote([item('AAPL'), item('JPM')], { busy: false, paused: false })).toEqual({ title: 'Refreshing 2 reports', text: 'AAPL first, then JPM. They’re under “writing…” in the sidebar.' })
    expect(refreshNote([item('AAPL'), item('JPM')], { busy: true, paused: false })).toEqual({ title: 'AAPL and JPM are in the line', text: 'They start once the reports before them are done.' })
  })

  it('behind a paused line, says how to go on', () => {
    expect(refreshNote([item('AAPL')], { busy: false, paused: true })).toEqual({ title: 'AAPL is in the line', text: 'The line is paused. Carry on from the home page.' })
  })
})
