// The prediction log as Liam uses it (docs/superpowers/specs/2026-11-08-prediction-log-page-design.md,
// in the Floating design): the moves since the reports by rating, whose rows filter the list; the
// list itself, newest first or by the biggest move; Ranked and On track beside it; the good-pick
// consensus, which picks the cards and opens the chart on them; the filters with their counts, and
// "see all" always one click away; a tick adds a line to the chart, and Since prediction says
// plainly when nothing has moved yet; the average move by sector and rating; Export saves the list
// as a CSV or all data as one Excel file; and a row opens its report.

import { screen, waitFor, within } from '@testing-library/react'
import { beforeEach, describe, expect, test } from 'vitest'

import type { PredictionSummary } from '../../shared/protocol'
import { renderApp } from '../test/app'
import { bridge, download, ok } from '../test/bridge'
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
const board = () => within(screen.getByRole('region', { name: 'Since the report, by rating' }))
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
