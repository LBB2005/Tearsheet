// Refresh (Liam's pick of 8 Nov 2026): from a company's right-click menu in the sidebar, from
// "Refresh N selected", and from the report page's toolbar. A small confirm says how old the
// latest report is and whether the new one will be an official prediction (the engine's check,
// plan_line); then the companies go into the line (add_to_line), and the old reports stay.

import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, test, vi } from 'vitest'

import type { SectionName } from '../../preload/api'
import type { LineItem, SectionStatus } from '../../shared/protocol'
import { ALWAYS_REDONE, allUpToDate, EACH_AT_ITS_TURN } from '../../shared/wording'
import { RefreshSheet } from '../overlays/RefreshSheet'
import { openReport, renderApp } from '../test/app'
import { bridge, emit, fail, line, lineItem, ok } from '../test/bridge'
import type { RefreshAsk } from './refresh'

const side = () => within(screen.getByRole('complementary', { name: 'Sidebar' }))
const rowOf = (ticker: string) => side().getByRole('button', { name: new RegExp(`^${ticker}\\b`) })
const confirm = () => within(screen.getByRole('dialog', { name: /refresh/i }))

async function refreshFromMenu(user: Awaited<ReturnType<typeof renderApp>>['user'], ticker: string) {
  fireEvent.contextMenu(rowOf(ticker), { clientX: 40, clientY: 300 })
  await user.click(within(screen.getByRole('menu', { name: `${ticker} options` })).getByRole('menuitem', { name: 'Refresh report…' }))
  await screen.findByRole('dialog', { name: /refresh/i })
}

