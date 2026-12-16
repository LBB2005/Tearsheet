// The home page (New report): the look-up field, the companies to try or reopen, the problems at
// the top, and what happens once a report starts: the run view, its steps, Cancel and Resume, and
// the report opening when it is ready. Also the look-up box (⌘K) on the other pages.

import { act, screen, waitFor, within } from '@testing-library/react'
import { describe, expect, test, vi } from 'vitest'

import { FAILURES } from '../../shared/install'
import type { LineItem, LinePlan } from '../../shared/protocol'
import { renderApp, win } from '../test/app'
import { bridge, emit, endInstall, fail, inState, line, LINE_GROUPS, lineItem, menu, ok, progress, settings, TOOLS } from '../test/bridge'

const field = () => screen.getByRole('combobox', { name: 'Look up a company' })
const hits = () => within(screen.getByRole('listbox', { name: 'Companies' }))
const toolbarTitle = () => document.querySelector('.top .ttl')?.textContent

describe('the look-up field', () => {
  test('searches as you type, and the arrows move through the companies', async () => {
    const { user } = await renderApp()
    expect(field()).toHaveFocus()
    await user.type(field(), 'a')
    expect(bridge.searchCompanies).toHaveBeenLastCalledWith('a', 5)
    expect(await hits().findByRole('option', { name: /AAPL/ })).toHaveAttribute('aria-selected', 'true')
    expect(hits().getByText('Report from Nov 5')).toBeInTheDocument()
    expect(hits().getByText('Peers: the S&P 500’s Information Technology companies')).toBeInTheDocument()

    await user.clear(field())
    await user.type(field(), 'n')
    expect(await hits().findByRole('option', { name: /NVDA/ })).toBeInTheDocument()
    expect(hits().getByText('New report')).toBeInTheDocument()

    await user.clear(field())
    bridge.searchCompanies.mockResolvedValueOnce(ok([]))
    await user.type(field(), 'zz')
    expect(await screen.findByText('No S&P 500 company matches “zz”. Tearsheet covers the S&P 500 only.')).toBeInTheDocument()
    await user.keyboard('{Escape}')
    expect(field()).toHaveValue('')
  })

  test('Return starts a report on the company picked, and the run view takes the page', async () => {
    const { user } = await renderApp()
    bridge.searchCompanies.mockResolvedValue(ok([
      { ticker: 'NVDA', name: 'NVIDIA Corp', sector: null, cik: 1045810, report_id: null, report_date: null },
      { ticker: 'NFLX', name: 'Netflix', sector: null, cik: 1065280, report_id: null, report_date: null }
    ]))
    await user.type(field(), 'n')
    await hits().findByRole('option', { name: /NFLX/ })
    await user.keyboard('{ArrowDown}')
    expect(hits().getByRole('option', { name: /NFLX/ })).toHaveAttribute('aria-selected', 'true')
    await user.keyboard('{ArrowDown}{ArrowUp}{ArrowUp}{ArrowUp}')
    expect(hits().getByRole('option', { name: /NFLX/ })).toHaveAttribute('aria-selected', 'true')
    await user.keyboard('{Enter}')
    expect(bridge.runReport).toHaveBeenCalledWith('NFLX')
    expect(await screen.findByRole('region', { name: 'Report progress' })).toBeInTheDocument()
    expect(toolbarTitle()).toBe('NFLXWriting the report, about 5 min left')
  })

  test('the list stays on screen while the next answer comes, and closes when the field loses the cursor', async () => {
    const { user } = await renderApp()
    await user.type(field(), 'n')
    const box = await screen.findByRole('listbox', { name: 'Companies' })
    // The next letter's answer hasn't come yet: the same list stays, with the last answer in it.
    let answer: (v: Awaited<ReturnType<typeof bridge.searchCompanies>>) => void = () => undefined
    bridge.searchCompanies.mockImplementationOnce(() => new Promise((resolve) => (answer = resolve)))
    await user.type(field(), 'v')
    expect(screen.getByRole('listbox', { name: 'Companies' })).toBe(box)
    expect(within(box).getByRole('option', { name: /NVDA/ })).toBeInTheDocument()
    await act(async () => answer(ok([])))
    expect(screen.getByRole('listbox', { name: 'Companies' })).toBe(box)
    // Elsewhere: it closes, and comes back with the cursor.
    await user.click(screen.getByRole('heading', { name: 'Which company today?' }))
    expect(screen.queryByRole('listbox')).toBeNull()
    expect(field()).toHaveAttribute('aria-expanded', 'false')
    await user.click(field())
    expect(screen.getByRole('listbox', { name: 'Companies' })).toBeInTheDocument()
  })

  test('Return pressed before the look-up answers starts the first company it finds', async () => {
    const { user } = await renderApp()
    await user.type(field(), 'nvd')
    await screen.findByRole('listbox', { name: 'Companies' })
    let answer: (v: Awaited<ReturnType<typeof bridge.searchCompanies>>) => void = () => undefined
    bridge.searchCompanies.mockImplementationOnce(() => new Promise((resolve) => (answer = resolve)))
    await user.type(field(), 'a{Enter}')
    expect(bridge.runReport).not.toHaveBeenCalled()
    await act(async () => answer(ok([{ ticker: 'NVDA', name: 'NVIDIA Corp', sector: null, cik: 1045810, report_id: null, report_date: null }])))
    // Only the answer for the text Return was pressed on counts.
    await waitFor(() => expect(bridge.runReport).toHaveBeenCalledWith('NVDA'))
  })

  test('a Return cancelled with Esc starts nothing later, when the same text is typed again', async () => {
    const { user } = await renderApp()
    await user.type(field(), 'nvd')
    await screen.findByRole('listbox', { name: 'Companies' })
    let answer: (v: Awaited<ReturnType<typeof bridge.searchCompanies>>) => void = () => undefined
    bridge.searchCompanies.mockImplementationOnce(() => new Promise((resolve) => (answer = resolve)))
    await user.type(field(), 'a{Enter}{Escape}')
    await act(async () => answer(ok([{ ticker: 'NVDA', name: 'NVIDIA Corp', sector: null, cik: 1045810, report_id: null, report_date: null }])))
    expect(bridge.runReport).not.toHaveBeenCalled()
    // Later, typed again just to look at it.
    await user.type(field(), 'nvda')
    await screen.findByRole('listbox', { name: 'Companies' })
    await act(async () => new Promise((r) => setTimeout(r, 50)))
    expect(bridge.runReport).not.toHaveBeenCalled()
  })

  test('a report that doesn’t start says why in the field’s place', async () => {
    const { user } = await renderApp()
    bridge.runReport.mockResolvedValue(fail('busy', 'GRADING_IN_PROGRESS'))
    await user.type(field(), 'a')
    await user.click(await hits().findByRole('option', { name: /AAPL/ }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Tearsheet is grading past predictions first. Try again in a few minutes.')
    expect(screen.queryByRole('listbox')).toBeNull()
    await user.type(field(), 'p')
    expect(screen.queryByRole('alert')).toBeNull()
  })

  test('a look-up that fails says so', async () => {
    const { user } = await renderApp()
    bridge.searchCompanies.mockResolvedValue(fail('The company list didn’t load.'))
    await user.type(field(), 'x')
    expect(await screen.findByText('The company list didn’t load.')).toBeInTheDocument()
  })
})

describe('below the field', () => {
  test('a new user is offered four companies to try', async () => {
    bridge.listCompanies.mockResolvedValue(ok([]))
    const { user } = await renderApp()
    expect(await screen.findByText('Try')).toBeInTheDocument()
    expect(screen.getByText('Your reports will show here.')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Costco' }))
    expect(bridge.runReport).toHaveBeenCalledWith('COST')
  })

  test('a returning user gets their recent companies, which open their reports', async () => {
    const { user } = await renderApp()
    const recent = screen.getByText('Recent').parentElement as HTMLElement
    await user.click(within(recent).getByRole('button', { name: /MSFT/ }))
    expect(win()).toHaveClass('on-report')
    await waitFor(() => expect(bridge.getReport).toHaveBeenCalledWith('r-msft-1', expect.objectContaining({ view: 'summary' })))
  })

  test('“Since you were last here” offers to add a missing FRED key, with FRED’s notice and terms', async () => {
    bridge.getSettings.mockResolvedValue(ok(settings({ keys: { massive: 'set', fred: 'missing' } })))
    const { user } = await renderApp()
    expect(await screen.findByText('Since you were last here')).toBeInTheDocument()
    expect(screen.getByText('A FRED key is optional and free, and takes about 2 minutes to get.')).toBeInTheDocument()
    expect(screen.getByText(/^This product uses the FRED® API but is not endorsed or certified by the Federal Reserve Bank of St\. Louis\./)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'FRED’s terms' }))
    expect(bridge.openExternal).toHaveBeenCalledWith('https://fred.stlouisfed.org/docs/api/terms_of_use.html')
    await user.click(screen.getByRole('button', { name: 'Add key' }))
    expect(win()).toHaveClass('on-settings')
    expect(screen.getByRole('heading', { level: 2 })).toHaveTextContent('Data keys')
  })
})

describe('several companies with a report', () => {
  const card = () => within(screen.getByRole('group', { name: 'Several reports' }))
  // Update entries as the engine plans them: whatever is out of date at their turn.
  const update = (ticker: string, over: Partial<LineItem> = {}) => lineItem(ticker, { kind: 'update', sections: null, statuses: [], calls: 4, calls_max: 4, official: false, ...over })
  const UPDATES: LinePlan = {
    items: [update('NVDA'), update('MSFT')],
    skipped: [{ query: 'JPM', reason: 'JPM is up to date.', kind: 'up_to_date' }],
    line: line(),
    next_slots: [{ day: '2026-12-08', count: 2 }]
  }
  const FULL: LinePlan = { items: ['NVDA', 'MSFT', 'JPM'].map((t) => lineItem(t, { kind: 'full', official: false })), skipped: [], line: line(), next_slots: [] }
  const LEAVE: LinePlan = { items: [], skipped: ['NVDA', 'MSFT', 'JPM'].map((t) => ({ query: t, reason: `${t} has a report from Nov 2.`, kind: 'has_report' as const })), line: line(), next_slots: [] }
  // A plan whose answer the test gives when it likes, as a long SEC check would.
  const held = () => {
    let answer: (plan: LinePlan) => void = () => {}
    bridge.planLine.mockImplementationOnce(() => new Promise((resolve) => (answer = (plan) => resolve(ok(plan)))))
    return (plan: LinePlan) => act(async () => answer(plan))
  }

  test('the plan card offers update, full or leave out, update first', async () => {
    bridge.planLine.mockResolvedValue(ok(UPDATES))
    const { user } = await renderApp()
    await user.type(field(), 'nvda, msft, jpm{Enter}')
    expect(bridge.planLine).toHaveBeenLastCalledWith(['nvda', 'msft', 'jpm'], { group: undefined, sector: undefined, existing: 'update' })
    expect(await card().findByText('Update 2 reports, one after another?')).toBeInTheDocument()
    // Two updates of 4 calls, with no typical report yet: 2 × (60 s + 4 × 4 s) = 152 s.
    expect(card().getByText(/^2 updates, 1 up to date\. About 8 AI calls, about 3 min\. None will be official predictions; the next 2 open Dec 8/)).toBeInTheDocument()
    expect(within(card().getByRole('group', { name: 'Left out' })).getByText('1 company is up to date')).toBeInTheDocument()
    const choice = () => within(card().getByRole('radiogroup', { name: 'Companies with a report' }))
    expect(choice().getAllByRole('radio').map((r) => r.closest('label')?.textContent)).toEqual(['Update what’s out of date', 'Write full reports', 'Leave out'])
    expect(choice().getByRole('radio', { name: 'Update what’s out of date' })).toBeChecked()

    // Each choice asks the engine again.
    bridge.planLine.mockResolvedValue(ok(FULL))
    await user.click(choice().getByRole('radio', { name: 'Write full reports' }))
    expect(bridge.planLine).toHaveBeenLastCalledWith(['nvda', 'msft', 'jpm'], { group: undefined, sector: undefined, existing: 'full' })
    expect(await card().findByText('Write 3 reports, one after another?')).toBeInTheDocument()
    expect(choice().getByRole('radio', { name: 'Write full reports' })).toBeChecked()
    bridge.planLine.mockResolvedValue(ok(LEAVE))
    await user.click(choice().getByRole('radio', { name: 'Leave out' }))
    expect(bridge.planLine).toHaveBeenLastCalledWith(['nvda', 'msft', 'jpm'], { group: undefined, sector: undefined, existing: 'leave' })
    expect(await card().findByText('None of these can be written')).toBeInTheDocument()
    expect(within(card().getByRole('group', { name: 'Left out' })).getByText('3 companies have a report')).toBeInTheDocument()

    // Start sends the choice, so the line writes what the card said.
    bridge.planLine.mockResolvedValue(ok(UPDATES))
    await user.click(choice().getByRole('radio', { name: 'Update what’s out of date' }))
    await user.click(await card().findByRole('button', { name: 'Start 2 reports' }))
    expect(bridge.addToLine).toHaveBeenCalledWith(['NVDA', 'MSFT'], { existing: 'update' })
  })

  test('a plan of updates and full reports says how many of each', async () => {
    // NVDA and MSFT have a report to update; LULU has none, so it is written whole.
    const MIXED: LinePlan = { ...UPDATES, items: [...UPDATES.items, lineItem('LULU', { kind: 'full', official: false })] }
    bridge.planLine.mockResolvedValue(ok(MIXED))
    const { user } = await renderApp()
    await user.type(field(), 'nvda, msft, lulu{Enter}')
    expect(await card().findByText('Update 2 and write 1 report, one after another?')).toBeInTheDocument()
    expect(card().getByText(/^2 updates, 1 full report, 1 up to date\./)).toBeInTheDocument()
    await user.click(card().getByRole('button', { name: 'Start 3 reports' }))
    expect(bridge.addToLine).toHaveBeenCalledWith(['NVDA', 'MSFT', 'LULU'], { existing: 'update' })
  })

  test('the choice goes back to Update once the card is put away', async () => {
    bridge.planLine.mockResolvedValue(ok(UPDATES))
    const { user } = await renderApp()
    await user.type(field(), 'nvda, msft, jpm{Enter}')
    bridge.planLine.mockResolvedValue(ok(FULL))
    await user.click(await card().findByRole('radio', { name: 'Write full reports' }))
    await waitFor(() => expect(card().getByRole('radio', { name: 'Write full reports' })).toBeChecked())
    await user.click(card().getByRole('button', { name: 'Cancel' }))
    expect(screen.queryByRole('group', { name: 'Several reports' })).toBeNull()
    bridge.planLine.mockResolvedValue(ok(UPDATES))
    await user.keyboard('{Enter}')
    expect(bridge.planLine).toHaveBeenLastCalledWith(['nvda', 'msft', 'jpm'], { group: undefined, sector: undefined, existing: 'update' })
    expect(await card().findByRole('radio', { name: 'Update what’s out of date' })).toBeChecked()
  })

  test('a choice whose check fails says why', async () => {
    bridge.planLine.mockResolvedValueOnce(ok(UPDATES))
    const { user } = await renderApp()
    await user.type(field(), 'nvda, msft, jpm{Enter}')
    bridge.planLine.mockResolvedValueOnce(fail('SEC isn’t answering right now, so the plan couldn’t be checked. Try again later.'))
    await user.click(await card().findByRole('radio', { name: 'Leave out' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('SEC isn’t answering right now')
  })

  test('the Out of date chip asks for the out_of_date group', async () => {
    bridge.lineGroups.mockResolvedValue(ok({ ...LINE_GROUPS, out_of_date: 42 }))
    bridge.planLine.mockResolvedValue(ok(UPDATES))
    const { user } = await renderApp()
    const adds = within(await screen.findByRole('group', { name: 'Add a group' }))
    await user.click(adds.getByRole('button', { name: /Out of date\s*42/ }))
    expect(bridge.planLine).toHaveBeenLastCalledWith([], { group: 'out_of_date', sector: undefined, existing: 'update' })
    expect(await card().findByText('Update 2 reports, one after another?')).toBeInTheDocument()
    // It only ever updates, so there is no choice to make.
    expect(card().queryByRole('radiogroup')).toBeNull()
    await user.click(card().getByRole('button', { name: 'Start 2 reports' }))
    expect(bridge.addToLine).toHaveBeenCalledWith(['NVDA', 'MSFT'], { existing: 'update' })
  })

  test('the Out of date chip is left off when nothing is out of date', async () => {
    bridge.lineGroups.mockResolvedValue(ok({ ...LINE_GROUPS, out_of_date: 0 }))
    await renderApp()
    const adds = within(await screen.findByRole('group', { name: 'Add a group' }))
    expect(adds.getByRole('button', { name: /All S&P 500/ })).toBeInTheDocument()
    expect(adds.queryByRole('button', { name: /Out of date/ })).toBeNull()
  })

  test('the card shows progress while the plan checks', async () => {
    const { user } = await renderApp()
    // The first check: before there is a card, the line under the field counts.
    let answer = held()
    await user.click(within(await screen.findByRole('group', { name: 'Add a group' })).getByRole('button', { name: /All S&P 500/ }))
    expect(await screen.findByText('Checking…')).toBeInTheDocument()
    emit('plan_progress', { done: 120, total: 500 })
    expect(screen.getByText('Checking 120 of 500 companies…')).toBeInTheDocument()
    await answer(UPDATES)
    expect(await card().findByText('Update 2 reports, one after another?')).toBeInTheDocument()
    expect(screen.queryByText(/Checking/)).toBeNull()
    // A note with no check under way says nothing.
    emit('plan_progress', { done: 10, total: 500 })
    expect(screen.queryByText(/Checking/)).toBeNull()

    // A new choice checks again in the card, which holds Start and the choice until it answers.
    bridge.planLine.mockResolvedValueOnce(ok(LEAVE))
    await user.click(card().getByRole('radio', { name: 'Leave out' }))
    expect(await card().findByText('None of these can be written')).toBeInTheDocument()
    answer = held()
    await user.click(card().getByRole('radio', { name: 'Update what’s out of date' }))
    expect(await card().findByText('Checking…')).toBeInTheDocument()
    emit('plan_progress', { done: 120, total: 500 })
    expect(card().getByText('Checking 120 of 500 companies…')).toBeInTheDocument()
    expect(card().getByRole('radio', { name: 'Write full reports' })).toBeDisabled()
    await answer(UPDATES)
    expect(await card().findByRole('button', { name: 'Start 2 reports' })).toBeEnabled()
    expect(card().queryByText(/Checking/)).toBeNull()
    expect(card().getByRole('radio', { name: 'Write full reports' })).toBeEnabled()
  })
})

describe('problems at the top', () => {
  test('with the button off, a signed-out tool’s Sign in again copies the command and opens Terminal, and the box goes once the main process sees the sign-in', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    try {
      bridge.getInstallButton.mockResolvedValue(false)
      bridge.getTools.mockResolvedValue([inState(TOOLS[0], 'signed_out'), TOOLS[1]])
      const { user } = await renderApp({ advanceTimers: vi.advanceTimersByTime })
      expect(await screen.findByRole('alert')).toHaveTextContent('Claude Code is signed out')
      expect(screen.getByText('Claude Code signed out')).toBeInTheDocument()
      expect(bridge.windowState).not.toHaveBeenCalled()
      await user.click(screen.getByRole('button', { name: 'Sign in again' }))
      expect(bridge.copyAndOpenTerminal).toHaveBeenCalledWith(['claude'])
      expect(await screen.findByText('The command is copied, and a new Terminal window is open. Paste it there (⌘V) and press Return. Your browser opens so you can sign in.')).toBeInTheDocument()
      expect(screen.getByText('Waiting for you to sign in')).toBeInTheDocument()
      // The window waits on the person; the main process reads the tools, and the window never polls.
      expect(bridge.windowState).toHaveBeenCalledWith({ waiting: true })
      const asked = bridge.getTools.mock.calls.length
      await act(() => vi.advanceTimersByTimeAsync(2100))
      expect(bridge.getTools.mock.calls.length).toBe(asked)
      // Copy and open Terminal again asks the main process again.
      await user.click(screen.getByRole('button', { name: 'Copy and open Terminal again' }))
      expect(bridge.copyAndOpenTerminal).toHaveBeenCalledTimes(2)
      emit('tools_changed', { tools: TOOLS })
      await waitFor(() => expect(screen.queryByText('Claude Code is signed out')).toBeNull())
      expect(within(screen.getByRole('complementary', { name: 'Sidebar' })).getByRole('status')).toHaveTextContent(/^$/)
      expect(bridge.windowState).toHaveBeenLastCalledWith({ waiting: false })
    } finally {
      vi.useRealTimers()
    }
  })

  test('a failed safety check can be run again from the red box, and its chip shows in the toolbar while it runs', async () => {
    bridge.getSettings.mockResolvedValue(ok(settings({ lockdown: { claude: { version: '2.1.3', passed: false, form: null, checked_at: null, blocked_reason: 'lockdown_failed' } } })))
    const { user } = await renderApp()
    expect(await screen.findByRole('alert')).toHaveTextContent('Claude Code didn’t pass the safety check')
    await user.click(screen.getByRole('button', { name: 'Run the check again' }))
    expect(bridge.runSafetyCheck).toHaveBeenCalledWith('claude')
    expect(await within(screen.getByRole('complementary', { name: 'Sidebar' })).findByText('Safety check, 0 of 25')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /^Safety check, 0 of 25, under 1 min so far\. Show what it checks\.$/ })).toBeInTheDocument()
  })

  test('a safety check that won’t start says why in the box', async () => {
    bridge.getSettings.mockResolvedValue(ok(settings({ lockdown: { claude: { version: '2.1.3', passed: false, form: null, checked_at: null, blocked_reason: 'lockdown_failed' } } })))
    bridge.runSafetyCheck.mockResolvedValue(fail('A report is running.'))
    const { user } = await renderApp()
    await user.click(await screen.findByRole('button', { name: 'Run the check again' }))
    expect(await screen.findByText('A report is running.')).toBeInTheDocument()
  })

  test('a run a sign-out stopped offers the same Sign in again in its red box (the button off)', async () => {
    bridge.getInstallButton.mockResolvedValue(false)
    const { user } = await renderApp()
    await user.type(field(), 'nv')
    await user.click(await hits().findByRole('option', { name: /NVDA/ }))
    await screen.findByRole('region', { name: 'Report progress' })
    emit('run_failed', { run_id: 'run-new', message: 'Claude Code is signed out.', code: 'AUTH_EXPIRED', step: 'narrate', fix_command: 'claude auth login', resumable: true })
    const box = within(await screen.findByRole('alert'))
    expect(box.queryByText(/claude auth login/)).toBeNull()
    await user.click(box.getByRole('button', { name: 'Sign in again' }))
    expect(bridge.copyAndOpenTerminal).toHaveBeenCalledWith(['claude'])
    expect(await box.findByText(/^The command is copied, and a new Terminal window is open\./)).toBeInTheDocument()
    expect(box.getByRole('button', { name: 'Resume' })).toBeInTheDocument()
  })

  test('a missing or refused Massive key opens Data keys', async () => {
    bridge.getSettings.mockResolvedValue(ok(settings({ rejected_keys: ['massive'] })))
    const { user } = await renderApp()
    expect(await screen.findByText('Massive stopped accepting your key')).toBeInTheDocument()
    expect(screen.getByText('Massive key not accepted')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Replace the key' }))
    expect(screen.getByRole('heading', { level: 2 })).toHaveTextContent('Data keys')
  })
})

describe('a report and the safety check', () => {
  const sidebar = () => within(screen.getByRole('complementary', { name: 'Sidebar' }))
  const waiting = () => within(screen.getByRole('status', { name: 'Waiting for the safety check' }))
  const pick = async (user: Awaited<ReturnType<typeof renderApp>>['user'], ticker = 'NVDA') => {
    await user.type(field(), ticker.toLowerCase().slice(0, 2))
    await user.click(await hits().findByRole('option', { name: new RegExp(ticker) }))
  }

  test('a report asked for while a check runs joins the line and waits for it, then starts', async () => {
    const { user } = await renderApp()
    emit('safety_progress', { tool: 'claude', n: 7, total: 25 })
    await pick(user)
    expect(bridge.runReport).not.toHaveBeenCalled()
    expect(bridge.addToLine).toHaveBeenCalledWith(['NVDA'])
    expect(await screen.findByText('It starts when the safety check finishes.')).toBeInTheDocument()
    // The home page shows the report waiting, with the check's progress.
    emit('line_changed', line({ waiting: [lineItem('NVDA')] }))
    expect(waiting().getByText('NVDA is in the line')).toBeInTheDocument()
    expect(waiting().getByText('Starts when the safety check finishes (7 of 25).')).toBeInTheDocument()
    emit('safety_progress', { tool: 'claude', n: 8, total: 25 })
    expect(waiting().getByText('Starts when the safety check finishes (8 of 25).')).toBeInTheDocument()
    // A second one waits behind it.
    bridge.addToLine.mockResolvedValueOnce(ok({ items: [lineItem('MSFT')], skipped: [], line: line({ waiting: [lineItem('NVDA'), lineItem('MSFT')] }) }))
    expect(field()).toHaveValue('')
    await pick(user, 'MSFT')
    expect(await screen.findByText('2 waiting. It starts when the safety check finishes and the ones before it are done.')).toBeInTheDocument()
    // The check passes, and the line starts its report: the run view follows it.
    emit('safety_done', { tool: 'claude', passed: true, finished: true })
    expect(screen.queryByRole('status', { name: 'Waiting for the safety check' })).toBeNull()
    emit('line_changed', line({ writing: lineItem('NVDA', { run_id: 'run-l1' }), waiting: [lineItem('MSFT')] }))
    expect(await screen.findByRole('region', { name: 'Report progress' })).toBeInTheDocument()
    expect(sidebar().getByRole('button', { name: /NVDA\s*writing…/ })).toBeInTheDocument()
  })

  test('on a brand-new install, the first report starts the full check and waits for it', async () => {
    bridge.getSettings.mockResolvedValue(ok(settings({ lockdown: {} })))
    const { user } = await renderApp()
    await pick(user)
    expect(bridge.runSafetyCheck).toHaveBeenCalledWith('claude')
    expect(bridge.addToLine).toHaveBeenCalledWith(['NVDA'])
    expect(bridge.runReport).not.toHaveBeenCalled()
    expect(await screen.findByText('It starts when the safety check finishes.')).toBeInTheDocument()
    expect(sidebar().getByText('Safety check, 0 of 25')).toBeInTheDocument()
  })

  test('a check that has passed while the app is open isn’t run again before a report', async () => {
    bridge.getSettings.mockResolvedValue(ok(settings({ lockdown: {} })))
    const { user } = await renderApp()
    emit('safety_done', { tool: 'claude', passed: true, finished: true })
    await pick(user)
    expect(bridge.runSafetyCheck).not.toHaveBeenCalled()
    expect(bridge.runReport).toHaveBeenCalledWith('NVDA')
  })

  test('a check that won’t start says why, and the report doesn’t join the line', async () => {
    bridge.getSettings.mockResolvedValue(ok(settings({ lockdown: {} })))
    bridge.runSafetyCheck.mockResolvedValue(fail('Tearsheet is grading past predictions first.'))
    const { user } = await renderApp()
    await pick(user)
    expect(await screen.findByRole('alert')).toHaveTextContent('Tearsheet is grading past predictions first.')
    expect(bridge.addToLine).not.toHaveBeenCalled()
  })

  test('a start the engine refuses because a check runs joins the line instead', async () => {
    bridge.runReport.mockResolvedValue(fail('The safety check is running.', 'SAFETY_CHECK_RUNNING'))
    const { user } = await renderApp()
    await pick(user)
    expect(bridge.addToLine).toHaveBeenCalledWith(['NVDA'])
    expect(await screen.findByText('It starts when the safety check finishes.')).toBeInTheDocument()
  })

  test('a resume refused while a check runs says to wait for it', async () => {
    const { user } = await renderApp()
    await pick(user)
    await screen.findByRole('region', { name: 'Report progress' })
    emit('run_failed', { run_id: 'run-new', message: 'You hit your usage limit.', code: 'USAGE_LIMIT', step: 'fetch', resumable: true })
    bridge.resume.mockResolvedValue(fail('The safety check is running.', 'SAFETY_CHECK_RUNNING'))
    await user.click(screen.getByRole('button', { name: 'Resume' }))
    expect(await screen.findByText('The safety check is running. Resume the report once it finishes.')).toBeInTheDocument()
  })
})

describe('a report being written', () => {
  const startNvda = async () => {
    const app = await renderApp()
    await app.user.type(field(), 'nv')
    await app.user.click(await hits().findByRole('option', { name: /NVDA/ }))
    await screen.findByRole('region', { name: 'Report progress' })
    return app
  }
  const receipt = () => within(screen.getByRole('region', { name: 'Report progress' }))
  const stage = (name: string) => receipt().getByText(name, { selector: 'b' }).closest('li') as HTMLElement
  const tally = (t: Record<string, unknown>) => emit('run_tally', { run_id: 'run-new', tally: { writer: 'Claude Code', checker: 'Codex', ...t } })

  test('writes down each stage on the receipt, with the time left in the toolbar and the sidebar', async () => {
    await startNvda()
    const sidebar = within(screen.getByRole('complementary', { name: 'Sidebar' }))
    expect(sidebar.getByRole('button', { name: /NVDA\s*writing…/ })).toHaveAttribute('aria-current', 'page')
    expect(stage('Data')).toHaveAttribute('aria-current', 'step')
    expect(within(stage('Data')).getByText('Finding the company and its peers', { selector: 'p' })).toBeInTheDocument()
    emit('progress', { run_id: 'run-new', step_name: 'resolve', state: 'done' })
    emit('progress', { run_id: 'run-new', step_name: 'fetch', state: 'started' })
    tally({ companies: 9, prices: true, facts: 9, filings: 13, fetching: 'rates' })
    expect(within(stage('Data')).getByText('Prices for 9 companies · SEC figures for 9 of 9 · 13 filings')).toBeInTheDocument()
    expect(within(stage('Data')).getByText('Treasury yields from FRED')).toBeInTheDocument()
    expect(receipt().getByText('NVDA · 8 peers')).toBeInTheDocument()
    expect(within(stage('Evidence')).getByText('Usually about 2 min')).toBeInTheDocument()
    expect(toolbarTitle()).toMatch(/^NVIDIA CorpWriting the report, about \d+ min left$/)
    expect(sidebar.getByRole('button', { name: /^Writing NVDA · \d+%\s*about \d+ min left$/ })).toBeInTheDocument()
    expect(receipt().getByRole('progressbar', { name: 'How far the report has got' })).toBeInTheDocument()
    // Notes for some other run change nothing.
    emit('run_tally', { run_id: 'other', tally: { companies: 2, filings: 1 } })
    expect(within(stage('Data')).getByText('Prices for 9 companies · SEC figures for 9 of 9 · 13 filings')).toBeInTheDocument()
  })

  test('lists the AI reads under way, and counts them as they finish', async () => {
    await startNvda()
    for (const step of ['resolve', 'fetch', 'normalize', 'text', 'metrics', 'score', 'value', 'rate', 'news']) emit('progress', { run_id: 'run-new', step_name: step, state: 'done' })
    emit('progress', { run_id: 'run-new', step_name: 'extract', state: 'started' })
    tally({ articles: 12, reads_total: 23, reads_done: 4, evidence: 18, now: ['10-K Item 1A (Risk factors)', 'Reuters: NVIDIA ships Rubin'] })
    expect(stage('Evidence')).toHaveAttribute('aria-current', 'step')
    expect(within(stage('Evidence')).getByText('12 recent articles · 4 of 23 AI reads done · 18 pieces of evidence')).toBeInTheDocument()
    expect(within(stage('Evidence')).getByText('10-K Item 1A (Risk factors)')).toBeInTheDocument()
    expect(within(stage('Evidence')).getByText('Reuters: NVIDIA ships Rubin')).toBeInTheDocument()
    expect(within(stage('Data')).getByText(/^\d+ s$|^\d+:\d\d$/)).toBeInTheDocument()
    tally({ articles: 12, reads_total: 23, reads_done: 23, evidence: 80, now: [] })
    expect(within(stage('Evidence')).queryByText('10-K Item 1A (Risk factors)')).toBeNull()
  })

  test('waits on a Done card with the time taken, the claims and the rating, until Open the report', async () => {
    const { user } = await startNvda()
    tally({ claims_kept: 41, claims_removed: 3, score: 58, rating: 'Hold' })
    emit('report_ready', { run_id: 'run-new', report_id: 'r-msft-1' })
    expect(await receipt().findByText(/^Done in \d+:\d\d$/)).toBeInTheDocument()
    expect(receipt().getByText('41 claims kept · 3 removed by Codex')).toBeInTheDocument()
    expect(receipt().getByText('Rated Hold')).toHaveClass('pill', 'hold')
    expect(toolbarTitle()).toBe('NVIDIA CorpThe report is ready')
    expect(screen.queryByRole('button', { name: 'Cancel run' })).toBeNull()
    const open = receipt().getByRole('button', { name: 'Open the report' })
    expect(open).toHaveFocus()
    expect(win()).toHaveClass('on-home')
    await user.click(open)
    await waitFor(() => expect(win()).toHaveClass('on-report'))
    expect(bridge.getReport).toHaveBeenCalledWith('r-msft-1', expect.anything())
    expect(bridge.listCompanies).toHaveBeenCalledTimes(3)
  })

  test('New report from the Done card goes back to the home page', async () => {
    const { user } = await startNvda()
    emit('report_ready', { run_id: 'run-new', report_id: 'r-msft-1' })
    await receipt().findByRole('button', { name: 'Open the report' })
    await user.click(screen.getByRole('button', { name: /New report/ }))
    expect(field()).toBeInTheDocument()
  })

  test('a report that is ready while you are on another page opens', async () => {
    await startNvda()
    menu('settings')
    emit('report_ready', { run_id: 'run-new', report_id: 'r-msft-1' })
    await waitFor(() => expect(win()).toHaveClass('on-report'))
  })

  test('Cancel run stops it, says so, and leaves the home page for a new one', async () => {
    const { user } = await startNvda()
    // It asks first, in the toolbar.
    await user.click(screen.getByRole('button', { name: 'Cancel run' }))
    expect(bridge.cancel).not.toHaveBeenCalled()
    expect(screen.getByRole('group', { name: 'Stop this report?' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Cancel run' }))
    expect(bridge.cancel).toHaveBeenCalledWith('run-new')
    expect(await screen.findByText('Cancelled the NVDA report')).toBeInTheDocument()
    expect(field()).toBeInTheDocument()
    // A report that finishes after its cancel doesn't open.
    emit('report_ready', { run_id: 'run-new', report_id: 'r-msft-1' })
    expect(win()).toHaveClass('on-home')
  })

  test('a cancel the engine refuses, or that came too late, says so', async () => {
    const { user } = await startNvda()
    bridge.cancel.mockResolvedValueOnce(fail('No such run.')).mockResolvedValueOnce(ok({ ok: false }))
    await user.click(screen.getByRole('button', { name: 'Cancel run' }))
    await user.click(screen.getByRole('button', { name: 'Cancel run' }))
    expect(await screen.findByText('The report didn’t cancel')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Cancel run' }))
    await user.click(screen.getByRole('button', { name: 'Cancel run' }))
    expect(await screen.findByText('The report had already finished')).toBeInTheDocument()
  })

  test('a run that stops says why, and Resume carries it on', async () => {
    const { user } = await startNvda()
    emit('progress', { run_id: 'run-new', step_name: 'resolve', state: 'done' })
    menu('settings')
    emit('run_failed', { run_id: 'run-new', message: 'You hit your usage limit.', code: 'USAGE_LIMIT', reset_at: '2026-11-07T18:00:00Z', step: 'fetch', resumable: true })
    // A run that stops brings the home page back with the reason.
    expect(win()).toHaveClass('on-home')
    expect(screen.getByRole('alert')).toHaveTextContent('Your plan’s usage limit stopped the report')
    expect(screen.getByText('You hit your usage limit.')).toBeInTheDocument()
    expect(toolbarTitle()).toBe('NVIDIA CorpStopped while downloading the data')
    expect(within(stage('Data')).getByText('Stopped')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Cancel run' })).toBeNull()
    expect(screen.queryByRole('progressbar')).toBeNull()

    bridge.resume.mockResolvedValue(ok({ run_id: 'run-new', ticker: 'NVDA', name: 'NVIDIA Corp' }))
    await user.click(screen.getByRole('button', { name: 'Resume' }))
    expect(bridge.resume).toHaveBeenCalledWith('run-new')
    await waitFor(() => expect(screen.queryByRole('alert')).toBeNull())
    expect(screen.getByRole('button', { name: 'Cancel run' })).toBeInTheDocument()
  })

  test('a resumed run takes the notes that came in while Resume was answered', async () => {
    const { user } = await startNvda()
    emit('run_failed', { run_id: 'run-new', message: 'You hit your usage limit.', code: 'USAGE_LIMIT', step: 'fetch', resumable: true })
    let answer: (v: unknown) => void = () => undefined
    bridge.resume.mockReturnValue(new Promise((r) => (answer = r)) as never)
    await user.click(screen.getByRole('button', { name: 'Resume' }))
    emit('progress', { run_id: 'run-new', step_name: 'resolve', state: 'done' })
    emit('progress', { run_id: 'run-new', step_name: 'fetch', state: 'started' })
    tally({ companies: 4, prices: true })
    await act(async () => answer(ok({ run_id: 'run-new', ticker: null, name: null })))
    expect(await within(stage('Data')).findByText('Prices for 4 companies')).toBeInTheDocument()
    expect(receipt().getByText('NVDA · 3 peers')).toBeInTheDocument()
  })

  test('a run the safety check stopped offers the check, not Resume', async () => {
    await startNvda()
    emit('run_failed', { run_id: 'run-new', message: 'Claude Code ran a tool.', code: 'LOCKDOWN_FAILED', step: 'narrate' })
    expect(screen.getByText('The safety check stopped the report')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Run the check again' })).toBeInTheDocument()
    expect(screen.getByText('Safety check didn’t pass')).toBeInTheDocument()
  })

  test('an engine that stops for good ends the run view instead of leaving it writing', async () => {
    await startNvda()
    emit('engine_fatal', { message: 'Tearsheet’s engine was stopped by SIGKILL three times in 30 seconds, so Tearsheet stopped restarting it.' })
    expect(await screen.findByText('Tearsheet’s engine stopped, so the report stopped too. Open Tearsheet again to resume it.')).toBeInTheDocument()
  })

  test('a resume the engine refuses says why', async () => {
    const { user } = await startNvda()
    emit('engine_restarted')
    expect(await screen.findByText('The engine stopped and was restarted. You can resume the run.')).toBeInTheDocument()
    bridge.resume.mockResolvedValue(fail('That run is gone.'))
    await user.click(screen.getByRole('button', { name: 'Resume' }))
    expect(await screen.findByText('The report didn’t resume')).toBeInTheDocument()
  })

  test('a run that failed can’t resume: Start again asks first, then writes the company again', async () => {
    // No network, SEC blocking, any engine error: the engine says the run can’t resume, so the
    // red box offers Start again instead of a Resume it would refuse (UI sweep, 15 Nov 2026, #2).
    const { user } = await startNvda()
    emit('run_failed', { run_id: 'run-new', message: 'SEC refused the request.', code: 'SEC_BLOCKED', step: 'fetch', resumable: false })
    const box = within(screen.getByRole('alert'))
    expect(box.getByText('It can’t carry on from where it stopped. Start again asks first, then writes it again.')).toBeInTheDocument()
    expect(box.queryByRole('button', { name: 'Resume' })).toBeNull()
    await user.click(box.getByRole('button', { name: 'Start again' }))
    expect(bridge.resume).not.toHaveBeenCalled()
    const sheet = within(await screen.findByRole('dialog'))
    expect(bridge.planLine).toHaveBeenCalledWith(['NVDA'], { existing: 'update', sections: [] })
    expect(bridge.addToLine).not.toHaveBeenCalled()
    await user.click(await sheet.findByRole('button', { name: /^Write/ }))
    expect(bridge.addToLine).toHaveBeenCalledWith(['NVDA'], { existing: 'full' })
  })

  test('Start again on a company with a report asks section by section, even with nothing out of date', async () => {
    // NVDA's last finished report is current, and its official slot is closed: the check still
    // answers with its sections, so Start again can update the numbers or write it whole.
    const current = (['business', 'risks', 'results', 'news', 'trends', 'watch'] as const).map((key) => ({
      key,
      title: key,
      written_at: new Date(2026, 10, 5, 12).toISOString(),
      out_of_date: false,
      why: 'No new 10-K',
      from_report_id: 'r-nvda-1',
      calls: 3
    }))
    const { user } = await startNvda()
    emit('run_failed', { run_id: 'run-new', message: 'SEC refused the request.', code: 'SEC_BLOCKED', step: 'fetch', resumable: false })
    bridge.planLine.mockResolvedValueOnce(ok({ items: [lineItem('NVDA', { kind: 'update', official: false, sections: [], statuses: current, calls: 0, calls_max: 24 })], skipped: [], line: line() }))
    await user.click(within(screen.getByRole('alert')).getByRole('button', { name: 'Start again' }))
    const sheet = within(await screen.findByRole('dialog'))
    expect(bridge.planLine).toHaveBeenCalledWith(['NVDA'], { existing: 'update', sections: [] })
    const table = within(await sheet.findByRole('table', { name: 'Sections' }))
    expect(table.getAllByRole('checkbox')).toHaveLength(6)
    expect(sheet.getByRole('button', { name: 'Write a full report instead' })).toBeInTheDocument()
    await user.click(sheet.getByRole('button', { name: 'Update the numbers only' }))
    expect(bridge.addToLine).toHaveBeenCalledWith(['NVDA'], { existing: 'update', sections: [] })
  })

  test('a stopped run still offers Resume', async () => {
    await startNvda()
    emit('run_failed', { run_id: 'run-new', message: 'You hit your usage limit.', code: 'USAGE_LIMIT', step: 'narrate', resumable: true })
    expect(within(screen.getByRole('alert')).getByRole('button', { name: 'Resume' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Start again' })).toBeNull()
  })

  test('New report from a stopped run puts it away', async () => {
    const { user } = await startNvda()
    emit('run_failed', { run_id: 'run-new', message: 'Network down.', code: 'ENGINE_ERROR' })
    await user.click(screen.getByRole('button', { name: /New report/ }))
    expect(field()).toBeInTheDocument()
  })
})

describe('the look-up box (⌘K)', () => {
  test('on the home page ⌘K puts the cursor in the field; elsewhere it opens the box', async () => {
    const { user } = await renderApp()
    field().blur()
    menu('lookup')
    expect(field()).toHaveFocus()
    expect(screen.queryByRole('dialog', { name: 'Look up a company' })).toBeNull()

    await user.click(screen.getByRole('button', { name: /Prediction log/ }))
    await user.click(screen.getByRole('button', { name: /Look up/ }))
    const box = within(screen.getByRole('dialog', { name: 'Look up a company' }))
    expect(box.getByRole('combobox')).toHaveFocus()
    await user.keyboard('xyz')
    bridge.searchCompanies.mockResolvedValueOnce(ok([]))
    expect(await box.findByText(/matches “xyz”/)).toBeInTheDocument()
    await user.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Look up a company' })).toBeNull())
  })

  test('Tab and Shift-Tab stay in the look-up box instead of reaching the sidebar behind it', async () => {
    const { user } = await renderApp()
    menu('settings')
    menu('lookup')
    const box = within(screen.getByRole('dialog', { name: 'Look up a company' }))
    expect(box.getByRole('combobox')).toHaveFocus()
    await user.keyboard('{Tab}')
    expect(box.getByRole('combobox')).toHaveFocus()
    await user.keyboard('{Shift>}{Tab}{/Shift}')
    expect(box.getByRole('combobox')).toHaveFocus()
  })

  test('a click in the sidebar closes the look-up box instead of leaving it over the next page', async () => {
    const { user } = await renderApp()
    menu('settings')
    menu('lookup')
    expect(screen.getByRole('dialog', { name: 'Look up a company' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /Prediction log/ }))
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Look up a company' })).toBeNull())
  })

  test('a right-click on a company keeps the look-up box open under its stock menu', async () => {
    const { user } = await renderApp()
    menu('settings')
    menu('lookup')
    await user.keyboard('a')
    const box = within(screen.getByRole('dialog', { name: 'Look up a company' }))
    const row = await box.findByRole('button', { name: /AAPL/ })
    await user.pointer({ keys: '[MouseRight]', target: row })
    expect(await screen.findByRole('menu')).toBeInTheDocument()
    expect(screen.getByRole('dialog', { name: 'Look up a company' })).toBeInTheDocument()
  })

  test('picking a company with a report opens it; one without starts a report', async () => {
    const { user } = await renderApp()
    menu('settings')
    menu('lookup')
    await user.keyboard('a')
    const box = within(screen.getByRole('dialog', { name: 'Look up a company' }))
    const apple = await box.findByRole('button', { name: /AAPL/ })
    expect(apple).toHaveTextContent('Information Technology')
    expect(apple).toHaveTextContent('Report Nov 5')
    await user.keyboard('{Enter}')
    await waitFor(() => expect(win()).toHaveClass('on-report'))
    expect(bridge.getReport).toHaveBeenCalledWith('r-aapl-2', expect.anything())

    menu('lookup')
    await user.keyboard('n')
    const again = within(await screen.findByRole('dialog', { name: 'Look up a company' }))
    await user.click(await again.findByRole('button', { name: /NVDA/ }))
    expect(bridge.runReport).toHaveBeenCalledWith('NVDA')
    await waitFor(() => expect(win()).toHaveClass('on-home'))
  })

  test('before anything is typed it lists the newest reports, and Return opens the first', async () => {
    const { user } = await renderApp()
    menu('settings')
    menu('lookup')
    const box = within(screen.getByRole('dialog', { name: 'Look up a company' }))
    const rows = within(box.getByRole('listbox', { name: 'Newest reports' })).getAllByRole('option')
    expect(rows.length).toBeGreaterThan(1)
    expect(rows.length).toBeLessThanOrEqual(5)
    expect(rows[0]).toHaveTextContent('AAPL')
    expect(rows[0]).toHaveAttribute('aria-selected', 'true')
    // Each carries its rating, and nothing was searched for.
    expect(rows[0].querySelector('.tag4')).toHaveTextContent(/^(Buy|Hold|Sell)$/)
    expect(bridge.searchCompanies).not.toHaveBeenCalled()
    await user.keyboard('{Enter}')
    await waitFor(() => expect(win()).toHaveClass('on-report'))
    expect(bridge.runReport).not.toHaveBeenCalled()
  })

  test('the box and its scrim cover the whole window, the sidebar too', async () => {
    await renderApp()
    menu('settings')
    menu('lookup')
    const box = screen.getByRole('dialog', { name: 'Look up a company' })
    expect(box.closest('.mainarea')).toBeNull()
    expect(win()).toContainElement(box)
  })

  test('the arrows move, and a report that won’t start says why', async () => {
    const { user } = await renderApp()
    bridge.runReport.mockResolvedValue(fail('busy', 'RUN_IN_PROGRESS'))
    menu('settings')
    menu('lookup')
    await user.keyboard('n')
    const box = within(screen.getByRole('dialog', { name: 'Look up a company' }))
    bridge.searchCompanies.mockResolvedValue(ok([]))
    await box.findAllByRole('option')
    await user.keyboard('{ArrowDown}{ArrowUp}{Enter}')
    expect(await screen.findByText('The report didn’t start')).toBeInTheDocument()
    expect(screen.getByText('A report is already running. You can start another when it finishes.')).toBeInTheDocument()
  })
})

// First-run design item 39: with the button on, "Sign in again" runs the sign-in inside
// Tearsheet, and its progress, its two fallbacks and a failure show in the same box.
describe('Sign in again with the Install button on', () => {
  const signedOut = async () => {
    bridge.getTools.mockResolvedValue([inState(TOOLS[0], 'signed_out'), TOOLS[1]])
    const app = await renderApp()
    await screen.findByText('Claude Code is signed out')
    const box = () => within(screen.getByText('Claude Code is signed out').closest('.alert') as HTMLElement)
    return { ...app, box }
  }

  test('signs in inside Tearsheet, shows each step, and the box goes once the tool reads ready', async () => {
    const { user, box } = await signedOut()
    await user.click(box().getByRole('button', { name: 'Sign in again' }))
    expect(bridge.install).toHaveBeenCalledWith(['claude'])
    expect(bridge.copyAndOpenTerminal).not.toHaveBeenCalled()
    expect(box().getByText('Starting…')).toBeInTheDocument()
    expect(bridge.windowState).toHaveBeenLastCalledWith({ waiting: true })
    progress('claude', 'signIn', 'opening_browser')
    expect(box().getByText('Opening your browser to sign in to Claude')).toBeInTheDocument()
    // Another tool's progress isn't this box's.
    progress('codex', 'signIn', 'stuck')
    expect(box().queryByRole('button', { name: 'Copy and open Terminal' })).toBeNull()
    progress('claude', 'signIn', 'done')
    expect(box().getByText('Signed in to Claude Code')).toBeInTheDocument()
    emit('tools_changed', { tools: TOOLS })
    await endInstall({ outcome: 'done' })
    await waitFor(() => expect(screen.queryByText('Claude Code is signed out')).toBeNull())
  })

  test('offers the sign-in page at 15 seconds, and the paste command at 2 minutes, which stops the in-app sign-in first', async () => {
    const { user, box } = await signedOut()
    await user.click(box().getByRole('button', { name: 'Sign in again' }))
    progress('claude', 'signIn', 'opening_browser')
    expect(box().queryByRole('button', { name: 'Browser didn’t open? Open the sign-in page' })).toBeNull()
    progress('claude', 'signIn', 'slow')
    await user.click(box().getByRole('button', { name: 'Browser didn’t open? Open the sign-in page' }))
    expect(bridge.openSignInPage).toHaveBeenCalledTimes(1)
    expect(box().queryByRole('button', { name: 'Copy and open Terminal' })).toBeNull()
    progress('claude', 'signIn', 'stuck')
    await user.click(box().getByRole('button', { name: 'Copy and open Terminal' }))
    expect(bridge.cancelInstall).toHaveBeenCalledTimes(1)
    expect(bridge.copyAndOpenTerminal).toHaveBeenCalledWith(['claude'])
    expect(bridge.cancelInstall.mock.invocationCallOrder[0]).toBeLessThan(bridge.copyAndOpenTerminal.mock.invocationCallOrder[0])
    expect(await box().findByText(/^The command is copied, and a new Terminal window is open\./)).toBeInTheDocument()
  })

  test('a failure says why, with Try again and the paste command', async () => {
    const { user, box } = await signedOut()
    await user.click(box().getByRole('button', { name: 'Sign in again' }))
    progress('claude', 'signIn', 'failed', 'Another copy at ~/bin is found first.')
    await endInstall({ outcome: 'failed' })
    expect(box().getByText('Another copy at ~/bin is found first.')).toBeInTheDocument()
    await user.click(box().getByRole('button', { name: 'Try again' }))
    expect(bridge.install).toHaveBeenCalledTimes(2)
    await endInstall({ outcome: 'failed' })
    // No message said why: the sign-in's own words.
    expect(box().getByText(FAILURES.signIn)).toBeInTheDocument()
    await user.click(box().getByRole('button', { name: 'Copy and open Terminal' }))
    expect(bridge.cancelInstall).not.toHaveBeenCalled()
    expect(bridge.copyAndOpenTerminal).toHaveBeenCalledWith(['claude'])
  })

  test('a sign-in stopped offers Try again; an Install refused by a fresh off shows the paste command (CUJ 10)', async () => {
    const { user, box } = await signedOut()
    await user.click(box().getByRole('button', { name: 'Sign in again' }))
    progress('claude', 'signIn', 'cancelled')
    await endInstall({ outcome: 'cancelled' })
    expect(box().getByText('Signing in to Claude Code was stopped')).toBeInTheDocument()
    await user.click(box().getByRole('button', { name: 'Try again' }))
    await endInstall({ outcome: 'refused', why: 'switch_off' })
    expect(box().getByText('The Install button is off in this copy now. Paste the command in Terminal instead.')).toBeInTheDocument()
    await user.click(box().getByRole('button', { name: 'Copy and open Terminal' }))
    expect(bridge.copyAndOpenTerminal).toHaveBeenCalledWith(['claude'])
    expect(await box().findByText(/^The command is copied/)).toBeInTheDocument()
    // From now on this box uses the paste command.
    expect(bridge.install).toHaveBeenCalledTimes(2)
  })

  test('an install call that throws counts as failed', async () => {
    const { user, box } = await signedOut()
    bridge.install.mockRejectedValueOnce(new Error('gone'))
    await user.click(box().getByRole('button', { name: 'Sign in again' }))
    expect(await box().findByText(FAILURES.signIn)).toBeInTheDocument()
  })

  test('the run view’s red box signs in the same way', async () => {
    const { user } = await renderApp()
    await user.type(field(), 'nv')
    await user.click(await hits().findByRole('option', { name: /NVDA/ }))
    await screen.findByRole('region', { name: 'Report progress' })
    emit('run_failed', { run_id: 'run-new', message: 'Claude Code is signed out.', code: 'AUTH_EXPIRED', step: 'narrate', fix_command: 'claude auth login', resumable: true })
    const box = within(await screen.findByRole('alert'))
    await user.click(box.getByRole('button', { name: 'Sign in again' }))
    expect(bridge.install).toHaveBeenCalledWith(['claude'])
    progress('claude', 'signIn', 'opening_browser')
    expect(box.getByText('Opening your browser to sign in to Claude')).toBeInTheDocument()
    expect(box.getByRole('button', { name: 'Resume' })).toBeInTheDocument()
  })
})
