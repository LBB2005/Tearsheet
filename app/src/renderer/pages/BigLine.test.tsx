// A big line (8 Nov 2026): pasting a long list, the plan's cost, warning, what it left out and the
// choice for companies with a report, the groups to start from (the whole S&P 500, a sector, the
// watchlist, the companies without a report, their peers), the folded Up next and Done lists, and the waits: a usage limit that resets by itself, the 5-hour window past 80%, and the
// weekly window past 80%, which asks. A wait an hour or two away may read "tomorrow" late in the
// evening, so the times here allow it.

import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, test, vi } from 'vitest'

import type { LineItem, LinePause, LinePlan, LineState } from '../../shared/protocol'
import { AddMore } from '../home/Composer'
import { LinePaused, LineStrip } from '../home/LineParts'
import { renderApp } from '../test/app'
import { bridge, emit, fail, line, LINE_GROUPS, lineItem, ok } from '../test/bridge'

const field = () => screen.getByRole('combobox', { name: 'Look up a company' })
const plan = () => within(screen.getByRole('group', { name: 'The plan' }))
const companies = () => within(screen.getByRole('list', { name: 'Companies to write' }))
const starts = () => screen.findByRole('group', { name: 'Or start from' })
const tiles = () => Array.from(document.querySelectorAll('.ptiles > div')).map((d) => Array.from(d.children).map((c) => c.textContent).join(' '))
const strip = () => within(screen.getByRole('region', { name: 'Up next' }))

const TYPICAL = { seconds: 240, ai_calls: 34, runs: 20 }
const many = (n: number, from = 0, over: Partial<LineItem> = {}) => Array.from({ length: n }, (_, i) => lineItem(`T${from + i}`, over))
const pause = (over: Partial<LinePause>): LinePause => ({ code: 'USAGE_LIMIT', message: 'Your plan’s usage limit is reached.', reset_at: null, fix_command: null, run_id: null, wait_until: null, used: null, ...over })
const CLOCK = /\d{1,2}:\d{2} [ap]m/

function bigPlan(): LinePlan {
  const items = [...many(210), ...many(2, 210, { official: false })]
  const skipped = [
    ...many(40, 300).map((item) => ({ query: item.ticker, reason: `${item.ticker} has a report from Nov 2.`, kind: 'recent' as const })),
    { query: 'ZZZZ', reason: "No S&P 500 company matches 'ZZZZ'.", kind: 'unknown' as const },
    { query: 'T1', reason: 'T1 is listed twice.', kind: 'twice' as const }
  ]
  return { items, skipped, line: line({ typical: TYPICAL }) }
}

