// The prediction log as Liam uses it (docs/superpowers/specs/2026-11-08-prediction-log-page-design.md,
// in the Floating design): the moves since the reports by rating, whose rows filter the list; the
// list itself, newest first or by the biggest move; Ranked and On track beside it; the good-pick
// consensus, which picks the cards and opens the chart on them; the filters with their counts, and
// "see all" always one click away; a tick adds a line to the chart, and Since prediction says
// plainly when nothing has moved yet; the average move by sector and rating; Export saves the list
// as a CSV or all data as one Excel file; and a row opens its report.

import { screen, waitFor, within } from '@testing-library/react'
import { beforeEach, describe, expect, test } from 'vitest'

import type { LogBatch, LogTotals, Margin, PredictionSummary } from '../../shared/protocol'
import { renderApp } from '../test/app'
import { bridge, download, fail, logBatch, logSpan, logTotals, ok } from '../test/bridge'
import { dragAreas, describe as named } from '../test/dragMap'

const p = (ticker: string, cik: number, over: Partial<PredictionSummary> = {}): PredictionSummary => ({
  prediction_id: `p-${ticker}`,
  cik,
  ticker,
  run_at: '2026-11-08T03:00:00+00:00',
  rating: 'Hold',
  bear: 50,
  base: 110,
  bull: 200,
  grades: [],
  name: `${ticker} Co`,
  sector: 'Energy',
  share_class: '',
  score: 30,
  probability: 0.4,
  uncertainty: 'high',
  report_id: `rep-${ticker}`,
  price: 100,
  price_date: '2026-11-06',
  report_price: 100,
  report_price_date: '2026-11-06',
  ...over
})

// Two good picks (4 of 4 and 3 of 4) and two that aren't. Since their reports MU is up 25%, CMCSA
// up 4.2%, F has not moved, and BLK is down 16.7%.
const LOG = [
  p('MU', 1, { rating: 'Buy', base: 190, score: 96, probability: 0.75, sector: 'Information Technology', uncertainty: 'extreme', report_price: 80 }),
  p('CMCSA', 2, { base: 157, score: 45, probability: 0.75, sector: 'Communication Services', report_price: 96 }),
  p('F', 3, { base: 178, score: 18, probability: 0.75 }),
  p('BLK', 4, { rating: 'Sell', base: 92, score: 6, probability: 0.36, sector: 'Financials', uncertainty: 'medium', report_price: 120 })
]

beforeEach(() => {
  localStorage.clear()
  bridge.listPredictions.mockResolvedValue(ok(LOG))
})

async function openLog() {
  const app = await renderApp()
  await app.user.click(within(screen.getByRole('complementary', { name: 'Sidebar' })).getByRole('button', { name: /Prediction log/ }))
  await screen.findByRole('table', { name: 'Logged predictions' })
  return app
}

const list = () => within(screen.getByRole('region', { name: 'Predictions' }))
const rowOf = (ticker: string) => list().getAllByRole('row').find((r) => r.querySelector('.tk')?.textContent === ticker) as HTMLElement
const tickers = () => list().getAllByRole('row').slice(1).map((r) => r.querySelector('.tk')?.textContent)
const board = () => within(screen.getByRole('region', { name: 'Price moves since each report' }))
const side = () => within(screen.getByRole('complementary', { name: 'Filters' }))
// Today's columns (the checks, the bear-to-bull bar, the next grade) are the list's second face.
const checksFace = (user: Awaited<ReturnType<typeof renderApp>>['user']) => user.click(screen.getByRole('button', { name: 'Checks and grades' }))
const cards = () => within(screen.getByRole('region', { name: 'Good picks' })).queryAllByRole('button').map((b) => b.querySelector('.tk')?.textContent)
const legend = () => [...document.querySelectorAll('.legend li b')].map((b) => b.textContent)

describe('the page and the window', () => {
  // A card's parts once borrowed the toolbar's class name, .top, and with it the toolbar's height,
  // line and window dragging: a real click on a card's ticker moved the window.
  test('nothing on the page drags the window, cards included', async () => {
    await openLog()
    expect(cards().length).toBeGreaterThan(0)
    const page = document.querySelector('.pagebody') as Element
    expect(dragAreas(page).map(named)).toEqual([])
  })
})

