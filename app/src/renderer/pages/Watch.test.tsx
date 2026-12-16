// The Watchlist as Liam uses it ("Signal, open", 15 Dec 2026): the sidebar row and ⌘J open it; the
// tabs switch lists; the rows go by move or by report; "Up and down" counts them; a line says what
// needs a look; a company opens on the right with its chart, numbers, alerts and note; lists are
// made, renamed, deleted and brought back; companies are added, taken out and put back; 2 to 6
// ticked compare on one chart; a Mac notification's click opens its company.

import { screen, waitFor, within } from '@testing-library/react'
import { describe, expect, test } from 'vitest'

import { renderApp } from '../test/app'
import { bridge, emit, menu, openWatch } from '../test/bridge'
import { dragAreas, describe as named } from '../test/dragMap'
import { WATCH_ROWS } from '../test/watch'

const sidebar = () => within(screen.getByRole('complementary', { name: 'Sidebar' }))
const tabs = () => within(screen.getByRole('navigation', { name: 'Watchlists' }))
const listRows = () => [...document.querySelectorAll('.watchv .wrow > button .wco b')].map((b) => b.childNodes[0]?.textContent)
const detail = () => document.querySelector('.watchv .wdet') as HTMLElement
// The lists the company on the right says it is in.
const inLists = () => [...detail().querySelectorAll('.mchip')].map((c) => c.textContent)

async function openWatch_() {
  const app = await renderApp()
  await app.user.click(sidebar().getByRole('button', { name: /Watchlist/ }))
  await screen.findByRole('navigation', { name: 'Watchlists' })
  return app
}

describe('opening it', () => {
  test('from the sidebar, with the count of companies with new alerts, and from ⌘J', async () => {
    const app = await renderApp()
    await waitFor(() => expect(sidebar().getByRole('button', { name: /Watchlist/ })).toHaveTextContent('1'))
    menu('watch')
    await screen.findByRole('navigation', { name: 'Watchlists' })
    expect(screen.getByRole('heading', { name: 'All watched' })).toBeInTheDocument()
    void app
  })

  test('nothing on the page drags the window', async () => {
    await openWatch_()
    expect(dragAreas(document.querySelector('.pagebody') as Element).map(named)).toEqual([])
  })

  test('All watched groups the companies by list, and the strip says what needs a look', async () => {
    await openWatch_()
    expect(listRows()).toEqual(['AMD', 'MU', 'MU', 'LULU'])
    const strip = within(screen.getByRole('region', { name: 'Needs a look' }))
    expect(strip.getByText(/2 need a look/)).toBeInTheDocument()
    const said = strip.getAllByRole('button')
    expect(said.map((b) => b.textContent)).toEqual(['AMD up 23.1% in the 4 days since the Nov 7 report, 19.8 points ahead of the S&P 500', 'MU up 17.6% since the Nov 8 report'])
    // The line is short; the whole sentence is on hover.
    expect(said[0]).toHaveAttribute('title', "Up 23.1% in the 4 days since the Nov 7 report, 19.8 points ahead of the S&P 500. It's rated Hold.")
  })

  test('a list with nothing to look at says so', async () => {
    const page = (await bridge.getWatchlist()).result!
    bridge.getWatchlist.mockResolvedValue({ ok: true, result: { ...page, rows: page.rows.map((r) => ({ ...r, unseen: 0, reasons: [] })) } })
    await openWatch_()
    expect(screen.getByText('Nothing here needs a look today.')).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Needs a look' })).toBeNull()
  })
})

// The sample companies with these moves since their reports, all four in Core.
async function withMoves(moves: Partial<Record<string, number | null>>, dates: Partial<Record<string, string>> = {}) {
  const page = (await bridge.getWatchlist()).result!
  const rows = [...page.rows.filter((r) => r.ticker !== 'LULU'), { ...WATCH_ROWS.TSLA, lists: [1] }, { ...WATCH_ROWS.LULU, lists: [1] }].map((r) => ({
    ...r,
    since_report: r.ticker in moves ? moves[r.ticker]! : r.since_report,
    levels: r.levels && dates[r.ticker] ? { ...r.levels, report_date: dates[r.ticker]! } : r.levels
  }))
  const lists = page.lists.map((l) => (l.list_id === 1 ? { ...l, ciks: rows.map((r) => r.cik), count: rows.length } : l))
  bridge.getWatchlist.mockResolvedValue({ ok: true, result: { ...page, lists, rows } })
}
const upDown = () => screen.getByRole('region', { name: 'Up and down since the report' })
const sideRows = (tone: 'up' | 'down') => [...upDown().querySelectorAll(`.wside.${tone} .wudr`)].map((b) => b.textContent)

