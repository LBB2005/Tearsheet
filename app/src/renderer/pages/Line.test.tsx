// The line: several reports written one after another. Typing companies with commas on the New
// report page, the check before anything starts (with which will be new official predictions), the
// run view following each report with Up next under it, the Done list at the end, pausing on a
// usage limit, Cancel all, adding a company while a report runs, a line left from last time, and a
// line set to start later.

import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, test, vi } from 'vitest'

import { AddMore } from '../home/Composer'
import { LineStrip } from '../home/LineParts'
import { renderApp, win, writeReport } from '../test/app'
import { bridge, emit, fail, line, lineItem, menu, ok, settings } from '../test/bridge'

const field = () => screen.getByRole('combobox', { name: 'Look up a company' })
const plan = () => within(screen.getByRole('group', { name: 'The plan' }))
const companies = () => within(screen.getByRole('list', { name: 'Companies to write' }))
const strip = () => within(screen.getByRole('region', { name: 'Up next' }))
const receipt = () => within(screen.getByRole('region', { name: 'Report progress' }))
const sidebar = () => within(screen.getByRole('complementary', { name: 'Sidebar' }))

const NVDA = (over = {}) => lineItem('NVDA', { run_id: 'run-l1', ...over })
const MSFT = (over = {}) => lineItem('MSFT', { official: false, ...over })

// Type two companies and a typo, each ended by a comma, and start the line; the engine starts NVDA.
async function startLine() {
  const app = await renderApp()
  await app.user.type(field(), 'nvda, msft, zz,')
  expect(field()).toHaveValue('')
  expect(bridge.searchCompanies).not.toHaveBeenCalledWith(expect.stringContaining(','), expect.anything())
  expect(bridge.planLine.mock.calls.map(([queries]) => queries)).toEqual([['nvda'], ['msft'], ['zz']])
  await app.user.click(await screen.findByRole('button', { name: 'Write 2 reports' }))
  expect(bridge.addToLine).toHaveBeenCalledWith(['NVDA', 'MSFT'], { existing: 'update' })
  emit('line_changed', line({ writing: lineItem('NVDA'), waiting: [MSFT()] }))
  // Step 1's notes come before the engine says which run it is.
  emit('progress', { run_id: 'run-l1', step_name: 'resolve', state: 'started' })
  emit('line_changed', line({ writing: NVDA(), waiting: [MSFT()] }))
  await screen.findByRole('region', { name: 'Report progress' })
  return app
}