describe('the moves since the reports', () => {
  test('each row has the day made, the move, and both prices; a move of nothing has no sign', async () => {
    await openLog()
    expect(rowOf('MU')).toHaveTextContent('+25.0%')
    expect(rowOf('MU')).toHaveTextContent('$80.00→$100.00')
    expect(rowOf('BLK')).toHaveTextContent('−16.7%')
    expect(rowOf('F')).toHaveTextContent('0.0%')
    expect(rowOf('F').textContent).not.toMatch(/[+−]0\.0%/)
    expect(rowOf('F').querySelector('.move')).toHaveClass('flat')
    expect(rowOf('MU')).toHaveTextContent('Nov 8')
  })

  test('a prediction whose report price isn’t known shows a dash, and stays out of the average', async () => {
    bridge.listPredictions.mockResolvedValue(ok([p('AAA', 1, { report_price: 80 }), p('BBB', 2, { report_price: null, report_price_date: null })]))
    await openLog()
    expect(rowOf('BBB').querySelector('.move')).toHaveTextContent('—')
    expect(rowOf('BBB')).toHaveTextContent('—→$100.00')
    expect(list().getByText(/average/)).toHaveTextContent('2 · average +25.0% since the report')
  })

  test('the scoreboard sums them up by rating', async () => {
    await openLog()
    const lines = board().getAllByRole('row').slice(1).map((r) => r.textContent)
    expect(lines).toEqual(['All4+3.1%2 · 1MU +25.0%BLK −16.7%', 'Buy1+25.0%1 · 0MU +25.0%MU +25.0%', 'Hold2+2.1%1 · 0CMCSA +4.2%F 0.0%', 'Sell1−16.7%0 · 1BLK −16.7%BLK −16.7%'])
    expect(board().getByText(/report day close to the Nov 6/)).toBeInTheDocument()
    expect(board().getByText('Nothing graded yet')).toBeInTheDocument()
  })

  test('picking a rating there filters the list, and the same one again lets it go', async () => {
    const { user } = await openLog()
    await user.click(board().getByRole('button', { name: 'Hold' }))
    expect(tickers()).toEqual(['CMCSA', 'F'])
    expect(list().getByRole('heading', { name: 'Hold predictions' })).toBeInTheDocument()
    expect(side().getByRole('checkbox', { name: /^Hold/ })).toBeChecked()
    // Every rating stays on the board, to pick another.
    expect(board().getAllByRole('row')).toHaveLength(5)
    await user.click(board().getByRole('button', { name: 'Sell' }))
    expect(tickers()).toEqual(['BLK'])
    await user.click(board().getByRole('button', { name: 'Sell' }))
    expect(tickers()).toHaveLength(4)
    await user.click(board().getByRole('button', { name: 'Buy' }))
    await user.click(board().getByRole('button', { name: 'All' }))
    expect(tickers()).toHaveLength(4)
    expect(list().getByRole('heading', { name: 'Every prediction' })).toBeInTheDocument()
  })

  test('a sector and rating at the foot picks both, and Show every sector lets them go', async () => {
    const { user } = await openLog()
    const foot = within(screen.getByRole('region', { name: 'Average move since the report' }))
    expect(foot.getAllByRole('row').slice(1).map((r) => r.textContent)).toEqual([
      'Communication Services—+4.2%1—+4.2%',
      'Energy—0.0%1—0.0%',
      'Financials——−16.7%1−16.7%',
      'Information Technology+25.0%1——+25.0%'
    ])
    await user.click(foot.getByRole('button', { name: 'Financials, Sell: 1 prediction' }))
    expect(tickers()).toEqual(['BLK'])
    expect(foot.getByRole('button', { name: 'Financials, Sell: 1 prediction' })).toHaveAttribute('aria-pressed', 'true')
    expect(side().getByRole('checkbox', { name: /Financials/ })).toBeChecked()
    await user.click(foot.getByRole('button', { name: 'Show every sector' }))
    expect(tickers()).toHaveLength(4)
  })

  test('Ranked has the best and the worst, and opens their reports', async () => {
    const { user } = await openLog()
    const ranked = within(side().getByRole('region', { name: 'Ranked' }))
    expect(ranked.getAllByRole('button').map((b) => b.textContent)).toEqual(['MUNov 8+25.0%', 'CMCSANov 8+4.2%', 'FNov 80.0%', 'BLKNov 8−16.7%'])
    await user.click(ranked.getByRole('button', { name: /^CMCSA/ }))
    await waitFor(() => expect(bridge.getReport).toHaveBeenCalledWith('rep-CMCSA', expect.anything()))
  })

  test('On track says when the first grade is due and who is furthest toward the base case', async () => {
    const { user } = await openLog()
    await user.click(side().getByRole('button', { name: 'On track' }))
    const track = within(side().getByRole('region', { name: 'On track' }))
    expect(track.getByText('First grade due')).toBeInTheDocument()
    expect(track.getByText(/^Feb 8/)).toBeInTheDocument()
    expect(track.getByText(/of 92 days · 4 due that day/)).toBeInTheDocument()
    // BLK's report called for no rise, so it has no way to go.
    expect(track.getAllByRole('button').map((b) => b.textContent)).toEqual(['MU Buy18%+25.0% of +138%', 'CMCSA Hold7%+4.2% of +64%', 'F Hold0%0.0% of +78%'])
    expect(side().queryByRole('region', { name: 'Ranked' })).not.toBeInTheDocument()
  })
})