describe('the order', () => {
  test('the biggest move first, down to the worst, or the newest report first; the choice is kept', async () => {
    await withMoves({ AMD: -0.08, MU: 0.02, TSLA: 0.05 }, { AMD: '2026-11-10', MU: '2026-11-12', TSLA: '2026-11-08' })
    const app = await openWatch_()
    await app.user.click(tabs().getByRole('button', { name: /Core/ }))
    const order = within(screen.getByRole('group', { name: 'Order the list' }))
    expect(order.getByRole('button', { name: 'Biggest move' })).toHaveAttribute('aria-pressed', 'true')
    // A company with no report has no move and no day, so it comes last either way.
    expect(listRows()).toEqual(['TSLA', 'MU', 'AMD', 'LULU'])
    await app.user.click(order.getByRole('button', { name: 'Newest report' }))
    expect(listRows()).toEqual(['MU', 'AMD', 'TSLA', 'LULU'])
    app.unmount()
    await openWatch_()
    expect(screen.getByRole('button', { name: 'Newest report' })).toHaveAttribute('aria-pressed', 'true')
    expect(listRows().slice(0, 4)).toEqual(['MU', 'AMD', 'TSLA', 'LULU'])
  })

  test('the arrow keys follow the order on show, and the CSV and the queue do too', async () => {
    await withMoves({ AMD: -0.08, MU: 0.02, TSLA: 0.05 })
    const { user } = await openWatch_()
    await user.click(tabs().getByRole('button', { name: /Core/ }))
    await user.click(document.querySelector('.wlist [data-cik="723125"]') as HTMLElement)
    await user.keyboard('{ArrowDown}')
    await waitFor(() => expect(detail()).toHaveTextContent('Advanced Micro Devices'))
    await user.click(screen.getByRole('button', { name: 'Export CSV' }))
    const csv = bridge.saveCsv.mock.lastCall![1]
    expect(csv.trim().split('\n').slice(1).map((l) => l.split(',')[0])).toEqual(['TSLA', 'MU', 'AMD', 'LULU'])
  })
})

describe('the bars, and up and down', () => {
  test('a row says the move, then the report’s price to now; its bar grows from the centre', async () => {
    await withMoves({ AMD: -0.04, MU: 0.02, TSLA: 0.08 })
    const { user } = await openWatch_()
    await user.click(tabs().getByRole('button', { name: /Core/ }))
    const row = document.querySelector('.wlist [data-cik="2488"]') as HTMLElement
    expect(row.querySelector('.wsince')).toHaveTextContent('−4.0%$449.04 → $552.90')
    const bar = row.querySelector('.wdv i') as HTMLElement
    expect(bar).toHaveClass('down')
    expect(bar.style.right).toBe('50%')
    expect(bar.style.width).toBe('25%')
    // Both ends are named, and no smaller than 8%.
    expect(document.querySelector('.waxis .wends')).toHaveTextContent('−8%Report price+8%')
    // No report: no bar, and no move.
    const none = document.querySelector('.wlist [data-cik="1397187"]') as HTMLElement
    expect(none.querySelector('.wdv i')).toBeNull()
    expect(none).toHaveTextContent('No report yet')
    expect(none.querySelector('.wsince')).toHaveTextContent('—$107.45')
  })

  test('a move that shows as zero has no sign and no colour, and is on neither side', async () => {
    await withMoves({ AMD: -0.0004, MU: 0.02, TSLA: -0.05 })
    const { user } = await openWatch_()
    await user.click(tabs().getByRole('button', { name: /Core/ }))
    const move = document.querySelector('.wlist [data-cik="2488"] .wsince b') as HTMLElement
    expect(move.textContent).toBe('0.0%')
    expect(move).toHaveClass('flat')
    expect(document.querySelector('.whead .meta')).toHaveTextContent('4 companies · −1.0% average since the report · 1 up, 1 down, 1 flat')
    expect(sideRows('up').map((t) => t?.slice(0, 2))).toEqual(['MU'])
    expect(sideRows('down').map((t) => t?.slice(0, 4))).toEqual(['TSLA'])
    expect(document.querySelector('.watchv')!.textContent).not.toMatch(/[+−]0\.0%/)
  })

  test('counts, averages and the biggest each way; a row there picks its company', async () => {
    await withMoves({ AMD: -0.08, MU: 0.02, TSLA: -0.04 })
    const { user } = await openWatch_()
    await user.click(tabs().getByRole('button', { name: /Core/ }))
    expect(upDown().querySelector('.wbal')).toHaveTextContent('1 up · 33%2 down · 67%')
    expect([...upDown().querySelectorAll('.wstat > b')].map((b) => b.textContent)).toEqual(['+2.0%', '−6.0%', 'MU +2.0%', 'AMD −8.0%'])
    expect(sideRows('down').map((t) => t?.replace(/[−+].*/, ''))).toEqual(['AMD', 'TSLA'])
    await user.click(upDown().querySelector('.wside.up .wudr') as HTMLElement)
    await waitFor(() => expect(detail()).toHaveTextContent('Micron Technology'))
  })

  test('with every mover up, the other side is a plain none, not a red one', async () => {
    await withMoves({ AMD: 0.04, MU: 0.02, TSLA: 0.08 })
    const { user } = await openWatch_()
    await user.click(tabs().getByRole('button', { name: /Core/ }))
    const down = within(upDown()).getByText('0 down · 0%')
    expect(down).toHaveClass('flat')
    expect([...upDown().querySelectorAll('.wstat.flat > b')].map((b) => b.textContent)).toEqual(['—', '—'])
    expect(upDown().querySelector('.wside.down')).toHaveTextContent('Down since the report 0None')
  })

  test('one company with a move is said by its row, with nothing to count or order', async () => {
    await withMoves({ AMD: 0.04, MU: null, TSLA: null })
    const { user } = await openWatch_()
    await user.click(tabs().getByRole('button', { name: /Core/ }))
    expect(document.querySelector('.wlist [data-cik="2488"] .wsince')).toHaveTextContent('+4.0%')
    expect(screen.queryByRole('region', { name: 'Up and down since the report' })).toBeNull()
    expect(screen.queryByRole('group', { name: 'Order the list' })).toBeNull()
  })

  test('with no report in the list there is nothing to count or order', async () => {
    const { user } = await openWatch_()
    await user.click(tabs().getByRole('button', { name: /No report yet/ }))
    expect(screen.queryByRole('region', { name: 'Up and down since the report' })).toBeNull()
    expect(screen.queryByRole('group', { name: 'Order the list' })).toBeNull()
    expect(document.querySelector('.waxis')).toBeNull()
  })
})