describe('several companies at once', () => {
  test('are checked first, saying which will be new official predictions and which were left out', async () => {
    const { user } = await renderApp()
    await user.type(field(), 'nvda, msft, zz,')
    expect(await screen.findByRole('button', { name: 'Write 2 reports' })).toBeEnabled()
    expect(companies().getAllByRole('listitem').map((li) => [li.querySelector('b')?.textContent, li.querySelector('span')?.textContent])).toEqual([
      ['NVDA', 'NVIDIA Corp'],
      ['MSFT', 'Microsoft Corp'],
      ['zz', 'Not found']
    ])
    expect(plan().getByText('1 of these will be a new official prediction in your log. MSFT was rated in the last 30 days, so it won’t be.')).toBeInTheDocument()
    expect(screen.getByText('Keep your Mac open; Tearsheet keeps it awake until they’re done.')).toBeInTheDocument()
    const left = within(plan().getByRole('group', { name: 'Left out' }))
    expect(left.getByText('not in the S&P 500', { exact: false })).toHaveTextContent('zz not in the S&P 500')
    // Nothing to write anyway for one that wasn't found.
    expect(left.queryByRole('button')).toBeNull()
    // No company here has a report, so there is nothing to choose for those that do.
    expect(plan().queryByRole('radiogroup', { name: 'Companies with a report' })).toBeNull()
    await user.click(screen.getByRole('button', { name: 'Clear' }))
    expect(screen.queryByRole('group', { name: 'The plan' })).toBeNull()
    expect(bridge.addToLine).not.toHaveBeenCalled()
  })

  test('none found says so', async () => {
    const { user } = await renderApp()
    await user.type(field(), 'zz, yy,')
    expect(await plan().findByText('None of these can be written')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Write the reports' })).toBeDisabled()
    await user.keyboard('{Meta>}{Enter}{/Meta}')
    expect(bridge.addToLine).not.toHaveBeenCalled()
    expect(bridge.runReport).not.toHaveBeenCalled()
  })

  test('a check or a start that fails says why', async () => {
    const { user } = await renderApp()
    bridge.planLine.mockResolvedValueOnce(fail('The engine is busy.'))
    await user.type(field(), 'nvda,')
    expect(await screen.findByRole('alert')).toHaveTextContent('The engine is busy.')
    expect(screen.queryByRole('list', { name: 'Companies to write' })).toBeNull()
    await user.type(field(), 'nvda, msft,')
    expect(screen.queryByRole('alert')).toBeNull()
    bridge.addToLine.mockResolvedValueOnce(fail('The line is full.'))
    await user.click(await screen.findByRole('button', { name: 'Write 2 reports' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('The line is full.')
    // The companies stay, to try again.
    expect(companies().getAllByRole('listitem')).toHaveLength(2)
  })

  test('one company reads as one report', async () => {
    const { user } = await renderApp()
    await user.type(field(), 'nvda,')
    expect(await screen.findByRole('button', { name: 'Write 1 report' })).toBeInTheDocument()
    expect(plan().getByText('It will be a new official prediction in your log.')).toBeInTheDocument()
    expect(screen.getByText('Keep your Mac open; Tearsheet keeps it awake until it’s done.')).toBeInTheDocument()
  })

  test('set for tonight, go to the engine with the time, and the page stays with the line on it', async () => {
    const { user } = await renderApp()
    await user.type(field(), 'nvda, msft,')
    await screen.findByRole('button', { name: 'Write 2 reports' })
    await user.click(screen.getByRole('radio', { name: /^To(night|morrow night)$/ }))
    await user.click(screen.getByRole('button', { name: 'Schedule 2 reports' }))
    const startAt = bridge.addToLine.mock.calls[0][1]?.startAt as string
    expect(new Date(startAt).getHours()).toBe(23)
    expect(new Date(startAt).getTime()).toBeGreaterThan(Date.now())
    expect(bridge.addToLine).toHaveBeenCalledWith(['NVDA', 'MSFT'], { existing: 'update', startAt })
    // The engine holds the line. The box is empty again, and the line shows over it.
    emit('line_changed', line({ waiting: [NVDA({ run_id: null }), MSFT()], paused: { code: 'SCHEDULED', message: 'x', reset_at: null, fix_command: null, run_id: null, wait_until: startAt } }))
    expect(screen.queryByRole('group', { name: 'The plan' })).toBeNull()
    const held = within(screen.getByRole('region', { name: 'The line' }))
    expect(held.getByRole('status')).toHaveTextContent(/^The line starts at 11:00 pm( tomorrow)?$/)
    expect(sidebar().getByText(/^Starts at 11:00 pm( tomorrow)?$/)).toBeInTheDocument()
    // A company added now joins it, with no time of its own.
    await user.type(field(), 'aapl,')
    expect(await screen.findByText(/^It joins the line that starts at 11:00 pm( tomorrow)?\.$/)).toBeInTheDocument()
    expect(screen.queryByRole('radiogroup', { name: 'When to run' })).toBeNull()
    await user.click(screen.getByRole('button', { name: 'Add 1 to the line' }))
    expect(bridge.addToLine).toHaveBeenLastCalledWith(['AAPL'], { existing: 'update' })
    // Start now starts it early.
    await user.click(held.getByRole('button', { name: 'Start now' }))
    expect(bridge.carryOnLine).toHaveBeenCalled()
  })
})

describe('starting the line', () => {
  test('on a brand-new install, the full safety check starts first and the companies wait for it', async () => {
    bridge.getSettings.mockResolvedValue(ok(settings({ lockdown: {} })))
    const { user } = await renderApp()
    await user.type(field(), 'nvda, msft,')
    await user.click(await screen.findByRole('button', { name: 'Write 2 reports' }))
    expect(bridge.runSafetyCheck).toHaveBeenCalledWith('claude')
    expect(bridge.addToLine).toHaveBeenCalledWith(['NVDA', 'MSFT'], { existing: 'update' })
    expect(bridge.runSafetyCheck.mock.invocationCallOrder[0]).toBeLessThan(bridge.addToLine.mock.invocationCallOrder[0])
  })

  test('a check that won’t start says why, and no company joins', async () => {
    bridge.getSettings.mockResolvedValue(ok(settings({ lockdown: {} })))
    bridge.runSafetyCheck.mockResolvedValue(fail('Tearsheet is grading past predictions first.'))
    const { user } = await renderApp()
    await user.type(field(), 'nvda, msft,')
    await user.click(await screen.findByRole('button', { name: 'Write 2 reports' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Tearsheet is grading past predictions first.')
    expect(bridge.addToLine).not.toHaveBeenCalled()
  })

  test('when only some companies can join, the rest are said on their own', async () => {
    const { user } = await renderApp()
    bridge.planLine.mockResolvedValueOnce(ok({ items: [NVDA({ run_id: null })], skipped: [{ query: 'JPM', reason: 'JPM has a report from Nov 2.', kind: 'recent' }], line: line() }))
    await user.click(field())
    await user.paste('NVDA, JPM')
    bridge.planLine.mockResolvedValueOnce(ok({ items: [lineItem('JPM', { kind: 'full', official: false })], skipped: [], line: line() }))
    await user.click(await plan().findByRole('button', { name: 'Write JPM anyway' }))
    bridge.addToLine.mockResolvedValueOnce(ok({ items: [NVDA({ run_id: null })], skipped: [], line: line({ waiting: [NVDA({ run_id: null })] }) })).mockResolvedValueOnce(fail('The engine is busy.'))
    await user.click(await screen.findByRole('button', { name: 'Write 2 reports' }))
    expect(await screen.findByText('Some companies didn’t join the line')).toBeInTheDocument()
    expect(screen.getByText('The engine is busy.')).toBeInTheDocument()
    expect(screen.queryByRole('group', { name: 'The plan' })).toBeNull()
  })
})

describe('updates in the line', () => {
  const handlers = { onRemove: vi.fn(), onAdd: vi.fn(), onCancelAll: vi.fn(), onCarryOn: vi.fn(), onOpen: vi.fn() }

  test('an update says so after its ticker, waiting and done', () => {
    const waiting = line({ writing: NVDA(), waiting: [MSFT({ kind: 'update', sections: null, calls: 4 }), lineItem('JPM', { kind: 'full' })] })
    const view = render(<LineStrip line={waiting} runId="run-l1" perReport={240} {...handlers} />)
    const chips = within(within(screen.getByRole('region', { name: 'Up next' })).getByRole('list', { name: 'Waiting' }))
    const chip = (ticker: string) => chips.getByText(ticker).closest('li') as HTMLElement
    expect(within(chip('MSFT')).getByText('update')).toBeInTheDocument()
    expect(within(chip('JPM')).queryByText('update')).toBeNull()

    const finished = line({ finished: [NVDA({ outcome: 'ready', report_id: 'r-aapl-2' }), MSFT({ run_id: 'run-l2', kind: 'update', outcome: 'ready', report_id: 'r-msft-1' })] })
    view.rerender(<LineStrip line={finished} runId="run-l2" perReport={240} {...handlers} />)
    const done = within(within(screen.getByRole('region', { name: 'This line' })).getByRole('list', { name: 'How each went' }))
    const row = (ticker: string) => done.getByText(ticker).closest('li') as HTMLElement
    expect(row('MSFT')).toHaveTextContent(/^MSFT\s*update\s*Ready/)
    expect(within(row('NVDA')).queryByText('update')).toBeNull()
  })

  test('in the run view, the choice asks again, says why a check failed, and the button sends it', async () => {
    const user = userEvent.setup()
    const onStartLine = vi.fn(async () => null)
    // Every company has a report.
    bridge.planLine.mockResolvedValue(ok({ items: [MSFT({ kind: 'update', sections: null, calls: 4 })], skipped: [], line: line() }))
    render(<AddMore line={line({ writing: NVDA() })} busy perReport={240} onStartLine={onStartLine} />)
    await user.click(screen.getByRole('button', { name: 'Add more companies to the line' }))
    await user.click(await screen.findByRole('button', { name: /All S&P 500/ }))
    expect(bridge.planLine).toHaveBeenLastCalledWith([], { group: 'all', sector: undefined, existing: 'update' })
    bridge.planLine.mockResolvedValueOnce(fail('SEC isn’t answering right now.'))
    await user.click(await plan().findByRole('radio', { name: 'Leave out' }))
    expect(bridge.planLine).toHaveBeenLastCalledWith([], { group: 'all', sector: undefined, existing: 'leave' })
    expect(await screen.findByRole('alert')).toHaveTextContent('SEC isn’t answering right now.')
    await user.click(plan().getByRole('radio', { name: 'Write full reports' }))
    expect(screen.queryByRole('alert')).toBeNull()
    expect(bridge.planLine).toHaveBeenLastCalledWith([], { group: 'all', sector: undefined, existing: 'full' })
    await waitFor(() => expect(plan().getByRole('radio', { name: 'Write full reports' })).toBeChecked())
    expect(screen.getByText('It starts once the reports before it are done.')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Add 1 to the line' }))
    expect(onStartLine).toHaveBeenCalledWith([{ tickers: ['MSFT'], existing: 'full' }], null)
    // The box goes, and the row is back with the cursor on it.
    await waitFor(() => expect(screen.getByRole('button', { name: 'Add more companies to the line' })).toHaveFocus())
  })
})

describe('the line being written', () => {
  test('the run view follows each report, with Up next under it, and lists them all at the end', async () => {
    const { user } = await startLine()
    expect(receipt().getByText('NVIDIA Corp')).toBeInTheDocument()
    expect(receipt().getByText(/^Writing report 1 of 2, started/)).toBeInTheDocument()
    expect(strip().getByText(/^0 of 2 done, about \d+ min left$/)).toBeInTheDocument()
    expect(sidebar().getByRole('button', { name: /NVDA\s*writing… · 1 waiting/ })).toBeInTheDocument()

    // NVDA is ready: it doesn't open, and the next one starts in its place.
    emit('report_ready', { run_id: 'run-l1', report_id: 'r-aapl-2' })
    expect(await screen.findByText('NVDA is ready')).toBeInTheDocument()
    expect(win()).toHaveClass('on-home')
    expect(bridge.getReport).not.toHaveBeenCalled()
    const done = NVDA({ outcome: 'ready', report_id: 'r-aapl-2' })
    emit('line_changed', line({ finished: [done], writing: lineItem('MSFT', { official: false }) }))
    emit('line_changed', line({ finished: [done], writing: MSFT({ run_id: 'run-l2' }) }))
    expect(await receipt().findByText('Microsoft Corp')).toBeInTheDocument()
    expect(receipt().getByText(/^Writing report 2 of 2, started/)).toBeInTheDocument()
    expect(strip().getByText('This is the last one.')).toBeInTheDocument()

    // The last one waits on the Done card, with the whole line listed under it.
    emit('report_ready', { run_id: 'run-l2', report_id: 'r-msft-1' })
    expect(await receipt().findByRole('button', { name: 'Open the report' })).toBeInTheDocument()
    emit('line_changed', line({ finished: [done, MSFT({ run_id: 'run-l2', outcome: 'ready', report_id: 'r-msft-1' })] }))
    const list = within(screen.getByRole('region', { name: 'This line' }))
    expect(list.getByText('2 reports in this line')).toBeInTheDocument()
    expect(list.getByText('2 ready')).toBeInTheDocument()
    await user.click(list.getByRole('button', { name: 'Open the NVDA report' }))
    await waitFor(() => expect(win()).toHaveClass('on-report'))
    expect(bridge.getReport).toHaveBeenCalledWith('r-aapl-2', expect.anything())
  })

  test('every report being written shows: one in the card, the others under it, each a click away', async () => {
    const { user } = await startLine()
    const two = [NVDA(), MSFT({ run_id: 'run-l2' })]
    emit('line_changed', line({ writing: two[0], together: two, side_by_side: 4, waiting: [lineItem('AAPL')] }))
    emit('progress', { run_id: 'run-l2', step_name: 'resolve', state: 'done' })
    emit('progress', { run_id: 'run-l2', step_name: 'fetch', state: 'started' })
    const beside = () => within(screen.getByRole('region', { name: 'Also being written' }))
    expect(receipt().getByText('NVIDIA Corp')).toBeInTheDocument()
    expect(screen.getByText('2 reports at a time. 1 more is on the line after these.')).toBeInTheDocument()
    expect(beside().getByRole('button', { name: 'Show the MSFT report' })).toHaveTextContent('Gather the data')
    expect(beside().getByRole('progressbar', { name: 'MSFT progress' })).toBeInTheDocument()

    // A click swaps them, and neither loses what is known of it.
    await user.click(beside().getByRole('button', { name: 'Show the MSFT report' }))
    expect(receipt().getByText('Microsoft Corp')).toBeInTheDocument()
    expect(receipt().getByText(/^Writing report 2 of 3, started/)).toBeInTheDocument()
    expect(beside().getByRole('button', { name: 'Show the NVDA report' })).toBeInTheDocument()

    // The one on show finishes: the view moves to the one still being written.
    emit('report_ready', { run_id: 'run-l2', report_id: 'r-msft-1' })
    emit('line_changed', line({ finished: [MSFT({ run_id: 'run-l2', outcome: 'ready', report_id: 'r-msft-1' })], writing: two[0], together: [two[0]] }))
    expect(await receipt().findByText('NVIDIA Corp')).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Also being written' })).toBeNull()
    expect(bridge.getReport).not.toHaveBeenCalled()
  })

  test('a report beside the one on show that pauses the line takes the view, with Resume', async () => {
    const { user } = await startLine()
    const two = [NVDA(), MSFT({ run_id: 'run-l2' })]
    emit('line_changed', line({ writing: two[0], together: two, waiting: [lineItem('AAPL')] }))
    const stop = { step: 'narrate', code: 'USAGE_LIMIT', message: 'You’ve hit your limit.', resumable: true }
    emit('run_failed', { run_id: 'run-l2', ...stop })
    const paused = { code: 'USAGE_LIMIT', message: 'You’ve hit your limit.', reset_at: null, fix_command: null, run_id: 'run-l2', wait_until: null, used: null }
    emit('line_changed', line({ finished: [MSFT({ run_id: 'run-l2', outcome: 'stopped' })], writing: two[0], together: [two[0]], waiting: [lineItem('AAPL')], paused }))
    // The other meets the same limit: the one that paused the line keeps the view.
    emit('run_failed', { run_id: 'run-l1', ...stop })
    emit('line_changed', line({ finished: [MSFT({ run_id: 'run-l2', outcome: 'stopped' }), NVDA({ outcome: 'stopped' })], waiting: [lineItem('AAPL')], paused }))
    expect(receipt().getByText('Microsoft Corp')).toBeInTheDocument()
    await user.click(receipt().getByRole('button', { name: 'Resume now' }))
    expect(bridge.resume).toHaveBeenCalledWith('run-l2')
  })

  test('a last report that failed before the line named it stops the view too', async () => {
    await startLine()
    emit('run_failed', { run_id: 'run-l2', step: null, code: 'ENGINE_ERROR', message: 'A filing couldn’t be read.' })
    const ready = NVDA({ outcome: 'ready', report_id: 'r-aapl-2' })
    emit('report_ready', { run_id: 'run-l1', report_id: 'r-aapl-2' })
    emit('line_changed', line({ finished: [ready], writing: MSFT({ run_id: 'run-l2' }), together: [MSFT({ run_id: 'run-l2' })] }))
    expect(await receipt().findByText('Microsoft Corp')).toBeInTheDocument()
    emit('line_changed', line({ finished: [ready, MSFT({ run_id: 'run-l2', outcome: 'failed', code: 'ENGINE_ERROR', message: 'A filing couldn’t be read.' })] }))
    expect(await receipt().findByText('A filing couldn’t be read.', { exact: false })).toBeInTheDocument()
    expect(receipt().queryByText(/^Writing report/)).toBeNull()
  })

  test('Cancel all with several being written says so, and none of them opens after', async () => {
    const { user } = await startLine()
    const two = [NVDA(), MSFT({ run_id: 'run-l2' })]
    emit('line_changed', line({ writing: two[0], together: two, waiting: [lineItem('AAPL')] }))
    await user.click(strip().getByRole('button', { name: 'Cancel all' }))
    expect(strip().getByRole('group', { name: 'Stop these 2 reports and drop the 1 waiting?' })).toBeInTheDocument()
    await user.click(strip().getByRole('button', { name: 'Cancel all' }))
    expect(await screen.findByText(/^The reports being written were stopped/)).toBeInTheDocument()
    emit('line_changed', line())
    emit('report_ready', { run_id: 'run-l2', report_id: 'r-msft-1' })
    expect(win()).toHaveClass('on-home')
    expect(bridge.getReport).not.toHaveBeenCalled()
  })

  test('× takes a company out of the line, and Cancel all stops it', async () => {
    const { user } = await startLine()
    await user.click(strip().getByRole('button', { name: 'Take MSFT out of the line' }))
    expect(bridge.removeFromLine).toHaveBeenCalledWith('MSFT')
    // Cancel all asks first, in place; Esc takes the question back.
    await user.click(strip().getByRole('button', { name: 'Cancel all' }))
    expect(bridge.clearLine).not.toHaveBeenCalled()
    expect(strip().getByRole('group', { name: /^Stop this report and drop the \d+ waiting\?$/ })).toBeInTheDocument()
    await user.keyboard('{Escape}')
    expect(strip().queryByRole('group', { name: /^Stop this report/ })).toBeNull()
    await user.click(strip().getByRole('button', { name: 'Cancel all' }))
    await user.click(strip().getByRole('button', { name: 'Cancel all' }))
    expect(bridge.clearLine).toHaveBeenCalled()
    expect(await screen.findByText('Cancelled the line')).toBeInTheDocument()
    emit('line_changed', line())
    await waitFor(() => expect(field()).toBeInTheDocument())
    // The stopped report that saves anyway doesn't open.
    emit('report_ready', { run_id: 'run-l1', report_id: 'r-aapl-2' })
    expect(win()).toHaveClass('on-home')
  })

  test('Cancel run stops only the report being written', async () => {
    const { user } = await startLine()
    await user.click(screen.getByRole('button', { name: 'Cancel run' }))
    await user.click(screen.getByRole('button', { name: 'Cancel run' }))
    expect(bridge.cancel).toHaveBeenCalledWith('run-l1')
    expect(await screen.findByText('No report was saved. The next one in the line is starting.')).toBeInTheDocument()
  })

  test('a usage limit pauses the line; Resume carries on, or skip past the stopped report', async () => {
    const { user } = await startLine()
    emit('run_failed', { run_id: 'run-l1', step: 'narrate', code: 'USAGE_LIMIT', message: 'Your plan’s usage limit is reached.', reset_at: '2026-11-08T03:00:00Z', resumable: true })
    emit('line_changed', line({ finished: [NVDA({ outcome: 'stopped', code: 'USAGE_LIMIT' })], waiting: [MSFT()], paused: { code: 'USAGE_LIMIT', message: 'Your plan’s usage limit is reached.', reset_at: null, fix_command: null, run_id: 'run-l1' } }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Paused at your plan’s usage limit. Your plan’s usage limit is reached.')
    expect(strip().getByText('The line is paused. Resume carries on with this report, then the one waiting.')).toBeInTheDocument()
    expect(strip().queryByRole('button', { name: 'Add a company' })).toBeNull()
    await user.click(screen.getByRole('button', { name: 'Resume now' }))
    expect(bridge.resume).toHaveBeenCalledWith('run-l1')
    emit('run_failed', { run_id: 'run-new', step: 'narrate', code: 'USAGE_LIMIT', message: 'Still limited.', resumable: true })
    await user.click(await strip().findByRole('button', { name: 'Skip it and carry on' }))
    expect(bridge.carryOnLine).toHaveBeenCalled()
  })

  test('a report that failed part-way pauses the line without Resume; Start again carries on with it first', async () => {
    // SEC blocked part-way: the run can’t resume, so the engine names no run in the pause, and
    // Carry on writes the company again before the rest (UI sweep, 15 Nov 2026, #2).
    const { user } = await startLine()
    emit('run_failed', { run_id: 'run-l1', step: 'fetch', code: 'SEC_BLOCKED', message: 'SEC refused the request.', resumable: false })
    emit('line_changed', line({ finished: [NVDA({ outcome: 'failed', code: 'SEC_BLOCKED', resumable: false })], waiting: [MSFT()], paused: { code: 'SEC_BLOCKED', message: 'SEC refused the request.', reset_at: null, fix_command: null, run_id: null } }))
    expect(await strip().findByText('The line is paused. Carry on starts NVDA again, then the one waiting.')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Resume' })).toBeNull()
    expect(strip().queryByRole('button', { name: 'Skip it and carry on' })).toBeNull()
    await user.click(within(screen.getByRole('alert')).getByRole('button', { name: 'Start again' }))
    expect(bridge.carryOnLine).toHaveBeenCalled()
    expect(screen.queryByRole('dialog')).toBeNull() // already in the line: no Refresh confirm
    expect(bridge.addToLine).toHaveBeenCalledTimes(1) // the line's own start, not again
    expect(bridge.resume).not.toHaveBeenCalled()
  })

  test('a problem with one company moves on to the next, without leaving the page you’re on', async () => {
    await startLine()
    menu('settings')
    emit('run_failed', { run_id: 'run-l1', step: 'fetch', code: 'ENGINE_ERROR', message: 'A filing couldn’t be read.' })
    expect(await screen.findByText('NVDA stopped')).toBeInTheDocument()
    expect(screen.getByText('A filing couldn’t be read. The next one is starting.')).toBeInTheDocument()
    expect(win()).toHaveClass('on-settings')
    // A company the engine couldn't start at all says so too.
    emit('line_changed', line({ finished: [NVDA({ outcome: 'failed' }), lineItem('ZZ', { outcome: 'failed', message: 'No S&P 500 company matches.' })], waiting: [MSFT()] }))
    expect(await screen.findByText('ZZ didn’t start')).toBeInTheDocument()
  })

  test('the last report ready while you’re elsewhere says the line is done', async () => {
    await startLine()
    emit('line_changed', line({ finished: [NVDA({ outcome: 'ready' })], writing: MSFT({ run_id: 'run-l2' }) }))
    menu('settings')
    emit('report_ready', { run_id: 'run-l2', report_id: 'r-msft-1' })
    expect(await screen.findByText('The line is done')).toBeInTheDocument()
    expect(win()).toHaveClass('on-settings')
  })
})

describe('adding to the line while a report is written', () => {
  test('a company picked in the look-up box joins the line, and Add a company does the same', async () => {
    const { user } = await renderApp()
    await writeReport(user, 'AAPL')
    await screen.findByRole('region', { name: 'Report progress' })
    bridge.addToLine.mockResolvedValueOnce(ok({ items: [lineItem('NVDA')], skipped: [], line: line({ waiting: [lineItem('NVDA')] }) }))
    menu('lookup')
    await user.keyboard('n')
    const box = within(await screen.findByRole('dialog', { name: 'Look up a company' }))
    await user.click(await box.findByRole('button', { name: /NVDA/ }))
    expect(bridge.addToLine).toHaveBeenCalledWith(['NVDA'])
    expect(await screen.findByText('NVDA is in the line')).toBeInTheDocument()
    expect(screen.getByText('It starts when this report is done.')).toBeInTheDocument()

    // Up next shows under the report already running, and its Add a company joins any company.
    emit('line_changed', line({ waiting: [lineItem('NVDA')] }))
    expect(strip().getByText('Up next')).toBeInTheDocument()
    bridge.addToLine.mockResolvedValueOnce(ok({ items: [lineItem('MSFT')], skipped: [], line: line({ waiting: [lineItem('NVDA'), lineItem('MSFT')] }) }))
    await user.click(strip().getByRole('button', { name: 'Add a company' }))
    await user.keyboard('ms')
    const again = within(await screen.findByRole('dialog', { name: 'Look up a company' }))
    await user.click(await again.findByRole('button', { name: /MSFT/ }))
    expect(bridge.addToLine).toHaveBeenLastCalledWith(['MSFT'])
    expect(await screen.findByText('2 waiting. It starts when the ones before it are done.')).toBeInTheDocument()
    expect(win()).toHaveClass('on-home')
  })

  test('during a safety check, the company waits for the check, and the toast says so', async () => {
    const { user } = await renderApp()
    emit('safety_progress', { tool: 'claude', n: 3, total: 25 })
    menu('settings')
    menu('lookup')
    await user.keyboard('n')
    const box = within(await screen.findByRole('dialog', { name: 'Look up a company' }))
    await user.click(await box.findByRole('button', { name: /NVDA/ }))
    expect(bridge.runReport).not.toHaveBeenCalled()
    expect(bridge.addToLine).toHaveBeenCalledWith(['NVDA'])
    expect(await screen.findByText('NVDA is in the line')).toBeInTheDocument()
    expect(screen.getByText('It starts when the safety check finishes.')).toBeInTheDocument()
  })

  test('a company that can’t join says why', async () => {
    const { user } = await renderApp()
    await writeReport(user, 'AAPL')
    await screen.findByRole('region', { name: 'Report progress' })
    bridge.addToLine.mockResolvedValueOnce(ok({ items: [], skipped: [{ query: 'NVDA', reason: 'NVDA is already in the line.', kind: 'in_line' }], line: line() }))
    menu('lookup')
    await user.keyboard('n')
    const box = within(await screen.findByRole('dialog', { name: 'Look up a company' }))
    await user.click(await box.findByRole('button', { name: /NVDA/ }))
    expect(await screen.findByText('NVDA is already in the line.')).toBeInTheDocument()
  })
})

describe('a line left from last time', () => {
  const reopened = () =>
    line({ waiting: [lineItem('NVDA'), lineItem('MSFT')], paused: { code: 'REOPENED', message: '2 reports were waiting when Tearsheet closed.', reset_at: null, fix_command: null, run_id: null } })

  test('after an engine restart mid-line, the line is read again once the engine is back', async () => {
    const { user } = await renderApp()
    emit('line_changed', line({ writing: NVDA(), waiting: [MSFT()] }))
    emit('progress', { run_id: 'run-l1', step_name: 'resolve', state: 'done' })
    emit('engine_restarted', { run_id: 'run-l1' })
    // The restarted engine has the line paused (batch.py ReportLine.loads) and sends no line_changed.
    bridge.getLine.mockResolvedValue(ok(reopened()))
    emit('hello', { engine_version: 'x', protocol_version: 12 })
    await user.click(screen.getByRole('button', { name: /New report/ }))
    expect(await screen.findByText('2 reports were waiting when Tearsheet closed')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Carry on' })).toBeInTheDocument()
  })

  test('waits at the top of the home page to be carried on or cleared', async () => {
    bridge.getLine.mockResolvedValue(ok(reopened()))
    const { user } = await renderApp()
    expect(await screen.findByText('2 reports were waiting when Tearsheet closed')).toBeInTheDocument()
    const held = within(screen.getByRole('region', { name: 'The line' }))
    expect(within(held.getByRole('list', { name: 'Waiting' })).getAllByRole('listitem').map((li) => li.textContent)).toEqual(['NVDA', 'MSFT'])
    await user.click(held.getByRole('button', { name: 'Take MSFT out of the line' }))
    expect(bridge.removeFromLine).toHaveBeenCalledWith('MSFT')
    await user.click(held.getByRole('button', { name: 'Carry on' }))
    expect(bridge.carryOnLine).toHaveBeenCalled()
    await user.click(held.getByRole('button', { name: 'Cancel all' }))
    expect(bridge.clearLine).not.toHaveBeenCalled()
    expect(screen.getByRole('group', { name: 'Drop the 2 waiting?' })).toBeInTheDocument()
    await user.click(held.getByRole('button', { name: 'Cancel all' }))
    expect(bridge.clearLine).toHaveBeenCalled()
    emit('line_changed', line())
    await waitFor(() => expect(screen.queryByText('2 reports were waiting when Tearsheet closed')).toBeNull())
  })

  test('a line paused by a usage limit shows at the top, and a new list just joins it', async () => {
    bridge.getLine.mockResolvedValue(
      ok(line({ waiting: [lineItem('NVDA')], finished: [lineItem('AAPL', { outcome: 'stopped', run_id: 'run-a' })], paused: { code: 'USAGE_LIMIT', message: 'Your plan’s usage limit is reached.', reset_at: null, fix_command: null, run_id: 'run-a' } }))
    )
    const { user } = await renderApp()
    expect(await screen.findByText('The line is paused')).toBeInTheDocument()
    expect(screen.getByText('Your plan’s usage limit is reached. 1 report is waiting.')).toBeInTheDocument()
    await user.type(field(), 'msft,')
    expect(await screen.findByText('The line is paused. It starts once it carries on.')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Add 1 to the line' }))
    expect(bridge.addToLine).toHaveBeenCalledWith(['MSFT'], { existing: 'update' })
    await waitFor(() => expect(screen.queryByRole('group', { name: 'The plan' })).toBeNull())
    expect(field()).toHaveValue('')
  })

  test('a line part-way through when the window opens is followed', async () => {
    bridge.getLine.mockResolvedValue(ok(line({ writing: NVDA(), waiting: [MSFT()] })))
    await renderApp()
    expect(await screen.findByRole('region', { name: 'Report progress' })).toBeInTheDocument()
    expect(receipt().getByText(/^Writing report 1 of 2, started/)).toBeInTheDocument()
    expect(strip().getByText('MSFT')).toBeInTheDocument()
  })

  const pausedBy = (code: string, message: string) => line({ waiting: [lineItem('NVDA')], paused: { code, message, reset_at: null, fix_command: null, run_id: null } })

  test('a line the stopped safety check paused offers only the check again or Cancel all', async () => {
    bridge.getLine.mockResolvedValue(ok(pausedBy('SAFETY_CHECK_STOPPED', 'You stopped the safety check.')))
    const { user } = await renderApp()
    expect(await screen.findByText('The line is paused')).toBeInTheDocument()
    expect(screen.getByText('You stopped the safety check. Reports wait until it passes. 1 report is waiting.')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Carry on' })).toBeNull()
    await user.click(screen.getByRole('button', { name: 'Run it again' }))
    expect(bridge.runSafetyCheck).toHaveBeenCalledWith('claude')
    // While the check runs, the report waits for it; a pass carries the line on by itself.
    expect(await screen.findByText('1 report starts when the safety check finishes (0 of 25)')).toBeInTheDocument()
    emit('safety_done', { tool: 'claude', passed: false, finished: false, reason: 'You stopped the safety check.' })
    await user.click(await screen.findByRole('button', { name: 'Cancel all' }))
    await user.click(screen.getByRole('button', { name: 'Cancel all' }))
    expect(bridge.clearLine).toHaveBeenCalled()
    expect(await screen.findByText('Cancelled the line')).toBeInTheDocument()
  })

  test('a check that couldn’t finish says why, and one that won’t start again says so', async () => {
    bridge.getLine.mockResolvedValue(ok(pausedBy('SAFETY_CHECK_UNFINISHED', 'The check couldn’t finish: you hit your usage limit')))
    bridge.runSafetyCheck.mockResolvedValue(fail('A report is running.'))
    const { user } = await renderApp()
    expect(await screen.findByText('The safety check couldn’t finish: you hit your usage limit. 1 report is waiting.')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Run it again' }))
    expect(await screen.findByText('The safety check didn’t start')).toBeInTheDocument()
    expect(screen.getByText('A report is running.')).toBeInTheDocument()
  })

  test('a line a failed check paused gives the check’s reason, waits while it runs again, and carries on after a pass', async () => {
    bridge.getLine.mockResolvedValue(ok(pausedBy('LOCKDOWN_FAILED', 'Claude Code is blocked because its lock-down check failed.')))
    const { user } = await renderApp()
    expect(await screen.findByText('Claude Code is blocked because its lock-down check failed. 1 report is waiting.')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Run it again' }))
    // A failed check's pause stays while it runs again: its report waits for Resume or Carry on.
    expect(await screen.findByRole('button', { name: 'Checking…' })).toBeDisabled()
    emit('safety_done', { tool: 'claude', passed: false, finished: true, reason: 'It read a file.' })
    expect(await screen.findByText('It read a file. 1 report is waiting.')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Run it again' }))
    emit('safety_done', { tool: 'claude', passed: true, finished: true })
    await user.click(await screen.findByRole('button', { name: 'Carry on' }))
    expect(bridge.carryOnLine).toHaveBeenCalled()
  })

  test('under the run view, a safety pause hides Skip it and carry on, and offers the check', async () => {
    bridge.getLine.mockResolvedValue(ok(line({ writing: NVDA(), waiting: [MSFT()] })))
    const { user } = await renderApp()
    await screen.findByRole('region', { name: 'Report progress' })
    emit('line_changed', line({ finished: [NVDA({ outcome: 'ready', report_id: 'r-aapl-2' })], waiting: [MSFT()], paused: { code: 'SAFETY_CHECK_STOPPED', message: 'You stopped the safety check.', reset_at: null, fix_command: null, run_id: null } }))
    expect(strip().getByText('You stopped the safety check. Reports wait until it passes.')).toBeInTheDocument()
    expect(strip().queryByRole('button', { name: 'Skip it and carry on' })).toBeNull()
    await user.click(strip().getByRole('button', { name: 'Run it again' }))
    expect(bridge.runSafetyCheck).toHaveBeenCalledWith('claude')
    // While it runs, there is nothing to press but Cancel all.
    expect(strip().queryByRole('button', { name: 'Run it again' })).toBeNull()
    expect(strip().getByRole('button', { name: 'Cancel all' })).toBeInTheDocument()
  })

  test('a carry on or clear the engine refuses says so', async () => {
    bridge.getLine.mockResolvedValue(ok(reopened()))
    bridge.carryOnLine.mockResolvedValue(fail('No.'))
    bridge.clearLine.mockResolvedValue(fail('No.'))
    const { user } = await renderApp()
    await user.click(await screen.findByRole('button', { name: 'Carry on' }))
    expect(await screen.findByText('The line didn’t carry on')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Cancel all' }))
    await user.click(screen.getByRole('button', { name: 'Cancel all' }))
    expect(await screen.findByText('The line didn’t clear')).toBeInTheDocument()
  })
})