describe('Refresh from the sidebar', () => {
  test('asks first, saying how old the report is and that it will be official, then adds it to the line', async () => {
    const { user } = await renderApp()
    await refreshFromMenu(user, 'AAPL')
    expect(bridge.planLine).toHaveBeenCalledWith(['AAPL'], { existing: 'update', sections: [] })
    expect(await confirm().findByText(/^Your latest AAPL report is from Nov 5/)).toBeInTheDocument()
    expect(confirm().getByText('It will be a new official prediction in your log.')).toBeInTheDocument()
    expect(confirm().getByText('Your old report stays. Switch between them from the report’s date at the top.')).toBeInTheDocument()
    expect(bridge.addToLine).not.toHaveBeenCalled()
    await user.click(confirm().getByRole('button', { name: 'Write a new report' }))
    expect(bridge.addToLine).toHaveBeenCalledWith(['AAPL'], { existing: 'full' })
    expect(await screen.findByText('Refreshing AAPL')).toBeInTheDocument()
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    // No report was hidden or deleted: the old one stays.
    expect(bridge.hideReports).not.toHaveBeenCalled()
  })

  test('inside 30 days says it won’t be official, and Cancel adds nothing', async () => {
    const { user } = await renderApp()
    await refreshFromMenu(user, 'MSFT')
    expect(await confirm().findByText('It won’t be an official prediction: MSFT was rated in the last 30 days.')).toBeInTheDocument()
    await user.click(confirm().getByRole('button', { name: 'Cancel' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(bridge.addToLine).not.toHaveBeenCalled()
  })

  test('several selected go into the line together, each with its age', async () => {
    const { user } = await renderApp()
    await user.keyboard('{Meta>}')
    await user.click(rowOf('AAPL'))
    await user.click(rowOf('MSFT'))
    await user.keyboard('{/Meta}')
    fireEvent.contextMenu(rowOf('MSFT'), { clientX: 40, clientY: 300 })
    await user.click(screen.getByRole('menuitem', { name: 'Refresh 2 selected…' }))
    expect(bridge.planLine).toHaveBeenCalledWith(['AAPL', 'MSFT'], { existing: 'update' })
    const ages = within(await confirm().findByRole('list', { name: 'Latest reports' }))
    expect(ages.getByText('AAPL').closest('li')).toHaveTextContent(/AAPL from Nov 5/)
    expect(ages.getByText('MSFT').closest('li')).toHaveTextContent(/MSFT from Nov 3/)
    expect(confirm().getByText('1 of these will be a new official prediction in your log. MSFT was rated in the last 30 days, so it won’t be.')).toBeInTheDocument()
    await user.click(confirm().getByRole('button', { name: 'Write 2 new reports' }))
    expect(bridge.addToLine).toHaveBeenCalledWith(['AAPL', 'MSFT'], { existing: 'full' })
    expect(await screen.findByText('Refreshing 2 reports')).toBeInTheDocument()
    // The selection is put away.
    expect(side().queryByRole('toolbar', { name: 'Selected reports' })).toBeNull()
  })

  test('of several, one that can’t be added is listed, and only the rest are written', async () => {
    bridge.planLine.mockResolvedValueOnce(ok({ items: [lineItem('AAPL')], skipped: [{ query: 'MSFT', reason: 'MSFT is already in the line.' }], line: line() }))
    const { user } = await renderApp()
    await user.keyboard('{Meta>}')
    await user.click(rowOf('AAPL'))
    await user.click(rowOf('MSFT'))
    await user.keyboard('{/Meta}')
    fireEvent.contextMenu(rowOf('AAPL'), { clientX: 40, clientY: 300 })
    await user.click(screen.getByRole('menuitem', { name: 'Refresh 2 selected…' }))
    expect(within(await confirm().findByRole('list', { name: 'Left out' })).getByText('MSFT is already in the line.')).toBeInTheDocument()
    await user.click(confirm().getByRole('button', { name: 'Write a new report' }))
    expect(bridge.addToLine).toHaveBeenCalledWith(['AAPL'], { existing: 'full' })
  })

  test('while a report is being written, says it waits its turn', async () => {
    const { user } = await renderApp()
    emit('line_changed', line({ writing: lineItem('NVDA', { run_id: 'run-l1' }) }))
    await refreshFromMenu(user, 'AAPL')
    expect(await confirm().findByText('It starts once the reports before it are done.')).toBeInTheDocument()
    await user.click(confirm().getByRole('button', { name: 'Write a new report' }))
    expect(await screen.findByText('AAPL is in the line')).toBeInTheDocument()
  })

  test('one already in the line says so, with nothing to start', async () => {
    bridge.planLine.mockResolvedValueOnce(ok({ items: [], skipped: [{ query: 'AAPL', reason: 'AAPL is already in the line.' }], line: line() }))
    const { user } = await renderApp()
    await refreshFromMenu(user, 'AAPL')
    expect(await confirm().findByText('AAPL is already in the line.')).toBeInTheDocument()
    expect(confirm().queryByRole('button', { name: /Write/ })).toBeNull()
    await user.click(confirm().getByRole('button', { name: 'Close' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  })

  test('when the check or the adding fails, says why and stays open', async () => {
    bridge.planLine.mockResolvedValueOnce(fail('The engine is busy.'))
    const { user } = await renderApp()
    await refreshFromMenu(user, 'AAPL')
    expect(await confirm().findByText('The engine is busy.')).toBeInTheDocument()
    await user.click(confirm().getByRole('button', { name: 'Close' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())

    bridge.addToLine.mockResolvedValueOnce(fail('The line is full.'))
    await refreshFromMenu(user, 'AAPL')
    await user.click(await confirm().findByRole('button', { name: 'Write a new report' }))
    expect(await confirm().findByText('The line is full.')).toBeInTheDocument()
    expect(screen.getByRole('dialog')).toBeInTheDocument()
  })
})

describe('Refresh on the report page', () => {
  test('the toolbar’s button asks about the company on show, and Esc closes it', async () => {
    const { user } = await renderApp()
    await openReport(user, 'AAPL')
    await user.click(screen.getByRole('button', { name: 'Refresh' }))
    expect(bridge.planLine).toHaveBeenCalledWith(['AAPL'], { existing: 'update', sections: [] })
    expect(await confirm().findByText(/^Your latest AAPL report is from Nov 5/)).toBeInTheDocument()
    await user.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(bridge.addToLine).not.toHaveBeenCalled()

    await user.click(screen.getByRole('button', { name: 'Refresh' }))
    await user.click(await confirm().findByRole('button', { name: 'Write a new report' }))
    expect(bridge.addToLine).toHaveBeenCalledWith(['AAPL'], { existing: 'full' })
    // You stay on the report you were reading.
    expect(document.querySelector('.win')).toHaveClass('on-report')
  })
})

describe('a second Refresh while the confirm is open', () => {
  test('asks about the new company, and Write adds that one', async () => {
    const { user } = await renderApp()
    await refreshFromMenu(user, 'AAPL')
    expect(await confirm().findByText(/^Your latest AAPL report is from Nov 5/)).toBeInTheDocument()
    // On screen the sheet's scrim covers the sidebar; a Refresh that still reaches the app is kept.
    await refreshFromMenu(user, 'MSFT')
    await waitFor(() => expect(bridge.planLine).toHaveBeenLastCalledWith(['MSFT'], { existing: 'update', sections: [] }))
    expect(await confirm().findByText(/^Your latest MSFT report is from Nov 3/)).toBeInTheDocument()
    await user.click(confirm().getByRole('button', { name: 'Write a new report' }))
    expect(bridge.addToLine).toHaveBeenCalledWith(['MSFT'], { existing: 'full' })
  })
})

// ---------- the per-section confirm (spec section 2): a company with a finished report ----------

// plan_line with existing "update", as the engine answers for AAPL: four of its six sections out
// of date, each with the calls its rewrite takes (19 in all, at most 27 if the rating changes).
// Written at noon on 5 Nov on this Mac's clock, so it is 5 Nov in every time zone.
const WRITTEN = new Date(2026, 10, 5, 12).toISOString()
const status = (key: SectionName, title: string, out: boolean, why: string, calls = 3): SectionStatus => ({
  key,
  title,
  written_at: WRITTEN,
  out_of_date: out,
  why,
  from_report_id: 'r-aapl-2',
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
const updateItem = (ticker: string, over: Partial<LineItem> = {}): LineItem => lineItem(ticker, { kind: 'update', statuses: STATUSES, calls: 19, calls_max: 27, ...over })
const updatePlan = (items: LineItem[] = [updateItem('AAPL')]) => ok({ items, skipped: [], line: line() })
// What the engine answers the one-company check (sections: []) for a company with nothing out of
// date and no official slot open: an update with every section current, which the line's queue
// (several companies, a group, the Watchlist) would leave out as up to date.
const CURRENT = STATUSES.map((s) => ({ ...s, out_of_date: false }))
const upToDateItem = (ticker: string) => updateItem(ticker, { official: false, sections: [], statuses: CURRENT, calls: 0, calls_max: 31 })

// The sheet on its own, as App opens it for AAPL.
function openConfirm() {
  bridge.planLine.mockResolvedValueOnce(updatePlan())
  const onStart = vi.fn<(ask: RefreshAsk) => Promise<string | null>>(async () => null)
  const onClose = vi.fn()
  const user = userEvent.setup()
  render(<RefreshSheet asked={[{ ticker: 'AAPL', created_at: WRITTEN }]} busy={false} onStart={onStart} onClose={onClose} />)
  return { user, onStart, onClose }
}
const sections = async () => within(await confirm().findByRole('table', { name: 'Sections' }))

describe('the per-section confirm', () => {
  test('the confirm ticks the out-of-date sections and sends exactly those', async () => {
    const { user, onStart } = openConfirm()
    expect(bridge.planLine).toHaveBeenCalledWith(['AAPL'], { existing: 'update', sections: [] })
    const table = await sections()
    // One row per section: its title, the day it was written, why, and the tick box.
    const rows = table.getAllByRole('row').slice(1)
    expect(rows.map((row) => within(row).getAllByRole('cell').map((cell) => cell.textContent))).toEqual([
      ['The business', 'Nov 5', 'No new 10-K', ''],
      ['Risks', 'Nov 5', 'New 10-Q on Oct 30', ''],
      ['Recent results', 'Nov 5', 'New 10-Q on Oct 30', ''],
      ['News and views', 'Nov 5', '21 days old', ''],
      ['Industry trends', 'Nov 5', 'No new peer 10-K', ''],
      ['What to watch', 'Nov 5', 'New 10-Q on Oct 30', '']
    ])
    const ticked = table.getAllByRole('checkbox').map((box) => (box as HTMLInputElement).checked)
    expect(ticked).toEqual([false, true, true, true, false, true])
    expect(confirm().getByText(/^Your latest AAPL report is from Nov 5/)).toBeInTheDocument()
    expect(confirm().getByText(ALWAYS_REDONE)).toBeInTheDocument()
    expect(confirm().getByText('About 19 AI calls (up to 27 if the rating changes), about 2 min.')).toBeInTheDocument()
    expect(confirm().getByText('It will be a new official prediction in your log.')).toBeInTheDocument()
    await user.click(confirm().getByRole('button', { name: 'Rewrite 4 sections' }))
    expect(onStart).toHaveBeenCalledWith({ tickers: ['AAPL'], existing: 'update', sections: ['risks', 'results', 'news', 'watch'] })
  })

  test('a tick goes on or off by click, by its title or by Space, and the cost follows; Return starts nothing', async () => {
    const { user, onStart } = openConfirm()
    const table = await sections()
    // The cost line is a polite live region that stays put, so a screen reader hears it change.
    const cost = confirm().getByText('About 19 AI calls (up to 27 if the rating changes), about 2 min.')
    expect(cost).toHaveAttribute('aria-live', 'polite')
    await user.click(table.getByRole('checkbox', { name: 'Risks' }))
    // 5 + 4 + 5, and at most The business's, Risks' and Industry trends' check and rewrite.
    expect(cost).toHaveTextContent('About 14 AI calls (up to 28 if the rating changes), about 2 min.')
    expect(confirm().getByRole('button', { name: 'Rewrite 3 sections' })).toBeInTheDocument()
    // The title is the box's label.
    await user.click(table.getByText('The business'))
    expect(table.getByRole('checkbox', { name: 'The business' })).toBeChecked()
    // 3 + 5 + 4 + 5, and at most Risks' and Industry trends' check and rewrite.
    expect(confirm().getByText('About 17 AI calls (up to 27 if the rating changes), about 2 min.')).toBeInTheDocument()
    table.getByRole('checkbox', { name: 'Industry trends' }).focus()
    await user.keyboard(' ')
    expect(table.getByRole('checkbox', { name: 'Industry trends' })).toBeChecked()
    await user.keyboard('{Enter}')
    expect(onStart).not.toHaveBeenCalled()
    // Sent in report order, whatever order they were ticked in.
    await user.click(confirm().getByRole('button', { name: 'Rewrite 5 sections' }))
    expect(onStart).toHaveBeenCalledWith({ tickers: ['AAPL'], existing: 'update', sections: ['business', 'results', 'news', 'trends', 'watch'] })
  })

  test('unticking everything offers the numbers only', async () => {
    const { user, onStart } = openConfirm()
    const table = await sections()
    for (const name of ['Risks', 'Recent results', 'News and views', 'What to watch']) await user.click(table.getByRole('checkbox', { name }))
    expect(confirm().queryByRole('button', { name: /^Rewrite/ })).toBeNull()
    // Each carried section may still be checked against a changed rating, and rewritten.
    expect(confirm().getByText('No AI calls (up to 31 if the rating changes), about a minute.')).toBeInTheDocument()
    await user.click(confirm().getByRole('button', { name: 'Update the numbers only' }))
    expect(onStart).toHaveBeenCalledWith({ tickers: ['AAPL'], existing: 'update', sections: [] })
  })

  test('a full report is still one click away', async () => {
    const { user, onStart } = openConfirm()
    await user.click(await confirm().findByRole('button', { name: 'Write a full report instead' }))
    expect(onStart).toHaveBeenCalledWith({ tickers: ['AAPL'], existing: 'full' })
    expect(onStart).toHaveBeenCalledTimes(1)
  })

  test('while it starts, nothing can be clicked twice; when it can’t, it says why and stays open', async () => {
    const { user, onStart, onClose } = openConfirm()
    let answer: (why: string | null) => void = () => {}
    onStart.mockImplementationOnce(() => new Promise((resolve) => (answer = resolve)))
    const table = await sections()
    await user.click(confirm().getByRole('button', { name: 'Rewrite 4 sections' }))
    expect(confirm().getByRole('button', { name: 'Starting…' })).toBeDisabled()
    expect(confirm().getByRole('button', { name: 'Write a full report instead' })).toBeDisabled()
    expect(table.getByRole('checkbox', { name: 'Risks' })).toBeDisabled()
    answer('The line is full.')
    expect(await confirm().findByText('The line is full.')).toBeInTheDocument()
    expect(onClose).not.toHaveBeenCalled()
    expect(table.getByRole('checkbox', { name: 'Risks' })).toBeEnabled()
  })
})

describe('a confirm with nothing out of date', () => {
  test('one company still lists its sections, and offers the numbers only, any section or a full report', async () => {
    bridge.planLine.mockResolvedValueOnce(updatePlan([upToDateItem('AAPL')]))
    const onStart = vi.fn<(ask: RefreshAsk) => Promise<string | null>>(async () => null)
    const user = userEvent.setup()
    render(<RefreshSheet asked={[{ ticker: 'AAPL', created_at: WRITTEN }]} busy={false} onStart={onStart} onClose={vi.fn()} />)
    // Asked with no section ticked yet, so the check never leaves it out as up to date.
    expect(bridge.planLine).toHaveBeenCalledWith(['AAPL'], { existing: 'update', sections: [] })
    const table = await sections()
    expect(table.getAllByRole('checkbox').map((box) => (box as HTMLInputElement).checked)).toEqual([false, false, false, false, false, false])
    expect(confirm().getByText('No AI calls (up to 31 if the rating changes), about a minute.')).toBeInTheDocument()
    expect(confirm().getByText('It won’t be an official prediction: AAPL was rated in the last 30 days.')).toBeInTheDocument()
    expect(confirm().getByRole('button', { name: 'Write a full report instead' })).toBeEnabled()
    await user.click(confirm().getByRole('button', { name: 'Update the numbers only' }))
    expect(onStart).toHaveBeenCalledWith({ tickers: ['AAPL'], existing: 'update', sections: [] })
  })

  test('one company: a section ticked by hand is rewritten, and the full report is one click away', async () => {
    bridge.planLine.mockResolvedValueOnce(updatePlan([upToDateItem('AAPL')]))
    const onStart = vi.fn<(ask: RefreshAsk) => Promise<string | null>>(async () => null)
    const user = userEvent.setup()
    render(<RefreshSheet asked={[{ ticker: 'AAPL', created_at: WRITTEN }]} busy={false} onStart={onStart} onClose={vi.fn()} />)
    await user.click((await sections()).getByRole('checkbox', { name: 'Risks' }))
    await user.click(confirm().getByRole('button', { name: 'Rewrite 1 section' }))
    expect(onStart).toHaveBeenLastCalledWith({ tickers: ['AAPL'], existing: 'update', sections: ['risks'] })
  })

  test('several all up to date offer full reports only, for all of them', async () => {
    const skipped = ['AAPL', 'MSFT'].map((t) => ({ query: t, reason: `${t} is up to date.`, kind: 'up_to_date' as const }))
    bridge.planLine.mockResolvedValueOnce(ok({ items: [], skipped, line: line(), next_slots: [{ day: '2026-12-08', count: 2 }] }))
    const onStart = vi.fn<(ask: RefreshAsk) => Promise<string | null>>(async () => null)
    const user = userEvent.setup()
    const asked = [
      { ticker: 'AAPL', created_at: WRITTEN },
      { ticker: 'MSFT', created_at: WRITTEN }
    ]
    render(<RefreshSheet asked={asked} busy={false} onStart={onStart} onClose={vi.fn()} />)
    // Several are asked as the line's queue would write them.
    expect(bridge.planLine).toHaveBeenCalledWith(['AAPL', 'MSFT'], { existing: 'update' })
    expect(await confirm().findByText(allUpToDate(2))).toBeInTheDocument()
    expect(confirm().getByText('The next 2 official slots open Dec 8.')).toBeInTheDocument()
    expect(confirm().queryByRole('button', { name: /^Update/ })).toBeNull()
    await user.click(confirm().getByRole('button', { name: 'Write full reports instead' }))
    expect(onStart).toHaveBeenCalledWith({ tickers: ['AAPL', 'MSFT'], existing: 'full' })
  })

  test('of several, the full reports include those found up to date', async () => {
    bridge.planLine.mockResolvedValueOnce(ok({ items: [updateItem('AAPL')], skipped: [{ query: 'MSFT', reason: 'MSFT is up to date.', kind: 'up_to_date' }], line: line() }))
    const onStart = vi.fn<(ask: RefreshAsk) => Promise<string | null>>(async () => null)
    const user = userEvent.setup()
    const asked = [
      { ticker: 'AAPL', created_at: WRITTEN },
      { ticker: 'MSFT', created_at: WRITTEN }
    ]
    render(<RefreshSheet asked={asked} busy={false} onStart={onStart} onClose={vi.fn()} />)
    expect(within(await confirm().findByRole('list', { name: 'Left out' })).getByText('MSFT is up to date.')).toBeInTheDocument()
    await user.click(confirm().getByRole('button', { name: 'Write full reports instead' }))
    expect(onStart).toHaveBeenCalledWith({ tickers: ['AAPL', 'MSFT'], existing: 'full' })
  })
})

describe('Refresh in the app, section by section', () => {
  test('from the sidebar, the update goes into the line with the ticked sections', async () => {
    bridge.planLine.mockResolvedValueOnce(updatePlan())
    const { user } = await renderApp()
    await refreshFromMenu(user, 'AAPL')
    const table = await sections()
    await user.click(table.getByRole('checkbox', { name: 'News and views' }))
    await user.click(confirm().getByRole('button', { name: 'Rewrite 3 sections' }))
    expect(bridge.addToLine).toHaveBeenCalledWith(['AAPL'], { existing: 'update', sections: ['risks', 'results', 'watch'] })
    expect(await screen.findByText('Refreshing AAPL')).toBeInTheDocument()
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  })

  test('Write a full report instead adds a full report', async () => {
    bridge.planLine.mockResolvedValueOnce(updatePlan())
    const { user } = await renderApp()
    await openReport(user, 'AAPL')
    await user.click(screen.getByRole('button', { name: 'Refresh' }))
    await user.click(await confirm().findByRole('button', { name: 'Write a full report instead' }))
    expect(bridge.addToLine).toHaveBeenCalledWith(['AAPL'], { existing: 'full' })
    expect(await screen.findByText('Refreshing AAPL')).toBeInTheDocument()
  })

  // AAPL with four sections out of date, MSFT with none (the numbers only), both selected.
  async function refreshTwo() {
    const numbersOnly = STATUSES.map((s) => ({ ...s, out_of_date: false }))
    bridge.planLine.mockResolvedValueOnce(updatePlan([updateItem('AAPL'), updateItem('MSFT', { official: false, statuses: numbersOnly, calls: 0, calls_max: 31 })]))
    const { user } = await renderApp()
    await user.keyboard('{Meta>}')
    await user.click(rowOf('AAPL'))
    await user.click(rowOf('MSFT'))
    await user.keyboard('{/Meta}')
    fireEvent.contextMenu(rowOf('MSFT'), { clientX: 40, clientY: 300 })
    await user.click(screen.getByRole('menuitem', { name: 'Refresh 2 selected…' }))
    return user
  }

  test('several selected: each says what it rewrites, with the total, and each rewrites what is out of date', async () => {
    const user = await refreshTwo()
    const ages = within(await confirm().findByRole('list', { name: 'Latest reports' }))
    expect(ages.getByText('AAPL').closest('li')).toHaveTextContent(/^AAPL from Nov 5, .* · 4 sections$/)
    expect(ages.getByText('MSFT').closest('li')).toHaveTextContent(/^MSFT from Nov 3, .* · Numbers only$/)
    // No tick boxes for several: each company rewrites whatever is out of date at its turn, as the
    // line under the list says.
    expect(confirm().queryByRole('table')).toBeNull()
    expect(confirm().getByText(EACH_AT_ITS_TURN)).toBeInTheDocument()
    expect(confirm().getByText('About 19 AI calls (up to 58 if the rating changes), about 3 min in all.')).toBeInTheDocument()
    await user.click(confirm().getByRole('button', { name: 'Update 2 reports' }))
    expect(bridge.addToLine).toHaveBeenCalledWith(['AAPL', 'MSFT'], { existing: 'update' })
    expect(await screen.findByText('Refreshing 2 reports')).toBeInTheDocument()
  })

  test('several selected can still be written as full reports', async () => {
    const user = await refreshTwo()
    await user.click(await confirm().findByRole('button', { name: 'Write full reports instead' }))
    expect(bridge.addToLine).toHaveBeenCalledWith(['AAPL', 'MSFT'], { existing: 'full' })
    expect(await screen.findByText('Refreshing 2 reports')).toBeInTheDocument()
  })
})