describe('a company', () => {
  test('opens on the right with its numbers, its lists and the rating-change price; its alerts are marked seen', async () => {
    const { user } = await openWatch_()
    await user.click(screen.getAllByRole('button', { name: /^AMD/ })[0])
    await waitFor(() => expect(detail()).toHaveTextContent('Advanced Micro Devices'))
    expect(detail()).toHaveTextContent('below $297.54 → Sell')
    expect(inLists()).toEqual(['Core'])
    expect(within(detail()).getByRole('button', { name: 'Take AMD out of Core' })).toBeInTheDocument()
    await waitFor(() => expect(bridge.markWatchSeen).toHaveBeenCalledWith([2488]))
    expect(await within(detail()).findByText(/more than 10% above/)).toBeInTheDocument()
  })

  test('whose report was deleted goes by its prediction, and has no report to open', async () => {
    const page = (await bridge.getWatchlist()).result!
    const rows = page.rows.map((r) => (r.ticker === 'AMD' ? { ...r, levels: { ...r.levels!, source: 'prediction' as const, report_id: null } } : r))
    bridge.getWatchlist.mockResolvedValue({ ok: true, result: { ...page, rows } })
    const { user } = await openWatch_()
    await user.click(screen.getAllByRole('button', { name: /^AMD/ })[0])
    await waitFor(() => expect(detail().querySelector('.wsph')).toHaveTextContent(/Nov 7 prediction · /))
    expect(within(detail()).queryByRole('button', { name: 'Open report' })).toBeNull()
    expect(within(detail()).queryByRole('button', { name: 'Dig deeper' })).toBeNull()
    expect(within(detail()).getByRole('button', { name: /Queue an update/ })).toBeInTheDocument()
  })

  test('its move since the report shows as a sentence with a small line, once, and not without a move', async () => {
    const { user } = await openWatch_()
    await user.click(screen.getAllByRole('button', { name: /^AMD/ })[0])
    await waitFor(() => expect(detail()).toHaveTextContent('Advanced Micro Devices'))
    const move = detail().querySelector('.wmove') as HTMLElement
    expect(move).toHaveClass('big')
    expect(move).toHaveTextContent("Up 23.1% in the 4 days since the Nov 7 report, 19.8 points ahead of the S&P 500. It's rated Hold.")
    expect(move.querySelector('svg.wspark.up path')).not.toBeNull()
    expect(detail().querySelector('.reasons')).toBeNull()
    await user.click(screen.getAllByRole('button', { name: /^MU/ })[0])
    await waitFor(() => expect(detail()).toHaveTextContent('Micron'))
    expect(detail().querySelector('.wmove')).toBeNull()
    expect(detail().querySelector('.reasons li.moved')).toHaveTextContent('Up 17.6% since the Nov 8 report.')
  })

  test('a note is saved as it is typed', async () => {
    const { user } = await openWatch_()
    await user.click(screen.getAllByRole('button', { name: /^MU/ })[0])
    await user.type(screen.getByRole('textbox', { name: 'Note on MU' }), 'Wait for the refresh')
    await waitFor(() => expect(bridge.setWatchNote).toHaveBeenLastCalledWith(723125, 'Wait for the refresh'), { timeout: 2000 })
  })

  test('a note typed just before leaving the company is still saved', async () => {
    const { user } = await openWatch_()
    // A company with no report yet: clicking the next company saves it.
    await user.click(screen.getAllByRole('button', { name: /^LULU/ })[0])
    await user.type(screen.getByRole('textbox', { name: 'Note on LULU' }), 'Wait for Q3')
    await user.click(screen.getAllByRole('button', { name: /^AMD/ })[0])
    await waitFor(() => expect(bridge.setWatchNote).toHaveBeenCalledWith(expect.any(Number), 'Wait for Q3'))
    // A company with a report, then ⌘N (the page goes before the field loses focus).
    bridge.setWatchNote.mockClear()
    await user.click(screen.getAllByRole('button', { name: /^MU/ })[0])
    await user.type(screen.getByRole('textbox', { name: 'Note on MU' }), 'Trim above 900')
    menu('new')
    await waitFor(() => expect(bridge.setWatchNote).toHaveBeenCalledWith(723125, 'Trim above 900'))
  })

  test('an alert switched off is sent for that company', async () => {
    const { user } = await openWatch_()
    await user.click(screen.getAllByRole('button', { name: /^MU/ })[0])
    await user.click(await screen.findByRole('checkbox', { name: /moves 10% from the report/ }))
    expect(bridge.setWatchAlerts).toHaveBeenCalledWith([723125], { move: 0 })
  })

  test('with no report: says so and offers to queue one', async () => {
    const { user } = await openWatch_()
    await user.click(tabs().getByRole('button', { name: /No report yet/ }))
    expect(listRows()).toEqual(['LULU'])
    expect(detail()).toHaveTextContent('LULU has no report yet.')
    expect(detail()).toHaveTextContent('It’s in the report line.')
  })
})