describe('a long list', () => {
  const many = Array.from({ length: 60 }, (_, i) => p(`T${i}`, 100 + i, { report_price: 200 - i, run_at: `2026-11-${String(28 - Math.floor(i / 10)).padStart(2, '0')}T15:00:00+00:00` }))
  beforeEach(() => bridge.listPredictions.mockResolvedValue(ok(many)))

  test('shows 25, then 25 more a click, or all of it', async () => {
    const { user } = await openLog()
    expect(tickers()).toHaveLength(25)
    expect(list().getByText('25 of 60 shown')).toBeInTheDocument()
    await user.click(list().getByRole('button', { name: 'Show 25 more' }))
    expect(tickers()).toHaveLength(50)
    await user.click(list().getByRole('button', { name: 'Show 10 more' }))
    expect(tickers()).toHaveLength(60)
    expect(list().queryByText(/shown$/)).not.toBeInTheDocument()
    // Another filter or order starts at the top again.
    await user.click(side().getByRole('checkbox', { name: /^Hold/ }))
    expect(tickers()).toHaveLength(25)
    await user.click(list().getByRole('button', { name: 'Show all' }))
    expect(tickers()).toHaveLength(60)
  })

  test('newest first, a day written out once, its best move first', async () => {
    await openLog()
    expect(tickers().slice(0, 11)).toEqual(['T9', 'T8', 'T7', 'T6', 'T5', 'T4', 'T3', 'T2', 'T1', 'T0', 'T19'])
    const days = list().getAllByRole('row').slice(1, 12).map((r) => r.querySelector('.c-made') as Element)
    expect(days.map((d) => d.classList.contains('rep'))).toEqual([false, ...Array(9).fill(true), false])
    expect(days[10]).toHaveTextContent('Nov 27')
  })

  test('Biggest move shows both ends, and Rank all gets there from Ranked', async () => {
    const { user } = await openLog()
    await user.click(side().getByRole('button', { name: 'Rank all 60' }))
    expect(list().getByRole('button', { name: 'Biggest move' })).toHaveAttribute('aria-pressed', 'true')
    const ends = tickers()
    expect(ends[0]).toBe('T59')
    expect(ends[14]).toBe('T45')
    expect(ends[15]).toBeUndefined()
    expect(ends[16]).toBe('T14')
    expect(ends[30]).toBe('T0')
    await user.click(list().getByRole('button', { name: '30 more in the middle' }))
    expect(tickers()).toHaveLength(60)
  })
})

describe('the good-pick consensus', () => {
  test('shows every prediction, the good picks as cards, and charts them first', async () => {
    await openLog()
    expect(tickers()).toEqual(['MU', 'CMCSA', 'F', 'BLK'])
    expect(cards()).toEqual(['MU', 'CMCSA'])
    expect(rowOf('MU')).toHaveClass('on')
    expect(rowOf('F')).not.toHaveClass('on')
    await waitFor(() => expect(legend()).toEqual(['S&P 500', 'MU', 'CMCSA']))
    expect(bridge.predictionPrices).toHaveBeenCalledWith([1, 2], expect.stringMatching(/^\d{4}-\d{2}-\d{2}$/))
  })

  test('asking for fewer checks adds F, and the rule is remembered', async () => {
    const { user } = await openLog()
    await user.click(screen.getByRole('button', { name: '2 of 4' }))
    expect(cards()).toEqual(['MU', 'CMCSA', 'F'])
    expect(JSON.parse(localStorage.getItem('log.goodRule') as string).need).toBe(2)
  })

  test('“Show all as cards” lists every shown prediction as a card', async () => {
    const { user } = await openLog()
    await user.click(screen.getByRole('checkbox', { name: 'Show all as cards' }))
    expect(cards()).toEqual(['MU', 'CMCSA', 'F', 'BLK'])
  })
})