describe('pasting and typing a long list', () => {
  test('a pasted column goes straight in as one check, and tickers with spaces make a list too', async () => {
    const { user } = await renderApp()
    await user.click(field())
    await user.paste('NVDA\nMSFT\r\n\tzz\n')
    expect(field()).toHaveValue('')
    expect(bridge.planLine).toHaveBeenLastCalledWith(['NVDA', 'MSFT', 'zz'], expect.objectContaining({ existing: 'update' }))
    await waitFor(() => expect(companies().getAllByRole('listitem').map((li) => li.querySelector('b')?.textContent)).toEqual(['NVDA', 'MSFT', 'zz']))
    // A paste of one ticker goes in the field as it is, to look up.
    await user.paste('AAPL')
    expect(field()).toHaveValue('AAPL')
    expect(bridge.planLine).toHaveBeenCalledTimes(1)
    await user.clear(field())
    await user.type(field(), 'JPM AAPL{Enter}')
    expect(bridge.planLine).toHaveBeenLastCalledWith(['JPM', 'AAPL'], expect.objectContaining({ existing: 'update' }))
  })

  test('a big list says what it takes, warns about official predictions, and folds', async () => {
    bridge.planLine.mockResolvedValue(ok(bigPlan()))
    const { user } = await renderApp()
    await user.click(field())
    await user.paste('T0, T1')
    expect(await screen.findByRole('button', { name: 'Write 212 reports' })).toBeEnabled()
    expect(tiles()).toEqual(['212 reports', '14 hours about', '7,208 AI calls'])
    expect(screen.getByText(/^Keep your Mac open; Tearsheet keeps it awake until they’re done\. If your plan’s usage runs low, the line waits for it to reset and carries on by itself\. Past 80% of your weekly usage, it asks you first\.$/)).toBeInTheDocument()
    // So long a line says how long it takes, not a clock time.
    expect(screen.getByText(/^Starts now, takes about 14 hours\./)).toBeInTheDocument()
    expect(plan().getByRole('note')).toHaveTextContent(
      'Each first report is an official prediction for 30 days. 210 new ones will be logged. 2 companies were rated in the last 30 days, so they won’t be.'
    )
    // The chips fold after two dozen.
    expect(companies().queryByText('T211')).toBeNull()
    await user.click(companies().getByRole('button', { name: 'and 229 more' }))
    expect(companies().getByText('T211')).toBeInTheDocument()
    await user.click(companies().getByRole('button', { name: 'Show fewer' }))
    expect(companies().queryByText('T211')).toBeNull()
    // What was left out, grouped by why, each group folded; a company listed twice is simply one.
    const left = within(plan().getByRole('group', { name: 'Left out' }))
    expect(left.getByText('1 company wasn’t found')).toBeInTheDocument()
    expect(left.getByText('40 companies have a report from the last 30 days')).toBeInTheDocument()
    expect(left.queryByText(/listed twice/)).toBeNull()
    expect(left.queryByText(/T339/)).toBeNull()
    await user.click(left.getByRole('button', { name: 'Show all 40' }))
    expect(left.getByText(/T339/)).toBeInTheDocument()
    // The choice for companies with a report, Update by default, asks again when it changes.
    expect(plan().getByRole('radio', { name: 'Update what’s out of date' })).toBeChecked()
    await user.click(plan().getByRole('radio', { name: 'Write full reports' }))
    expect(bridge.planLine).toHaveBeenLastCalledWith(['T0', 'T1'], expect.objectContaining({ existing: 'full' }))
    await waitFor(() => expect(plan().getByRole('radio', { name: 'Write full reports' })).toBeChecked())
    await user.click(await screen.findByRole('button', { name: 'Write 212 reports' }))
    expect(bridge.addToLine).toHaveBeenCalledWith(bigPlan().items.map((item) => item.ticker), { existing: 'full' })
  })

  test('full reports that can’t be official say when slots open again, and so does a plan with nothing to write', async () => {
    const next_slots = [{ day: '2026-12-08', count: 20 }]
    const { user } = await renderApp()
    const show = async (answer: LinePlan) => {
      bridge.planLine.mockResolvedValueOnce(ok(answer))
      await user.click(field())
      await user.paste('T0, T1')
      await waitFor(() => expect(screen.queryByText(/Checking/)).toBeNull())
    }
    const clear = () => user.click(screen.getByRole('button', { name: 'Clear' }))
    await show({ items: many(12, 0, { official: false }), skipped: [], line: line() })
    expect(plan().getByRole('note')).toHaveTextContent('None will be a new official prediction: each was rated in the last 30 days.')
    await clear()
    await show({ items: many(2, 0, { kind: 'full', official: false }), skipped: [], line: line(), next_slots })
    expect(plan().getByText(/^None will be a new official prediction: T0 and T1 were rated in the last 30 days; the next 20 open Dec 8/)).toBeInTheDocument()
    await clear()
    await show({ items: many(12, 0, { kind: 'full', official: false }), skipped: [], line: line(), next_slots })
    expect(plan().getByRole('note')).toHaveTextContent(/^None will be a new official prediction: each was rated in the last 30 days; the next 20 open Dec 8/)
    await clear()
    const left = ['T0', 'T1'].map((t) => ({ query: t, reason: `${t} has a report from Nov 2.`, kind: 'has_report' as const }))
    await show({ items: [], skipped: left, line: line(), next_slots })
    expect(plan().getByText('None of these can be written')).toBeInTheDocument()
    expect(plan().getByText(/^The next 20 official slots open Dec 8/)).toBeInTheDocument()
    await clear()
    // Nothing to say without a slot.
    await show({ items: [], skipped: left, line: line(), next_slots: [] })
    expect(plan().queryByText(/official slot/)).toBeNull()
  })
})