describe('lists', () => {
  test('make one, add a ticker to it, rename it, and the tab follows', async () => {
    const { user } = await openWatch_()
    await user.click(tabs().getByRole('button', { name: 'New list' }))
    await user.type(screen.getByRole('textbox', { name: 'New list name' }), 'Bets{Enter}')
    await screen.findByRole('heading', { name: 'Bets' })
    await user.type(screen.getByRole('textbox', { name: 'Add a ticker' }), 'tsla{Enter}')
    await waitFor(() => expect(listRows()).toEqual(['TSLA']))
    expect(bridge.addToWatchlist).toHaveBeenCalledWith(3, ['tsla'])
    await user.click(screen.getByRole('button', { name: 'Rename' }))
    const field = screen.getByRole('textbox', { name: 'List name' })
    await user.clear(field)
    await user.type(field, 'Big bets{Enter}')
    await screen.findByRole('heading', { name: 'Big bets' })
    expect(tabs().getByRole('button', { name: /Big bets/ })).toHaveAttribute('aria-current', 'page')
  })

  test('a ticker that isn’t covered is refused in plain words', async () => {
    const { user } = await openWatch_()
    await user.type(screen.getByRole('textbox', { name: 'Add a ticker' }), 'ZZZZ{Enter}')
    expect(await screen.findByText(/isn’t an S&P 500 company Tearsheet covers/)).toBeInTheDocument()
  })

  test('delete a list, then Undo brings it back', async () => {
    const { user } = await openWatch_()
    await user.click(tabs().getByRole('button', { name: /Chips/ }))
    await user.click(screen.getByRole('button', { name: 'Delete list' }))
    expect(await screen.findByText('Deleted “Chips”')).toBeInTheDocument()
    expect(tabs().queryByRole('button', { name: /Chips/ })).toBeNull()
    await user.click(screen.getByRole('button', { name: 'Undo' }))
    await waitFor(() => expect(tabs().getByRole('button', { name: /Chips/ })).toHaveAttribute('aria-current', 'page'))
    expect(bridge.restoreWatchlist).toHaveBeenCalledWith(2)
  })

  test('deleting an empty list says it was empty, not that its companies are elsewhere', async () => {
    const { user } = await openWatch_()
    await user.click(tabs().getByRole('button', { name: 'New list' }))
    await user.type(screen.getByRole('textbox', { name: 'New list name' }), 'Empty{Enter}')
    await screen.findByRole('heading', { name: 'Empty' })
    await user.click(screen.getByRole('button', { name: 'Delete list' }))
    expect(await screen.findByText('Deleted “Empty”')).toBeInTheDocument()
    expect(screen.getByText('It was empty.')).toBeInTheDocument()
    expect(screen.queryByText('Its companies are still in your other lists.')).toBeNull()
  })

  test('take a company out of a list from its chip, then Undo puts it back where it was', async () => {
    const { user } = await openWatch_()
    await user.click(tabs().getByRole('button', { name: /Core/ }))
    await user.click(screen.getAllByRole('button', { name: /^MU/ })[0])
    await user.click(screen.getByRole('button', { name: 'Take MU out of Core' }))
    await waitFor(() => expect(listRows()).toEqual(['AMD']))
    await user.click(screen.getByRole('button', { name: 'Undo' }))
    await waitFor(() => expect(listRows()).toEqual(['AMD', 'MU']))
    expect(bridge.restoreWatchItems).toHaveBeenCalledWith(1, [expect.objectContaining({ cik: 723125, position: 1 })])
  })

  test('Add to a list puts a company in another list too', async () => {
    const { user } = await openWatch_()
    await user.click(screen.getAllByRole('button', { name: /^AMD/ })[0])
    await user.click(within(detail()).getByRole('button', { name: 'Add to a list' }))
    await user.click(within(screen.getByRole('dialog', { name: 'Lists for AMD' })).getByRole('checkbox', { name: /Chips/ }))
    expect(bridge.addToWatchlist).toHaveBeenCalledWith(2, ['AMD'])
    await waitFor(() => expect(inLists()).toEqual(['Core', 'Chips']))
  })
})