describe('filters', () => {
  test('narrow the table with counts, and see all is one click away', async () => {
    const { user } = await openLog()
    const filters = within(screen.getByRole('complementary', { name: 'Filters' }))
    expect(filters.getByRole('checkbox', { name: /Energy/ }).closest('label')).toHaveTextContent('Energy1')
    await user.click(filters.getByRole('checkbox', { name: /Energy/ }))
    expect(tickers()).toEqual(['F'])
    await user.click(filters.getByRole('radio', { name: /Good picks only/ }))
    expect(screen.getByText('No predictions match')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'see all 4' }))
    expect(tickers()).toEqual(['MU', 'CMCSA', 'F', 'BLK'])
    expect(filters.getByRole('radio', { name: /All predictions/ })).toBeChecked()
  })

  test('the more sorts order by the report’s own numbers', async () => {
    const { user } = await openLog()
    expect(list().getByRole('button', { name: 'Newest made' })).toHaveAttribute('aria-pressed', 'true')
    await user.click(list().getByRole('button', { name: 'More sorts' }))
    const menu = within(screen.getByRole('menu', { name: 'Sort by' }))
    expect(menu.getAllByRole('menuitemradio').map((i) => i.textContent?.replace('✓', ''))).toEqual(['Checks met, then upside', 'Upside to base case', 'Peer score', 'Chance of beating peers', 'Ticker, A to Z'])
    await user.click(menu.getByRole('menuitemradio', { name: /Upside to base case/ }))
    expect(tickers()).toEqual(['MU', 'F', 'CMCSA', 'BLK'])
    // With the numbers it orders by on show.
    expect(list().getByRole('columnheader', { name: 'Upside' })).toBeInTheDocument()
    await user.click(menu.getByRole('menuitemradio', { name: /Ticker, A to Z/ }))
    expect(tickers()).toEqual(['BLK', 'CMCSA', 'F', 'MU'])
    await user.keyboard('{Escape}')
    expect(list().getByRole('button', { name: 'Sorted by: Ticker, A to Z. More sorts' })).toBeInTheDocument()
    expect(list().getByRole('button', { name: 'Newest made' })).toHaveAttribute('aria-pressed', 'false')
  })
})

describe('the compare chart', () => {
  test('a tick adds a line and × takes it off', async () => {
    const { user } = await openLog()
    await waitFor(() => expect(legend()).toEqual(['S&P 500', 'MU', 'CMCSA']))
    await user.click(screen.getByRole('checkbox', { name: 'Compare BLK' }))
    await waitFor(() => expect(legend()).toEqual(['S&P 500', 'MU', 'CMCSA', 'BLK']))
    await user.click(screen.getByRole('button', { name: 'Remove MU from the chart' }))
    await waitFor(() => expect(legend()).toEqual(['S&P 500', 'CMCSA', 'BLK']))
    expect(screen.getByRole('checkbox', { name: 'Compare MU' })).not.toBeChecked()
  })

  test('since prediction says so when nothing has moved yet', async () => {
    const { user } = await openLog()
    await user.click(screen.getByRole('button', { name: 'Since prediction' }))
    expect(await screen.findByText(/No prices since the predictions yet/)).toBeInTheDocument()
  })
})