describe('the groups to start from', () => {
  test('each is checked before anything starts', async () => {
    const { user } = await renderApp()
    const clear = async () => user.click(await screen.findByRole('button', { name: 'Clear' }))
    for (const [name, group] of [
      [/^Your watchlist\s*4$/, 'watchlist'],
      [/^Peers of your reports\s*57$/, 'peers'],
      [/^Never researched\s*461$/, 'rest'],
      [/^All S&P 500\s*503$/, 'all']
    ] as const) {
      await user.click(within(await starts()).getByRole('button', { name }))
      expect(bridge.planLine).toHaveBeenLastCalledWith([], { group, sector: undefined, existing: 'update' })
      expect(screen.queryByRole('group', { name: 'Or start from' })).toBeNull()
      await clear()
    }
    await user.click(within(await starts()).getByRole('button', { name: 'One sector' }))
    await user.click(within(screen.getByRole('group', { name: 'Sectors' })).getByRole('button', { name: /^Energy\s*22$/ }))
    expect(bridge.planLine).toHaveBeenLastCalledWith([], { group: 'sector', sector: 'Energy', existing: 'update' })
    expect(bridge.addToLine).not.toHaveBeenCalled()
  })

  test('a group that can’t be checked says why, and can be picked again', async () => {
    bridge.planLine.mockResolvedValueOnce(fail('The engine is busy.'))
    const { user } = await renderApp()
    await user.click(within(await starts()).getByRole('button', { name: /All S&P 500/ }))
    expect(await screen.findByRole('alert')).toHaveTextContent('The engine is busy.')
    expect(within(await starts()).getByRole('button', { name: /All S&P 500/ })).toBeInTheDocument()
  })

  test('a group with no one in it, or the same companies as another, is left off', async () => {
    // No report finished yet, an empty watchlist, and no peers without a report.
    bridge.lineGroups.mockResolvedValueOnce(ok({ all: 503, rest: 503, watchlist: 0, peers: 0, sectors: [] }))
    const first = await renderApp()
    expect(within(await starts()).getAllByRole('button').map((b) => b.textContent)).toEqual(['All S&P 500 503'])
    first.unmount()
    // Every company without a report is a peer of one that has one.
    bridge.lineGroups.mockResolvedValueOnce(ok({ ...LINE_GROUPS, rest: 9, peers: 9 }))
    await renderApp()
    expect(within(await starts()).getByRole('button', { name: /Never researched\s*9/ })).toBeInTheDocument()
    expect(within(await starts()).queryByRole('button', { name: /Peers of your reports/ })).toBeNull()
  })

  test('in the run view, a group joins the line being written', async () => {
    const user = userEvent.setup()
    bridge.planLine.mockResolvedValueOnce(ok({ items: many(22), skipped: [], line: line({ typical: TYPICAL }) }))
    const onStartLine = vi.fn(async (): Promise<string | null> => null)
    render(<AddMore line={line({ writing: lineItem('NVDA') })} busy perReport={240} onStartLine={onStartLine} />)
    const open = () => user.click(screen.getByRole('button', { name: 'Add more companies to the line' }))
    await open()
    await user.click(within(await starts()).getByRole('button', { name: 'One sector' }))
    await user.click(within(screen.getByRole('menu', { name: 'Sectors' })).getByRole('menuitem', { name: /Energy/ }))
    await user.click(await screen.findByRole('button', { name: 'Add 22 to the line' }))
    expect(onStartLine).toHaveBeenCalledWith([{ tickers: many(22).map((item) => item.ticker), existing: 'update' }], null)
    await waitFor(() => expect(screen.queryByRole('group', { name: 'The plan' })).toBeNull())
    // One that can't join says why, and stays in the box.
    await open()
    bridge.planLine.mockResolvedValueOnce(ok({ items: many(1), skipped: [], line: line() }))
    onStartLine.mockResolvedValueOnce('The line couldn’t take them.')
    await user.click(within(await starts()).getByRole('button', { name: /All S&P 500/ }))
    await user.click(await screen.findByRole('button', { name: 'Add 1 to the line' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('The line couldn’t take them.')
    expect(companies().getByText('T0')).toBeInTheDocument()
    // Esc empties the box, and again puts it away.
    await user.click(field())
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('group', { name: 'The plan' })).toBeNull()
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('combobox')).toBeNull()
    expect(screen.getByRole('button', { name: 'Add more companies to the line' })).toHaveFocus()
  })
})

const strips = {
  onRemove: vi.fn(),
  onAdd: vi.fn(),
  onCancelAll: vi.fn(),
  onCarryOn: vi.fn(),
  onOpen: vi.fn()
}

describe('a long line on screen', () => {
  test('Up next says how far it has got and folds, and × and Cancel all still work', async () => {
    const user = userEvent.setup()
    const long = line({ writing: lineItem('NVDA', { run_id: 'run-1' }), waiting: many(200), finished: many(37, 500, { outcome: 'ready' }), typical: TYPICAL })
    render(<LineStrip line={long} runId="run-1" perReport={240} {...strips} />)
    expect(strip().getByText('37 of 238 done, about 13 hours left')).toBeInTheDocument()
    const chips = () => within(strip().getByRole('list', { name: 'Waiting' })).getAllByRole('listitem')
    // Fourteen companies, and how many more.
    expect(chips()).toHaveLength(15)
    await user.click(strip().getByRole('button', { name: 'and 186 more' }))
    expect(chips()).toHaveLength(201)
    expect(strip().getByRole('button', { name: 'Show fewer' })).toBeInTheDocument()
    await user.click(strip().getByRole('button', { name: 'Take T150 out of the line' }))
    expect(strips.onRemove).toHaveBeenCalledWith('T150')
    await user.click(strip().getByRole('button', { name: 'Cancel all' }))
    expect(strips.onCancelAll).not.toHaveBeenCalled()
    await user.click(strip().getByRole('button', { name: 'Cancel all' }))
    expect(strips.onCancelAll).toHaveBeenCalled()
  })

  test('a long Done list folds to the latest few', async () => {
    const user = userEvent.setup()
    const done = line({ finished: many(20, 0, { outcome: 'ready', report_id: 'r-1', run_id: 'run-x' }) })
    render(<LineStrip line={done} runId="run-x" perReport={240} {...strips} />)
    const list = within(screen.getByRole('region', { name: 'This line' }))
    expect(list.getAllByRole('listitem')).toHaveLength(8)
    expect(list.getByText('T19')).toBeInTheDocument()
    await user.click(list.getByRole('button', { name: 'Show all 20' }))
    expect(list.getAllByRole('listitem')).toHaveLength(20)
  })

  test('a line waiting for the plan says so, and only the weekly 80% asks', async () => {
    const user = userEvent.setup()
    const at = new Date(Date.now() + 3600_000).toISOString()
    const { rerender } = render(<LineStrip line={line({ waiting: many(3), paused: pause({ code: 'USAGE_HIGH', used: 0.91, wait_until: at, message: 'x' }) })} runId="run-1" perReport={240} {...strips} />)
    expect(strip().getByRole('status')).toHaveTextContent(/^Your plan’s 5-hour usage is at 91%\. Waiting for it to reset at \d{1,2}:\d{2} [ap]m(?: tomorrow)?, so you keep the rest\. The line carries on by itself then\.$/)
    expect(strip().queryByRole('button', { name: 'Add a company' })).toBeNull()
    await user.click(strip().getByRole('button', { name: 'Carry on now' }))
    expect(strips.onCarryOn).toHaveBeenCalledTimes(1)

    rerender(<LineStrip line={line({ waiting: many(3), paused: pause({ code: 'USAGE_WEEK', used: 0.82, message: 'x' }) })} runId="run-1" perReport={240} {...strips} />)
    expect(strip().getByRole('status')).toHaveTextContent('Your plan’s weekly usage is at 82%. Carry on writing the line?')
    await user.click(strip().getByRole('button', { name: 'Carry on' }))
    expect(strips.onCarryOn).toHaveBeenCalledTimes(2)

    rerender(<LineStrip line={line({ waiting: many(3), paused: pause({ code: 'USAGE_LIMIT', run_id: 'run-1', wait_until: at }) })} runId="run-1" perReport={240} {...strips} />)
    // The card above already says what its own report waits for, so the strip doesn't say it again.
    expect(strip().queryByRole('status')).toBeNull()
    expect(strip().getByRole('button', { name: 'Skip it and carry on' })).toBeInTheDocument()
    rerender(<LineStrip line={line({ waiting: many(3), paused: pause({ code: 'USAGE_LIMIT', run_id: 'run-0', wait_until: at }) })} runId="run-1" perReport={240} {...strips} />)
    expect(strip().getByRole('status')).toHaveTextContent(/^Your plan’s usage limit is reached\. Trying again at \d{1,2}:\d{2} [ap]m(?: tomorrow)?\.$/)
  })
})

describe('waiting for the plan, on the home page', () => {
  const at = () => new Date(Date.now() + 2 * 3600_000).toISOString()

  test('past 80% of the week, the line asks before it goes on', async () => {
    const user = userEvent.setup()
    const onCarryOn = vi.fn()
    const waiting = line({ waiting: [lineItem('NVDA'), lineItem('MSFT')], paused: pause({ code: 'USAGE_WEEK', used: 0.82, message: 'x' }) })
    render(<LinePaused line={waiting} onCarryOn={onCarryOn} onClear={vi.fn()} onRemove={vi.fn()} onRecheck={vi.fn()} onCancelAll={vi.fn()} />)
    expect(screen.getByText('Your weekly usage is past 80%')).toBeInTheDocument()
    expect(screen.getByText('Your plan’s weekly usage is at 82%. Carry on writing the line?')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Carry on' }))
    expect(onCarryOn).toHaveBeenCalled()
  })

  test('a wait that ends by itself says when, and a long list is counted', () => {
    const waiting = line({ waiting: many(30), paused: pause({ code: 'USAGE_HIGH', wait_until: at(), used: null }) })
    const { rerender } = render(<LinePaused line={waiting} onCarryOn={vi.fn()} onClear={vi.fn()} onRemove={vi.fn()} onRecheck={vi.fn()} onCancelAll={vi.fn()} />)
    expect(screen.getByText('The line is waiting')).toBeInTheDocument()
    expect(screen.getByText(/^Your plan’s 5-hour usage is close to its limit\. Waiting for it to reset at .*The line carries on by itself then\.$/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'and 16 more' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Carry on now' })).toBeInTheDocument()
    rerender(<LinePaused line={line({ waiting: many(1), paused: pause({ wait_until: at(), reset_at: '3am', run_id: 'run-1' }) })} onCarryOn={vi.fn()} onClear={vi.fn()} onRemove={vi.fn()} onRecheck={vi.fn()} onCancelAll={vi.fn()} />)
    expect(screen.getByText(/^Waiting for your usage limit to reset at .*The line carries on by itself then\.$/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Skip it and carry on' })).toBeInTheDocument()
  })

  test('a line set for later says when it starts, and can start now, lose a company or be cancelled', async () => {
    const user = userEvent.setup()
    const on = { onCarryOn: vi.fn(), onClear: vi.fn(), onRemove: vi.fn() }
    render(<LinePaused line={line({ waiting: many(3), paused: pause({ code: 'SCHEDULED', message: 'x', wait_until: at() }) })} {...on} onRecheck={vi.fn()} onCancelAll={vi.fn()} />)
    expect(screen.getByRole('status')).toHaveTextContent(/^The line starts at \d{1,2}:\d{2} [ap]m(?: tomorrow)?$/)
    expect(screen.getByText('It starts by itself. Keep Tearsheet open; it keeps your Mac awake until then.')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Take T1 out of the line' }))
    expect(on.onRemove).toHaveBeenCalledWith('T1')
    await user.click(screen.getByRole('button', { name: 'Start now' }))
    expect(on.onCarryOn).toHaveBeenCalled()
    await user.click(screen.getByRole('button', { name: 'Cancel all' }))
    await user.click(within(screen.getByRole('group', { name: 'Drop the 3 waiting?' })).getByRole('button', { name: 'Cancel all' }))
    expect(on.onClear).toHaveBeenCalled()
  })

  test('a line whose time passed while Tearsheet was closed says so, and waits to be carried on', () => {
    const message = '3 reports were set to start while Tearsheet was closed.'
    render(<LinePaused line={line({ waiting: many(3), paused: pause({ code: 'REOPENED', message }) })} onCarryOn={vi.fn()} onClear={vi.fn()} onRemove={vi.fn()} onRecheck={vi.fn()} onCancelAll={vi.fn()} />)
    expect(screen.getByRole('status')).toHaveTextContent(/^3 reports were set to start while Tearsheet was closed$/)
    expect(screen.getByRole('button', { name: 'Carry on' })).toBeInTheDocument()
  })
})

describe('a usage limit in a running line', () => {
  test('waits for the reset, and the run view follows when the engine resumes the report', async () => {
    bridge.getLine.mockResolvedValue(ok(line({ writing: lineItem('NVDA', { run_id: 'run-l1' }), waiting: [lineItem('MSFT')] })))
    await renderApp()
    await screen.findByRole('region', { name: 'Report progress' })
    const resetAt = new Date(Date.now() + 3600_000)
    const until = new Date(resetAt.getTime() + 120_000).toISOString()
    emit('run_failed', { run_id: 'run-l1', step: 'narrate', code: 'USAGE_LIMIT', message: 'Your plan’s usage limit is reached.', reset_at: resetAt.toISOString() })
    const waiting: LineState = line({
      finished: [lineItem('NVDA', { run_id: 'run-l1', outcome: 'stopped', code: 'USAGE_LIMIT' })],
      waiting: [lineItem('MSFT')],
      paused: pause({ run_id: 'run-l1', reset_at: resetAt.toISOString(), wait_until: until })
    })
    emit('line_changed', waiting)
    const box = await screen.findByRole('alert')
    expect(box).toHaveTextContent('Paused at your plan’s usage limit.')
    expect(box).toHaveTextContent(CLOCK)
    expect(box).toHaveTextContent(/Waiting for your usage limit to reset at .*\. The line carries on by itself then\. Or resume it now\./)
    expect(box).not.toHaveTextContent('Your usage resets at')
    expect(screen.getByText(/^Paused at the usage limit\. The line picks up at \d{1,2}:\d{2} [ap]m(?: tomorrow)?\.$/)).toBeInTheDocument()
    // The limit has reset: the engine resumes NVDA, and the run view follows it.
    emit('line_changed', line({ writing: lineItem('NVDA', { run_id: 'run-l1' }), waiting: [lineItem('MSFT')] }))
    await waitFor(() => expect(screen.queryByRole('alert')).toBeNull())
    expect(screen.getByRole('region', { name: 'Report progress' })).toBeInTheDocument()
    expect(strip().getByRole('button', { name: 'Add a company' })).toBeInTheDocument()
  })
})