describe('queue, compare and alerts', () => {
  test('Queue is on while a company can be queued, even with a recent report', async () => {
    const { user } = await openWatch_()
    await user.click(tabs().getByRole('button', { name: /Chips/ }))
    // MU's report is from this week; it can still be queued as an update.
    expect(screen.getByRole('button', { name: 'Queue reports' })).toBeEnabled()
    expect(screen.getByRole('button', { name: 'Queue reports' })).toHaveAttribute('title', expect.stringMatching(/^1 not in the line/))
  })

  test('Queue is off only when every company is already in the line', async () => {
    const page = (await bridge.getWatchlist()).result!
    bridge.getWatchlist.mockResolvedValue({ ok: true, result: { ...page, rows: page.rows.map((r) => ({ ...r, queued: 'waiting' as const })) } })
    await openWatch_()
    expect(screen.getByRole('button', { name: 'Queue reports' })).toBeDisabled()
  })

  test('with nothing out of date, Queue says why in the confirm area, not a toast', async () => {
    const line = (await bridge.getLine()).result!
    const skipped = [{ query: 'AMD', reason: 'AMD is up to date.', kind: 'up_to_date' as const }]
    bridge.planLine.mockResolvedValue({ ok: true, result: { items: [], skipped, line, next_slots: [{ day: '2026-12-09', count: 1 }] } })
    const { user } = await openWatch_()
    await user.click(screen.getByRole('button', { name: 'Queue reports' }))
    expect(await screen.findByText(/are up to date\. The next official slot opens Dec 9\./)).toBeInTheDocument()
    expect(bridge.planLine).toHaveBeenCalledWith(expect.any(Array), { existing: 'update' })
    expect(screen.queryByRole('button', { name: 'Add to the line' })).toBeNull()
    expect(bridge.addToLine).not.toHaveBeenCalled()
    await user.click(screen.getByRole('button', { name: 'OK' }))
    expect(screen.queryByText(/are up to date/)).toBeNull()
  })

  test('Queue reports asks the line first, then adds on Yes', async () => {
    const page = (await bridge.getWatchlist()).result!
    bridge.getWatchlist.mockResolvedValue({ ok: true, result: { ...page, rows: page.rows.map((r) => (r.ticker === 'AMD' ? { ...r, slot_open: true } : r)) } })
    const line = (await bridge.getLine()).result!
    bridge.planLine.mockResolvedValue({ ok: true, result: { items: [{ ticker: 'AMD', name: 'Advanced Micro Devices', official: true, kind: 'update', calls: 8 }], skipped: [], line } })
    const { user } = await openWatch_()
    await user.click(screen.getByRole('button', { name: 'Queue reports' }))
    expect(await screen.findByText(/^1 update\./)).toBeInTheDocument()
    expect(bridge.planLine).toHaveBeenCalledWith(['AMD', 'MU'], { existing: 'update' })
    expect(bridge.addToLine).not.toHaveBeenCalled()
    await user.click(await screen.findByRole('button', { name: 'Add to the line' }))
    expect(bridge.addToLine).toHaveBeenCalledWith(['AMD'], { existing: 'update' })
  })

  test('two ticked compare on one chart; Back returns to the company', async () => {
    const { user } = await openWatch_()
    await user.click(screen.getByRole('checkbox', { name: 'Compare AMD' }))
    expect(screen.getByText(/tick one more to compare/)).toBeInTheDocument()
    await user.click(screen.getAllByRole('checkbox', { name: 'Compare MU' })[0])
    await screen.findByRole('heading', { name: 'Comparing 2' })
    expect(bridge.predictionPrices).toHaveBeenCalledWith([2488, 723125], expect.stringMatching(/^\d{4}-\d{2}-\d{2}$/))
    await user.click(await screen.findByRole('button', { name: 'Remove MU from the chart' }))
    expect(screen.queryByRole('heading', { name: 'Comparing 2' })).toBeNull()
    await user.click(screen.getAllByRole('checkbox', { name: 'Compare MU' })[0])
    await screen.findByRole('heading', { name: 'Comparing 2' })
    await user.click(screen.getByRole('button', { name: 'Back to one company' }))
    expect(screen.queryByRole('heading', { name: 'Comparing 2' })).toBeNull()
  })

  test('a watch_changed note updates the sidebar count and the page', async () => {
    await openWatch_()
    const calls = bridge.getWatchlist.mock.calls.length
    emit('watch_changed', { events: [], counts: { watched: 4, needs_look: 3, no_report: 1 }, notify: false })
    await waitFor(() => expect(sidebar().getByRole('button', { name: /Watchlist/ })).toHaveTextContent('3'))
    await waitFor(() => expect(bridge.getWatchlist.mock.calls.length).toBeGreaterThan(calls))
  })

  test('a Mac notification’s click opens the Watchlist on that company', async () => {
    await renderApp()
    openWatch(723125)
    await screen.findByRole('navigation', { name: 'Watchlists' })
    await waitFor(() => expect(detail()).toHaveTextContent('Micron Technology'))
  })

  test('Export CSV saves the list shown', async () => {
    const { user } = await openWatch_()
    await user.click(screen.getByRole('button', { name: 'Export CSV' }))
    expect(bridge.saveCsv).toHaveBeenCalledWith(expect.stringMatching(/^Tearsheet All watched .+\.csv$/), expect.stringContaining('AMD,Advanced Micro Devices,Core'))
  })
})