describe('export and reports', () => {
  test('Export saves the list to Downloads and offers Show in Finder', async () => {
    const { user } = await openLog()
    await user.click(within(screen.getByRole('complementary', { name: 'Filters' })).getByRole('checkbox', { name: /Financials/ }))
    await user.click(screen.getByRole('button', { name: 'Export…' }))
    await user.click(screen.getByRole('menuitem', { name: 'CSV, the 1 row in the list' }))
    const [name, text] = bridge.saveCsv.mock.calls[0]
    expect(name).toMatch(/^Tearsheet predictions \w{3} \d+ \d{4}\.csv$/)
    expect((text as string).trim().split('\n')).toHaveLength(2)
    expect(text).toContain('BLK')
    expect(await screen.findByText(`Saved ${name} to Downloads.`)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Show in Finder' }))
    expect(bridge.showDownload).toHaveBeenCalledWith(`/Users/liam/Downloads/${name}`)
  })

  test('Export offers the CSV or one Excel file of all data', async () => {
    const { user } = await openLog()
    await user.click(screen.getByRole('button', { name: 'Export…' }))
    const menu = screen.getByRole('menu', { name: 'Export' })
    expect(within(menu).getAllByRole('menuitem').map((i) => i.textContent)).toEqual(['CSV, the 4 rows in the list', 'Excel, all dataEvery company and price'])
    await user.click(within(menu).getByRole('menuitem', { name: /Excel, all data/ }))
    expect(bridge.exportAll).toHaveBeenCalledTimes(1)
    expect(bridge.saveCsv).not.toHaveBeenCalled()
    expect(screen.queryByRole('menu', { name: 'Export' })).not.toBeInTheDocument()
    await waitFor(() => expect(screen.getByRole('button', { name: 'Export…' })).toBeEnabled())
  })

  test('the CSV can’t be picked when no rows are shown, but all data still can', async () => {
    const { user } = await openLog()
    const filters = within(screen.getByRole('complementary', { name: 'Filters' }))
    await user.click(filters.getByRole('checkbox', { name: /Financials/ }))
    await user.click(filters.getByRole('checkbox', { name: /^Buy/ }))
    expect(await screen.findByText('No predictions match')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Export…' }))
    const csv = screen.getByRole('menuitem', { name: /^CSV, the 0 rows in the list/ })
    expect(csv).toHaveAttribute('aria-disabled', 'true')
    expect(csv).toHaveTextContent('No rows')
    await user.click(csv)
    expect(bridge.saveCsv).not.toHaveBeenCalled()
    expect(screen.getByRole('menuitem', { name: /Excel, all data/ })).not.toHaveAttribute('aria-disabled')
  })

  test('Export shows it is busy while the Excel file is made, from here or the File menu', async () => {
    let finish: (v: null) => void = () => undefined
    bridge.exportAll.mockImplementationOnce(() => new Promise((done) => (finish = done)))
    const { user } = await openLog()
    await user.click(screen.getByRole('button', { name: 'Export…' }))
    await user.click(screen.getByRole('menuitem', { name: /Excel, all data/ }))
    const busy = screen.getByRole('button', { name: 'Making the Excel file…' })
    expect(busy).toBeDisabled()
    // The engine was already making one (from the File menu): its notes end the busy state.
    finish(null)
    await waitFor(() => expect(screen.getByRole('button', { name: 'Making the Excel file…' })).toBeDisabled())
    download({ state: 'saved', kind: 'xlsx', reportId: '', all: true, name: 'a.xlsx', path: '/d/a.xlsx' })
    expect(screen.getByRole('button', { name: 'Export…' })).toBeEnabled()
    download({ state: 'saving', kind: 'xlsx', reportId: '', all: true })
    expect(screen.getByRole('button', { name: 'Making the Excel file…' })).toBeDisabled()
    download({ state: 'saving', kind: 'pdf', reportId: 'rep-1' })
    download({ state: 'failed', kind: 'xlsx', reportId: '', all: true, message: 'No room.' })
    expect(screen.getByRole('button', { name: 'Export…' })).toBeEnabled()
  })

  test('the CSV has every row of the list, past the 25 on show', async () => {
    bridge.listPredictions.mockResolvedValue(ok(Array.from({ length: 40 }, (_, i) => p(`T${i}`, 100 + i))))
    const { user } = await openLog()
    await user.click(screen.getByRole('button', { name: 'Export…' }))
    await user.click(screen.getByRole('menuitem', { name: 'CSV, the 40 rows in the list' }))
    expect((bridge.saveCsv.mock.calls[0][1] as string).trim().split('\n')).toHaveLength(41)
  })

  test('a ticker opens its report, from the keyboard too', async () => {
    const { user } = await openLog()
    list().getByRole('button', { name: 'Open the CMCSA report' }).focus()
    await user.keyboard('{Enter}')
    await waitFor(() => expect(bridge.getReport).toHaveBeenCalledWith('rep-CMCSA', expect.anything()))
  })

  test('so does anywhere else on its row, but not its tick', async () => {
    const { user } = await openLog()
    await checksFace(user)
    await user.click(screen.getByRole('checkbox', { name: 'Compare F' }))
    expect(bridge.getReport).not.toHaveBeenCalled()
    await user.click(within(rowOf('F')).getByText('F Co'))
    await waitFor(() => expect(bridge.getReport).toHaveBeenCalledWith('rep-F', expect.anything()))
  })

  test('a prediction with no report stored can’t be opened', async () => {
    bridge.listPredictions.mockResolvedValue(ok([p('AAA', 1, { report_id: null })]))
    const { user } = await openLog()
    expect(list().queryByRole('button', { name: 'Open the AAA report' })).not.toBeInTheDocument()
    await user.click(rowOf('AAA'))
    expect(bridge.getReport).not.toHaveBeenCalled()
  })
})

describe('the 10 Nov polish', () => {
  test('the table says when each next grade is due, on one short row', async () => {
    const { user } = await openLog()
    await checksFace(user)
    const table = screen.getByRole('table', { name: 'Logged predictions' })
    expect(within(table).getByRole('columnheader', { name: 'Next grade' })).toBeInTheDocument()
    const mu = within(table).getAllByRole('row').find((r) => r.querySelector('.tk')?.textContent === 'MU')!
    expect(mu).toHaveTextContent(/Feb 8/)
    expect(mu).toHaveTextContent(/Made Nov 8/)
    expect(within(mu).getByTitle('The 3-month grade')).toHaveTextContent('Feb 8')
  })

  test('the first 8 good picks show, and Show all brings the rest', async () => {
    const many = Array.from({ length: 11 }, (_, i) => p(`T${i}`, 100 + i, { rating: 'Buy', base: 190, score: 90, probability: 0.8 }))
    bridge.listPredictions.mockResolvedValue(ok(many))
    const app = await renderApp()
    await app.user.click(within(screen.getByRole('complementary', { name: 'Sidebar' })).getByRole('button', { name: /Prediction log/ }))
    await screen.findByRole('table', { name: 'Logged predictions' })
    const region = within(screen.getByRole('region', { name: 'Good picks' }))
    expect(region.getAllByRole('button').filter((b) => b.classList.contains('pcard'))).toHaveLength(8)
    await app.user.click(region.getByRole('button', { name: 'Show all 11' }))
    expect(region.getAllByRole('button').filter((b) => b.classList.contains('pcard'))).toHaveLength(11)
  })

  test('a log that didn’t load can be tried again', async () => {
    bridge.listPredictions.mockResolvedValue({ ok: false, error: { code: 'ENGINE', message: 'No answer.' } } as never)
    const app = await renderApp()
    await app.user.click(within(screen.getByRole('complementary', { name: 'Sidebar' })).getByRole('button', { name: /Prediction log/ }))
    const again = await screen.findByRole('button', { name: 'Try again' })
    bridge.listPredictions.mockResolvedValue(ok(LOG))
    await app.user.click(again)
    await screen.findByRole('table', { name: 'Logged predictions' })
    expect(tickers()).toContain('MU')
  })
})

describe('once a prediction is graded', () => {
  const graded = (months: number, hit: boolean) => ({ horizon_months: months, graded_at: '2026-11-08T12:00:00+00:00', grading_version: 1, start_price: 100, hit, excess: hit ? 0.041 : -0.0003, company_return: 0.1, end_date: '2026-11-07', inside_range: true })

  test('its grades show in both faces, with the detail on them, and the count in words', async () => {
    bridge.listPredictions.mockResolvedValue(ok([{ ...LOG[0], run_at: '2026-02-08T03:00:00+00:00', grades: [graded(3, true), graded(6, false)] }, LOG[2]]))
    const { user } = await openLog()
    expect(board().getByText('2 grades so far')).toBeInTheDocument()
    expect(list().getByRole('columnheader', { name: 'Grades' })).toBeInTheDocument()
    expect(within(rowOf('MU')).getByText('3 mo hit')).toHaveAttribute('title', '3 months: +4.1% vs peers, inside the range')
    expect(within(rowOf('MU')).getByText('6 mo miss')).toHaveAttribute('title', '6 months: 0.0% vs peers, inside the range')
    await checksFace(user)
    expect(within(rowOf('MU')).getByText('3 mo hit')).toBeInTheDocument()
  })

  test('nothing graded: no empty Grades column', async () => {
    await openLog()
    expect(list().queryByRole('columnheader', { name: 'Grades' })).not.toBeInTheDocument()
  })
})

// The label and the totals (get_log_totals), case by case.
describe('the label and the totals', () => {
  const OPENING = 'Only a batch’s 12-month result is judged. The 3- and 6-month figures are shown early and are not a verdict.'
  const FOOT = 'Gaps are in percentage points. A gap to peers is the company’s return minus its peers’ average return. The two tests are Buys minus Sells on the gap to peers, and the hit rate.'
  const m = (value: number, low: number, high: number): Margin => ({ value, low, high })
  const figures = { graded: 119, hit_rate: m(0.47, 0.38, 0.56), random_ratings: 0.41, always_hold: 0.49, buys_vs_peers: m(0.024, -0.019, 0.067), sells_vs_peers: m(-0.011, -0.056, 0.034), buys_minus_sells: m(0.035, -0.027, 0.097), buys_vs_fund: m(0.016, -0.03, 0.062), sells_vs_fund: m(-0.007, -0.054, 0.04), range_coverage: m(0.66, 0.57, 0.74) }
  const judged = (over: Partial<LogBatch> = {}) =>
    logBatch({
      method_code_version: 4,
      start_date: '2025-12-08',
      half_year: 'July to December 2025',
      predictions: 120,
      result: 'Unclear',
      line: 'Judged. It passed one test or neither, and Sells did not beat Buys beyond the margin of error. 1 could not be graded and was left out.',
      note: 'Made before two split bugs were fixed in method version 5.',
      spans: [logSpan(3, figures), logSpan(6, figures), logSpan(12, { ...figures, range_in_band: false })],
      ...over
    })
  const show = async (totals: Partial<LogTotals>) => {
    bridge.getLogTotals.mockResolvedValue(ok(logTotals(totals)))
    const app = await openLog()
    await screen.findByText(OPENING)
    return app
  }
  const block = () => screen.getByRole('region', { name: OPENING })
  const notice = () => document.querySelector('.lbanner') as HTMLElement
  const others = 'This log grades the companies you chose to look up, not the method as a whole. Good picks are a filter on the method’s own numbers.'
  const cells = (table: HTMLElement, row: string, nth = 0) =>
    within(within(table).getAllByRole('rowheader', { name: row })[nth].closest('tr') as HTMLElement)
      .getAllByRole('cell')
      .map((c) => c.textContent)

  test('while the answer is worked out: no label yet, one line with the spinner, and the list is up', async () => {
    bridge.getLogTotals.mockReturnValue(new Promise(() => undefined))
    await openLog()
    expect(screen.getByText('Working out the totals…')).toBeInTheDocument()
    expect(notice().querySelector('b')).toBeNull()
    expect(notice()).toHaveTextContent(others)
    expect(screen.queryByText(OPENING)).not.toBeInTheDocument()
    expect(tickers()).toHaveLength(4)
  })

  test('when the answer fails: the engine’s words, no label, the list stays, and Try again asks once more', async () => {
    bridge.getLogTotals.mockResolvedValue(fail('The database is locked.'))
    const { user } = await openLog()
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('The totals didn’t load. The database is locked.')
    expect(notice().querySelector('b')).toBeNull()
    expect(tickers()).toHaveLength(4)
    bridge.getLogTotals.mockResolvedValue(ok(logTotals()))
    await user.click(within(alert).getByRole('button', { name: 'Try again' }))
    expect(await screen.findByText(OPENING)).toBeInTheDocument()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    expect(notice().querySelector('b')).toHaveTextContent('Too early to tell.')
  })

  test('an empty log: the label with its sentence, and no totals block', async () => {
    bridge.listPredictions.mockResolvedValue(ok([]))
    bridge.getLogTotals.mockResolvedValue(ok(logTotals({ why: 'No prediction has been logged yet.', batches: [] })))
    const app = await renderApp()
    await app.user.click(within(screen.getByRole('complementary', { name: 'Sidebar' })).getByRole('button', { name: /Prediction log/ }))
    expect(await screen.findByText('No official predictions yet')).toBeInTheDocument()
    await waitFor(() => expect(notice()).toHaveTextContent(`Too early to tell. No prediction has been logged yet. ${others}`))
    expect(screen.queryByText(OPENING)).not.toBeInTheDocument()
    expect(screen.queryByText('Working out the totals…')).not.toBeInTheDocument()
  })

  test('no grade yet: the label, the batch with its result and line, and none graded in each time span', async () => {
    await show({})
    expect(notice()).toHaveTextContent(`Too early to tell. No batch has finished its 12 months yet. ${others}`)
    expect(notice().querySelector('b')).toHaveTextContent(/^Too early to tell\.$/)
    expect(within(block()).getByRole('heading', { name: /^Method version 5 · July to December 2026 · started Nov 8/ })).toBeInTheDocument()
    expect(block()).toHaveTextContent('4 predictions (each company’s first prediction)')
    expect(block()).toHaveTextContent('Pending. Waiting for 4 of 4 12-month grades.')
    expect(within(block()).getAllByText('None graded yet.')).toHaveLength(3)
    expect(within(block()).queryByRole('rowheader', { name: 'Hit rate' })).not.toBeInTheDocument()
  })

  test('grades: every figure of a batch, with its margin when it has one', async () => {
    await show({ label: 'Cannot tell yet', why: 'No failure so far.', batches: [judged()] })
    const table = within(block()).getByRole('table')
    expect(within(table).getAllByRole('columnheader').map((h) => h.textContent)).toEqual(['', '3 monthsnot judged', '6 monthsnot judged', '12 months'])
    expect(cells(table, 'Graded')).toEqual(['119', '119', '119'])
    expect(cells(table, 'Hit rate')[2]).toBe('47% (38% to 56%)')
    expect(cells(table, 'Random ratings')[2]).toBe('41%')
    expect(cells(table, '“Always Hold”')[2]).toBe('49%')
    expect(cells(table, 'Buys')[2]).toBe('+2.4 (−1.9 to +6.7)')
    expect(cells(table, 'Sells')[2]).toBe('−1.1 (−5.6 to +3.4)')
    expect(cells(table, 'Buys minus Sells')[2]).toBe('+3.5 (−2.7 to +9.7)')
    expect(cells(table, 'Buys', 1)[2]).toBe('+1.6 (−3.0 to +6.2)')
    expect(cells(table, 'Sells', 1)[2]).toBe('−0.7 (−5.4 to +4.0)')
    expect(block()).toHaveTextContent('Unclear. Judged. It passed one test or neither, and Sells did not beat Buys beyond the margin of error. 1 could not be graded and was left out.')
  })

  test('a time span with no grades says so beside those that have them', async () => {
    await show({ batches: [judged({ result: 'Pending', line: 'Waiting for 120 of 120 12-month grades.', spans: [logSpan(3, figures), logSpan(6, figures), logSpan(12)] })] })
    const table = within(block()).getByRole('table')
    expect(cells(table, 'Graded')).toEqual(['119', '119', 'None graded yet.'])
    expect(cells(table, 'Hit rate')[2]).toBe('')
  })

  test('a figure with nothing behind it is a dash', async () => {
    await show({ batches: [judged({ spans: [logSpan(3, { graded: 2 }), logSpan(6), logSpan(12)] })] })
    const table = within(block()).getByRole('table')
    expect(cells(table, 'Hit rate')).toEqual(['—', '', ''])
    expect(cells(table, 'Price in the range')).toEqual(['—', '', ''])
  })

  test('the 12-month range figure says when it is out of the band, and not when it is in it', async () => {
    await show({ batches: [judged(), judged({ method_code_version: 5, spans: [logSpan(3, figures), logSpan(6, figures), logSpan(12, { ...figures, range_in_band: true })] })] })
    const [out, fine] = within(block()).getAllByRole('table')
    expect(cells(out, 'Price in the range')).toEqual(['66% (57% to 74%)Aim: 80%', '66% (57% to 74%)Aim: 80%', '66% (57% to 74%)Aim: 80%Outside the 70% to 90% band.'])
    expect(cells(fine, 'Price in the range')[2]).toBe('66% (57% to 74%)Aim: 80%')
  })

  test('a batch’s note shows under its line, and a batch without one shows none', async () => {
    await show({ batches: [logBatch(), judged()] })
    const notes = within(block()).getAllByText('Made before two split bugs were fixed in method version 5.')
    expect(notes).toHaveLength(1)
    expect(notes[0].previousElementSibling).toHaveTextContent(/^Unclear\. Judged\./)
    // The foot line is there once, under the last batch.
    expect(within(block()).getAllByText(FOOT)).toHaveLength(1)
    expect(block().lastElementChild).toHaveTextContent(FOOT)
  })

  test('the block sits under the notice and above the table of price moves', async () => {
    await show({})
    expect(notice().nextElementSibling).toBe(block())
    expect(block().compareDocumentPosition(screen.getByRole('region', { name: 'Price moves since each report' })) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  test('grading finished: the totals are asked for again, and the last ones stay up meanwhile', async () => {
    const { user } = await show({})
    expect(bridge.getLogTotals).toHaveBeenCalledTimes(1)
    let answer: (v: ReturnType<typeof ok<LogTotals>>) => void = () => undefined
    bridge.getLogTotals.mockReturnValue(new Promise((done) => (answer = done)))
    await user.click(screen.getByRole('button', { name: 'Grade what is due' }))
    await waitFor(() => expect(bridge.getLogTotals).toHaveBeenCalledTimes(2))
    expect(screen.getByText(OPENING)).toBeInTheDocument()
    expect(screen.queryByText('Working out the totals…')).not.toBeInTheDocument()
    answer(ok(logTotals({ label: 'Does not work', why: 'Sells did better.' })))
    await waitFor(() => expect(notice()).toHaveTextContent('Does not work. Sells did better.'))
  })

  test('the table of price moves says it is not judged, and picking a row still filters the list', async () => {
    const { user } = await openLog()
    expect(board().getByRole('heading', { name: 'Price moves since each report' })).toBeInTheDocument()
    expect(board().getByText('Every prediction together, not compared with peers. This table is not judged. The pass marks apply to the batches above.')).toBeInTheDocument()
    await user.click(board().getByRole('button', { name: 'Sell' }))
    expect(tickers()).toEqual(['BLK'])
  })

  test('a prediction that could not be graded says so where its next grade would be', async () => {
    bridge.listPredictions.mockResolvedValue(ok([{ ...LOG[0], left_out: true }, LOG[2]]))
    const { user } = await openLog()
    await checksFace(user)
    expect(within(rowOf('MU')).getByText('Could not be graded')).toBeInTheDocument()
    expect(within(rowOf('MU')).queryByTitle('The 3-month grade')).not.toBeInTheDocument()
    expect(within(rowOf('F')).queryByText('Could not be graded')).not.toBeInTheDocument()
  })
})