describe('the sidebar', () => {
  test('a company’s menu adds it to the watchlist', async () => {
    const { user } = await renderApp()
    const row = [...screen.getByRole('complementary', { name: 'Sidebar' }).querySelectorAll('.ri4')][0] as HTMLElement
    await user.pointer({ keys: '[MouseRight]', target: row.querySelector('.row4') as Element })
    // Two lists: a tick for each.
    await user.click(await screen.findByRole('menuitemcheckbox', { name: 'Core' }))
    await waitFor(() => expect(bridge.addToWatchlist).toHaveBeenCalledWith(1, [expect.any(String)]))
  })
})

describe('the rest of the page', () => {
  test('a load that fails says why, and Try again loads it', async () => {
    bridge.getWatchlist.mockResolvedValueOnce({ ok: false, error: { message: 'database is locked' } })
    const { user } = await renderApp()
    await user.click(sidebar().getByRole('button', { name: /Watchlist/ }))
    expect(await screen.findByText(/The watchlist didn’t load: database is locked/)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Try again' }))
    await screen.findByRole('navigation', { name: 'Watchlists' })
  })

  test('with nothing watched, it says how to start', async () => {
    bridge.getWatchlist.mockResolvedValue({ ok: true, result: { lists: [], rows: [], counts: { watched: 0, needs_look: 0, no_report: 0 }, as_of: null, prices_note: 'Prices are from Nov 6: add a Massive key in Settings to keep them current.' } })
    await openWatch_()
    expect(screen.getByText('Start a watchlist')).toBeInTheDocument()
    expect(screen.getByText(/Prices are from Nov 6/)).toBeInTheDocument()
  })

  test('Stop watching takes a company out of every list, and Undo puts it back', async () => {
    const { user } = await openWatch_()
    await user.click(screen.getAllByRole('button', { name: /^MU/ })[0])
    await user.click(within(detail()).getByRole('button', { name: 'Add to a list' }))
    await user.click(screen.getByRole('button', { name: 'Stop watching MU' }))
    await waitFor(() => expect(listRows()).toEqual(['AMD', 'LULU']))
    expect(bridge.removeFromWatchlist).toHaveBeenCalledWith(1, [723125])
    expect(bridge.removeFromWatchlist).toHaveBeenCalledWith(2, [723125])
    await user.click(screen.getByRole('button', { name: 'Undo' }))
    await waitFor(() => expect(listRows()).toEqual(['AMD', 'MU', 'MU', 'LULU']))
  })

  test('New list with a company makes the list with it in', async () => {
    const { user } = await openWatch_()
    await user.click(screen.getAllByRole('button', { name: /^AMD/ })[0])
    await user.click(within(detail()).getByRole('button', { name: 'Add to a list' }))
    await user.click(screen.getByRole('button', { name: 'New list with AMD' }))
    await user.type(screen.getByRole('textbox', { name: 'New list name' }), 'Turnarounds{Enter}')
    await waitFor(() => expect(tabs().getByRole('button', { name: /Turnarounds/ })).toBeInTheDocument())
    expect(bridge.addToWatchlist).toHaveBeenCalledWith(3, ['AMD'])
  })

  test('a group folds, and the arrow keys move through the list', async () => {
    const { user } = await openWatch_()
    const group = document.querySelectorAll('.wlist .gh')[1] as HTMLElement
    expect(group).toHaveTextContent('Chips 2')
    expect(group).toHaveAttribute('aria-expanded', 'true')
    await user.click(group)
    expect(group).toHaveAttribute('aria-expanded', 'false')
    expect(listRows()).toEqual(['AMD', 'MU'])
    await user.click(document.querySelector('.wlist [data-cik="2488"]') as HTMLElement)
    await user.keyboard('{ArrowDown}')
    await waitFor(() => expect(detail()).toHaveTextContent('Micron Technology'))
    await user.keyboard('{ArrowUp}')
    await waitFor(() => expect(detail()).toHaveTextContent('Advanced Micro Devices'))
  })

  test('the chart reads a close under the pointer, and its span changes', async () => {
    const { user } = await openWatch_()
    await user.click(screen.getAllByRole('button', { name: /^MU/ })[0])
    const svg = (await waitFor(() => detail().querySelector('.wchart svg'))) as SVGSVGElement
    svg.getBoundingClientRect = () => ({ left: 0, top: 0, width: 760, height: 260, right: 760, bottom: 260, x: 0, y: 0, toJSON: () => ({}) })
    const { fireEvent } = await import('@testing-library/react')
    fireEvent.mouseMove(svg, { clientX: 300, clientY: 100 })
    expect(detail().querySelector('.wread')).toHaveTextContent(/: \$[\d,.]+ · to base/)
    fireEvent.mouseLeave(svg)
    expect(detail().querySelector('.wread')).toHaveTextContent('Point at the chart')
    await user.click(within(detail()).getByRole('button', { name: '3M' }))
    expect(within(detail()).getByRole('button', { name: '3M' })).toHaveAttribute('aria-pressed', 'true')
  })

  test('every alert can be switched, and Open report opens it', async () => {
    const { user } = await openWatch_()
    await user.click(screen.getAllByRole('button', { name: /^AMD/ })[0])
    await user.click(await screen.findByRole('checkbox', { name: /outside the low–high range/ }))
    await user.click(screen.getByRole('checkbox', { name: /crosses the rating-change price/ }))
    await user.click(screen.getByRole('checkbox', { name: /official prediction/ }))
    expect(bridge.setWatchAlerts).toHaveBeenCalledWith([2488], { range: false })
    expect(bridge.setWatchAlerts).toHaveBeenCalledWith([2488], { trigger: false })
    expect(bridge.setWatchAlerts).toHaveBeenCalledWith([2488], { age: false })
    await user.click(within(detail()).getByRole('button', { name: 'Open report' }))
    await waitFor(() => expect(bridge.getReport).toHaveBeenCalledWith('rep-amd', expect.anything()))
  })

  test('a company can be queued from its panel, and the strip opens a company', async () => {
    const line = (await bridge.getLine()).result!
    bridge.planLine.mockResolvedValue({ ok: true, result: { items: [{ ticker: 'MU', name: 'Micron', official: false, kind: 'update', calls: 8 }], skipped: [], line } })
    const { user } = await openWatch_()
    await user.click(within(screen.getByRole('region', { name: 'Needs a look' })).getByRole('button', { name: /^MU/ }))
    await waitFor(() => expect(detail()).toHaveTextContent('Micron Technology'))
    await user.click(within(detail()).getByRole('button', { name: 'Queue an update' }))
    // The question comes where it was asked, in the company's panel.
    expect(await within(detail()).findByText(/^1 update\. About 8 AI calls/)).toBeInTheDocument()
    expect(bridge.planLine).toHaveBeenCalledWith(['MU'], { existing: 'update' })
    await user.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(screen.queryByText(/^1 update\./)).toBeNull()
  })

  test('a company with no report is planned and added as a full report', async () => {
    const page = (await bridge.getWatchlist()).result!
    bridge.getWatchlist.mockResolvedValue({ ok: true, result: { ...page, rows: page.rows.map((r) => (r.ticker === 'LULU' ? { ...r, queued: null } : r)) } })
    const line = (await bridge.getLine()).result!
    bridge.planLine.mockResolvedValue({ ok: true, result: { items: [{ ticker: 'LULU', name: 'Lululemon', official: true, kind: 'full' }], skipped: [], line } })
    const { user } = await openWatch_()
    await user.click(screen.getAllByRole('button', { name: /^LULU/ })[0])
    await user.click(await within(detail()).findByRole('button', { name: 'Queue a report' }))
    expect(await screen.findByText(/LULU: an official prediction/)).toBeInTheDocument()
    expect(bridge.planLine).toHaveBeenCalledWith(['LULU'], { existing: 'full' })
    await user.click(screen.getByRole('button', { name: 'Add to the line' }))
    expect(bridge.addToLine).toHaveBeenCalledWith(['LULU'], { existing: 'full' })
  })
})

// ---------- Write takes (Dig deeper's AI take on each company, one after another) ----------

const takeLine = (over: object = {}) => ({ waiting: [], writing: null, finished: [], paused: null, typical: null, ...over })
const item = (ticker: string, over: object = {}) => ({ ticker, name: `${ticker} Inc.`, official: false, run_id: null, outcome: null, report_id: null, code: null, message: null, resumable: null, ...over })

describe('Write takes', () => {
  test('counts the companies with a report and no recent take, asks first, then starts the line', async () => {
    bridge.startTakeLine.mockResolvedValue({ ok: true, result: { items: [item('AMD'), item('MU')], skipped: [], line: takeLine({ writing: item('AMD'), waiting: [item('MU')] }) } })
    const { user } = await openWatch_()
    // AMD and MU have reports; LULU has none.
    await user.click(screen.getByRole('button', { name: 'Write 2 takes' }))
    expect(await screen.findByText('Write AI takes on 2 companies, one after another? About a minute each, on your AI plan.')).toBeInTheDocument()
    expect(bridge.startTakeLine).not.toHaveBeenCalled()
    await user.click(screen.getByRole('button', { name: 'Write takes' }))
    expect(bridge.startTakeLine).toHaveBeenCalledWith([2488, 723125])
    // Where the takes end up; the finished strip has no Open link (Liam, 19 Nov).
    expect(await screen.findByText('Writing 2 takes')).toBeInTheDocument()
    expect(screen.getByText('One after another. Each take is saved on its company’s Dig deeper page, and its row shows the date.')).toBeInTheDocument()
  })

  test('is off when every company has a recent take or no report', async () => {
    const page = (await bridge.getWatchlist()).result!
    bridge.getWatchlist.mockResolvedValue({ ok: true, result: { ...page, rows: page.rows.map((r) => ({ ...r, take_at: new Date().toISOString() })) } })
    await openWatch_()
    expect(screen.getByRole('button', { name: /^Write( \d+)? takes?$/ })).toBeDisabled()
  })

  test('the strip shows the take under way and the ones waiting, which can be taken out or all cancelled', async () => {
    bridge.getTakeLine.mockResolvedValue({ ok: true, result: takeLine({ writing: item('AMD', { run_id: 'take-1' }), waiting: [item('MU')] }) })
    bridge.removeFromTakeLine.mockResolvedValue({ ok: true, result: takeLine({ writing: item('AMD', { run_id: 'take-1' }) }) })
    const { user } = await openWatch_()
    const strip = within(await screen.findByRole('region', { name: 'Takes' }))
    expect(strip.getByText('Writing takes')).toBeInTheDocument()
    expect(strip.getByText('1 of 2: AMD now')).toBeInTheDocument()
    await user.click(strip.getByRole('button', { name: 'Take MU out of the takes' }))
    expect(bridge.removeFromTakeLine).toHaveBeenCalledWith('MU')
    await user.click(strip.getByRole('button', { name: 'Cancel all' }))
    await user.click(await screen.findByRole('button', { name: 'Cancel all takes' }))
    expect(bridge.clearTakeLine).toHaveBeenCalled()
  })

  test('after an engine restart, the strip is read again once the engine is back', async () => {
    bridge.getTakeLine.mockResolvedValue({ ok: true, result: takeLine({ writing: item('AMD', { run_id: 'take-1' }), waiting: [item('MU')] }) })
    await openWatch_()
    const strip = within(await screen.findByRole('region', { name: 'Takes' }))
    expect(strip.getByText('1 of 2: AMD now')).toBeInTheDocument()
    emit('engine_restarted', { run_id: null })
    const back = { code: 'REOPENED', message: '2 takes were waiting when Tearsheet closed.', reset_at: null, fix_command: null, run_id: null, wait_until: null, used: null }
    bridge.getTakeLine.mockResolvedValue({ ok: true, result: takeLine({ waiting: [item('AMD'), item('MU')], paused: back }) })
    emit('hello', { engine_version: 'x', protocol_version: 12 })
    expect(await strip.findByText('Takes are paused')).toBeInTheDocument()
  })

  test('a paused take line says why and carries on', async () => {
    bridge.getTakeLine.mockResolvedValue({ ok: true, result: takeLine({ waiting: [item('MU')], paused: { code: 'NO_TOOL', message: 'Neither Claude Code nor Codex was found.', reset_at: null, fix_command: null, run_id: null, wait_until: null, used: null } }) })
    const { user } = await openWatch_()
    const strip = within(await screen.findByRole('region', { name: 'Takes' }))
    expect(strip.getByText('Takes are paused')).toBeInTheDocument()
    expect(strip.getByText('Neither Claude Code nor Codex was found. MU is waiting.')).toBeInTheDocument()
    await user.click(strip.getByRole('button', { name: 'Carry on' }))
    expect(bridge.carryOnTakeLine).toHaveBeenCalled()
  })

  test('a finished line says how it went, and Done puts it away', async () => {
    bridge.getTakeLine.mockResolvedValue({ ok: true, result: takeLine({ finished: [item('AMD', { outcome: 'ready' }), item('MU', { outcome: 'failed', message: 'No answer within 300 seconds.' })] }) })
    const { user } = await openWatch_()
    const strip = within(await screen.findByRole('region', { name: 'Takes' }))
    expect(strip.getByText('Takes written')).toBeInTheDocument()
    expect(strip.getByText('1 of 2 written. MU: No answer within 300 seconds.')).toBeInTheDocument()
    await user.click(strip.getByRole('button', { name: 'Done' }))
    expect(bridge.clearTakeLine).toHaveBeenCalled()
  })

  test('a take_line_changed note updates the strip', async () => {
    await openWatch_()
    expect(screen.queryByRole('region', { name: 'Takes' })).toBeNull()
    emit('take_line_changed', takeLine({ writing: item('AMD', { run_id: 'take-1' }) }))
    expect(await screen.findByRole('region', { name: 'Takes' })).toBeInTheDocument()
  })

  test('each row shows its take’s day, or its place in the take line', async () => {
    const page = (await bridge.getWatchlist()).result!
    const day = new Date(2026, 10, 17, 15, 0).toISOString()
    bridge.getWatchlist.mockResolvedValue({ ok: true, result: { ...page, rows: page.rows.map((r) => (r.ticker === 'AMD' ? { ...r, take_at: day } : r.ticker === 'MU' ? { ...r, take_queued: 'waiting' as const } : r)) } })
    await openWatch_()
    const rowOf = (t: string) => [...document.querySelectorAll('.watchv .wrow > button')].find((b) => b.querySelector('b')?.childNodes[0]?.textContent === t) as HTMLElement
    expect(within(rowOf('AMD')).getByText(/^Take Nov 17/)).toHaveClass('wtake')
    expect(within(rowOf('MU')).getByText('Take waiting')).toHaveClass('wtake')
  })
})
