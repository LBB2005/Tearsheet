// Dig deeper (pages/Dig.tsx): the research step for one stock. It opens from the stock menu, a
// Watchlist company's panel and the report's toolbar, and shows the engine's newest snapshot.

import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { describe, expect, test } from 'vitest'

import { ADVICE_SHORT, TAKE_LINE } from '../../shared/wording'
import { openReport, renderApp } from '../test/app'
import { bridge, emit, fail, ok } from '../test/bridge'
import { digPage, digSnapshot, digTake, takeList } from '../test/dig'
import { clickReaches } from '../test/dragMap'

const sidebar = () => within(screen.getByRole('complementary', { name: 'Sidebar' }))
const digRegion = () => screen.findByRole('region', { name: /^Dig deeper/ })

describe('opening it', () => {
  test('from a stock’s right-click menu', async () => {
    const { user } = await renderApp()
    const row = (await sidebar().findAllByRole('button', { name: /^MSFT/ }))[0]
    fireEvent.contextMenu(row, { clientX: 100, clientY: 100 })
    await user.click(within(screen.getByRole('menu', { name: 'MSFT options' })).getByRole('menuitem', { name: 'Dig deeper' }))
    expect(await digRegion()).toHaveAccessibleName('Dig deeper: MSFT')
    expect(bridge.getDigDeeper).toHaveBeenCalledWith(789019)
  })

  test('from a Watchlist company’s panel', async () => {
    const { user } = await renderApp()
    await user.click(sidebar().getByRole('button', { name: /Watchlist/ }))
    await screen.findByRole('navigation', { name: 'Watchlists' })
    await user.click(screen.getAllByRole('button', { name: /^AMD/ })[0])
    const panel = document.querySelector('.watchv .wdet') as HTMLElement
    await user.click(within(panel).getByRole('button', { name: 'Dig deeper' }))
    await digRegion()
    expect(bridge.getDigDeeper).toHaveBeenCalledWith(2488)
  })

  test('from the report’s toolbar', async () => {
    const { user } = await renderApp()
    await openReport(user, 'AAPL')
    await user.click(await screen.findByRole('button', { name: 'Dig deeper' }))
    await digRegion()
    expect(bridge.getDigDeeper).toHaveBeenCalledWith(320193)
  })

  test('on the page, its own menu greys Dig deeper', async () => {
    const { user } = await renderApp()
    await openReport(user, 'AAPL')
    await user.click(await screen.findByRole('button', { name: 'Dig deeper' }))
    const page = await digRegion()
    fireEvent.contextMenu(await within(page).findByRole('region', { name: 'Today’s numbers' }))
    const item = within(screen.getByRole('menu', { name: 'AAPL options' })).getByRole('menuitem', { name: /Dig deeper/ })
    expect(item).toHaveAttribute('aria-disabled', 'true')
    expect(item).toHaveTextContent('Open now')
    await waitFor(() => expect(bridge.getDigDeeper).toHaveBeenCalledTimes(1))
  })
})

// ---------- the page ----------

const now = () => new Date().toISOString()
const fresh = (changes: Parameters<typeof digSnapshot>[1] = {}) => digPage(320193, { snapshot: digSnapshot(320193, { created_at: now(), ...changes }) })

async function openDig(page = fresh()) {
  bridge.getDigDeeper.mockResolvedValueOnce(ok(page))
  const app = await renderApp()
  await openReport(app.user, 'AAPL')
  await app.user.click(await screen.findByRole('button', { name: 'Dig deeper' }))
  const region = await digRegion()
  return { ...app, region }
}
const headings = (region: HTMLElement) => within(region).getAllByRole('heading', { level: 3 }).map((h) => h.firstChild?.textContent)

describe('the page', () => {
  test('shows its parts in order, with the advice line', async () => {
    const { region } = await openDig()
    expect(await within(region).findByRole('heading', { level: 3, name: /^Today/ })).toBeInTheDocument()
    expect(headings(region)).toEqual([
      'Today’s numbers',
      'Where the price sits in the range',
      'Information Technology, past year',
      'Peers',
      'News',
      'AI take',
      'AAPL, its sector and SPY',
      'Analysts',
      'Insiders',
      'Market',
      'Sources'
    ])
    expect(within(region).getByText(ADVICE_SHORT)).toBeInTheDocument()
    const today = new Date().toLocaleDateString('en-US', { month: 'short', day: 'numeric' })
    expect(within(region).getByText('Nov 16 close')).toBeInTheDocument()
    expect(within(region).getByText(`Gathered ${today}.`)).toBeInTheDocument()
    expect(bridge.refreshDigDeeper).not.toHaveBeenCalled()
  })

  test('the top shows today’s close against the report, with the Watchlist’s rating-change wording', async () => {
    const { region } = await openDig()
    const today = within(region).getByRole('region', { name: 'Today’s numbers' })
    expect(within(today).getByText('$236.50')).toBeInTheDocument()
    expect(within(today).getByText('+2.8%')).toBeInTheDocument()
    expect(within(today).getByText('Buy')).toBeInTheDocument()
    const fact = (label: string) => within(today).getByText(label).nextElementSibling?.textContent
    expect(fact('Past month')).toBe('+2.1%')
    expect(fact('Past year')).toBe('+12.3%')
    expect(fact('Score against peers')).toBe('72nd')
    expect(fact('Low – base – high')).toBe('$190 – $250 – $290')
    expect(fact('Uncertainty')).toBe('Medium')
    const range = within(region).getByRole('region', { name: 'Where the price sits in the range' })
    expect(within(range).getByRole('img', { name: /Close \$236\.50 against the report’s low \$190\.00, base \$250\.00 and high \$290\.00/ })).toBeInTheDocument()
    expect(within(range).getByText('Rating changes at')).toBeInTheDocument()
    expect(within(range).getByText('above $238.00 → Hold')).toBeInTheDocument()
  })

  test('the past year is drawn beside its peers’, best first', async () => {
    const { region } = await openDig()
    const year = within(region).getByRole('region', { name: 'Information Technology, past year' })
    expect(within(year).getByText('total return, AAPL and its peers')).toBeInTheDocument()
    expect(within(year).getAllByRole('listitem').map((li) => li.textContent)).toEqual(['NVDA+41.0%', 'AAPL+12.3%', 'MSFT+8.0%'])
  })

  test('a part carried from an earlier look says so, and one that’s off gives the reason', async () => {
    const snap = digSnapshot()
    const { region } = await openDig(
      fresh({
        rates: { ...snap.rates, state: 'stale', as_of: '2026-11-15T21:00:00+00:00', note: 'FRED didn’t answer.' },
        news: { ...snap.news, state: 'off', note: 'Massive’s plan doesn’t include news. Tearsheet checks again on 24 Nov.', items: [] }
      })
    )
    expect(within(region).getByText('From Nov 15: FRED didn’t answer this time.')).toBeInTheDocument()
    expect(within(region).getByText('Massive’s plan doesn’t include news. Tearsheet checks again on 24 Nov.')).toBeInTheDocument()
  })

  test('Refresh fetches today’s numbers and shows them', async () => {
    const { user, region } = await openDig()
    const later = digPage(320193, { snapshot: digSnapshot(320193, { created_at: now(), header: { ...digSnapshot().header, close: 240.25 } }), older: 1 })
    bridge.refreshDigDeeper.mockResolvedValueOnce(ok(later))
    await user.click(within(region).getByRole('button', { name: 'Refresh' }))
    expect(bridge.refreshDigDeeper).toHaveBeenCalledWith(320193)
    const today = within(region).getByRole('region', { name: 'Today’s numbers' })
    expect(await within(today).findByText('$240.25')).toBeInTheDocument()
  })

  test('a refresh that fails says why and keeps what was there', async () => {
    const { user, region } = await openDig()
    bridge.refreshDigDeeper.mockResolvedValueOnce(fail('The engine is busy.'))
    await user.click(within(region).getByRole('button', { name: 'Refresh' }))
    expect(await within(region).findByText('Couldn’t get today’s numbers: The engine is busy.')).toBeInTheDocument()
    expect(within(within(region).getByRole('region', { name: 'Today’s numbers' })).getByText('$236.50')).toBeInTheDocument()
  })

  test('with no snapshot yet, or an old one, it fetches today’s numbers at once', async () => {
    const { region } = await openDig(digPage(320193, { snapshot: null }))
    await waitFor(() => expect(bridge.refreshDigDeeper).toHaveBeenCalledWith(320193))
    expect(await within(region).findByRole('heading', { level: 3, name: /^Today/ })).toBeInTheDocument()
  })

  test('news titles open in the browser only for allowlisted sites', async () => {
    const { user, region } = await openDig()
    const news = within(region).getByRole('region', { name: 'News' })
    await user.click(within(news).getByRole('link', { name: 'Apple’s new chip gets an early look' }))
    expect(bridge.openExternal).toHaveBeenCalledWith('https://www.reuters.com/technology/apple-chip-example')
    expect(within(news).queryByRole('link', { name: 'A supplier warns on orders' })).toBeNull()
    expect(within(news).getByText('A supplier warns on orders')).toBeInTheDocument()
    expect(within(news).getByText('Since Nov 5: 1 positive, 1 negative, 1 with no tone')).toBeInTheDocument()
  })

  test('the peers table marks the company and ends with the peers’ median', async () => {
    const { region } = await openDig()
    const peers = within(region).getByRole('region', { name: 'Peers' })
    const rows = within(peers).getAllByRole('row').map((r) => r.querySelector('th, td')?.textContent)
    expect(rows).toEqual(['Company', 'AAPLApple Inc.', 'NVDANVIDIA Corp', 'MSFTMicrosoft Corp', 'Peers’ median'])
    expect(within(peers).getByText(/Scores recomputed from the report’s stored numbers\./)).toBeInTheDocument()
  })

  test('a peer’s ticker opens its menu, and the company’s own greys Dig deeper', async () => {
    const { user, region } = await openDig()
    const peers = within(region).getByRole('region', { name: 'Peers' })
    await user.click(within(peers).getByRole('button', { name: 'MSFT options' }))
    expect(within(screen.getByRole('menu', { name: 'MSFT options' })).getByRole('menuitem', { name: 'Dig deeper' })).toBeInTheDocument()
    await user.keyboard('{Escape}')
    await user.click(within(peers).getByRole('button', { name: 'AAPL options' }))
    expect(within(screen.getByRole('menu', { name: 'AAPL options' })).getByRole('menuitem', { name: /Dig deeper/ })).toHaveAttribute('aria-disabled', 'true')
  })

  test('the toolbar names the page and company, and goes back to the report it was dug from', async () => {
    const { user } = await openDig()
    const bar = within(document.querySelector('.top') as HTMLElement)
    expect(bar.getByRole('heading', { level: 1 })).toHaveTextContent('Dig deeperApple Inc.')
    await user.click(bar.getByRole('button', { name: 'AAPL report' }))
    await waitFor(() => expect(screen.queryByRole('region', { name: /^Dig deeper/ })).toBeNull())
    expect(await screen.findByRole('button', { name: 'Dig deeper' })).toBeInTheDocument()
  })

  test('a real click reaches the toolbar’s way back and Write a take', async () => {
    await openDig()
    // The toolbar drags the window, and its buttons must not (shell/clicks.test.tsx).
    for (const name of ['AAPL report', 'Write a take']) {
      const button = within(document.querySelector('.top') as HTMLElement).getByRole('button', { name })
      expect(clickReaches(button).reaches).toBe(true)
    }
  })

  test('a load that fails says why and tries again', async () => {
    bridge.getDigDeeper.mockResolvedValueOnce(fail('The engine stopped.'))
    const app = await renderApp()
    await openReport(app.user, 'AAPL')
    await app.user.click(await screen.findByRole('button', { name: 'Dig deeper' }))
    const region = await digRegion()
    expect(await within(region).findByText('Dig deeper didn’t load: The engine stopped.')).toBeInTheDocument()
    await app.user.click(within(region).getByRole('button', { name: 'Try again' }))
    expect(await within(region).findByRole('heading', { level: 3, name: /^Today/ })).toBeInTheDocument()
  })

  test('a company with nothing to dig from says what to do', async () => {
    const { region } = await openDig(digPage(320193, { snapshot: null, has_report: false }))
    expect(await within(region).findByText('No report on AAPL yet. Write one first, then dig deeper beside it.')).toBeInTheDocument()
    expect(bridge.refreshDigDeeper).not.toHaveBeenCalled()
  })
})

describe('a thin snapshot', () => {
  test('parts that are off or down give their reasons, and the top makes do without a range', async () => {
    const s = digSnapshot()
    const down = { state: 'down' as const, as_of: s.created_at }
    const { region } = await openDig(
      digPage(320193, {
        older: 2,
        snapshot: digSnapshot(320193, {
          created_at: now(),
          report_id: null,
          header: { ...s.header, close: null, close_date: null, since_report: null, levels: null },
          sector: { ...s.sector, ...down, note: 'No stored prices for this company yet.' },
          market: { ...s.market, ...down, note: 'No stored SPY prices yet.', spy_12m: null, volatility_percentile: null, scaling_note: null },
          rates: { ...s.rates, state: 'off', note: 'Add a FRED key in Settings to see rates.', rates: [] },
          peers: { ...s.peers, state: 'off', note: 'No report run to compare peers from.', rows: [] },
          analysts: { ...s.analysts, ...down, note: 'analystdb didn’t answer.', view: null, ours: null },
          insiders: { ...s.insiders, ...down, note: 'SEC didn’t answer.', rows: [], buys: null, sells: null, routine_free_buyers: [] },
          news: { ...s.news, ...down, note: 'Massive didn’t answer.', items: [] },
          sources: s.sources.map((x) => ({ ...x, state: x.part === 'rates' || x.part === 'peers' ? ('off' as const) : ('down' as const) }))
        })
      })
    )
    for (const reason of ['No stored prices for this company yet.', 'Add a FRED key in Settings to see rates.', 'No report run to compare peers from.', 'analystdb didn’t answer.', 'SEC didn’t answer.', 'Massive didn’t answer.'])
      expect(within(region).getByText(reason)).toBeInTheDocument()
    expect(within(region).getByText('The report has no range to place today’s close on.')).toBeInTheDocument()
    expect(within(region).getByText('Withheld')).toBeInTheDocument()
    expect(within(region).getByText(/2 earlier looks are saved\./)).toBeInTheDocument()
    expect(within(region).queryByRole('region', { name: /past year$/ })).toBeNull()
    expect(within(region).getAllByText('didn’t answer').length).toBe(4) // the sector and the market share one source
    expect(within(region).getAllByText('not used').length).toBe(2)
  })

  test('a refresh the engine never answers says so', async () => {
    const { user, region } = await openDig()
    bridge.refreshDigDeeper.mockRejectedValueOnce(new Error('The engine stopped.'))
    await user.click(within(region).getByRole('button', { name: 'Refresh' }))
    expect(await within(region).findByText('Couldn’t get today’s numbers: The engine stopped.')).toBeInTheDocument()
  })

  test('a load the engine never answers says so', async () => {
    bridge.getDigDeeper.mockRejectedValueOnce(new Error('No engine.'))
    const app = await renderApp()
    await openReport(app.user, 'AAPL')
    await app.user.click(await screen.findByRole('button', { name: 'Dig deeper' }))
    expect(await within(await digRegion()).findByText('Dig deeper didn’t load: No engine.')).toBeInTheDocument()
  })

  test('a prediction with its report hidden, a capped rating and one earlier look', async () => {
    const s = digSnapshot()
    const lv = { ...s.header.levels!, source: 'prediction' as const, report_id: null, buy_trigger: null, sell_trigger: null, buy_reachable: null, sell_reachable: null, report_price: null }
    const { region } = await openDig(digPage(320193, { older: 1, snapshot: digSnapshot(320193, { created_at: now(), header: { ...s.header, levels: lv, since_report: -0.05 } }) }))
    const today = within(region).getByRole('region', { name: 'Today’s numbers' })
    expect(within(today).getByText('Since the prediction')).toBeInTheDocument()
    expect(within(today).getByText('−5.0%')).toHaveClass('down')
    expect(within(region).getByText('not by price alone')).toBeInTheDocument()
    expect(within(region).getByText(/1 earlier look is saved\./)).toBeInTheDocument()
  })

  test('a report with a rating and no range stored: the rating is a word in its colour, and the range is one dash', async () => {
    const s = digSnapshot()
    const lv = { ...s.header.levels!, rating: 'Hold' as const, bear: null, base: null, bull: null }
    const { region } = await openDig(digPage(320193, { snapshot: digSnapshot(320193, { created_at: now(), header: { ...s.header, levels: lv } }) }))
    const today = within(region).getByRole('region', { name: 'Today’s numbers' })
    const fact = (label: string) => within(today).getByText(label).nextElementSibling
    expect(fact('Rating, as of Nov 5')).toHaveTextContent('Hold')
    expect(fact('Rating, as of Nov 5')).toHaveClass('words', 'hold')
    expect(fact('Low – base – high')?.textContent).toBe('—')
    expect(fact('Low – base – high')).toHaveClass('words')
  })
})

describe('long lists', () => {
  const many = <T,>(n: number, make: (i: number) => T) => Array.from({ length: n }, (_, i) => make(i))

  test('the peers table shows the first 12 peers, then all of them on asking', async () => {
    const s = digSnapshot()
    const rows = [s.peers.rows[0], ...many(20, (i) => ({ ...s.peers.rows[1], cik: 5000 + i, ticker: `P${i}`, name: `Peer ${i}` }))]
    const { user, region } = await openDig(fresh({ peers: { ...s.peers, rows } }))
    const peers = within(region).getByRole('region', { name: 'Peers' })
    expect(within(peers).getAllByRole('row')).toHaveLength(1 + 13 + 1)
    await user.click(within(peers).getByRole('button', { name: 'Show all 20 peers' }))
    expect(within(peers).getAllByRole('row')).toHaveLength(1 + 21 + 1)
    expect(within(peers).queryByRole('button', { name: /Show all/ })).toBeNull()
  })

  test('the news shows the newest 12 articles, then all of them on asking', async () => {
    const s = digSnapshot()
    const items = many(30, (i) => ({ ...s.news.items[1], title: `Story ${i}`, url: `https://news.example.net/${i}` }))
    const { user, region } = await openDig(fresh({ news: { ...s.news, items } }))
    const news = within(region).getByRole('region', { name: 'News' })
    expect(within(news).getAllByRole('listitem')).toHaveLength(12)
    await user.click(within(news).getByRole('button', { name: 'Show all 30 articles' }))
    expect(within(news).getAllByRole('listitem')).toHaveLength(30)
  })

  test('the sources name each source once', async () => {
    const { region } = await openDig()
    const sources = within(region).getByRole('region', { name: 'Sources' })
    expect(within(sources).getAllByText('Prices from Massive')).toHaveLength(1)
  })
})

test('All their numbers opens the key figures, and a number no member has (a bank’s left-out ratios) gets no column', async () => {
  const s = digSnapshot()
  const rows = s.peers.rows.map((r) => ({ ...r, numbers: { ...r.numbers, operating_margin: null } }))
  const { user, region } = await openDig(fresh({ peers: { ...s.peers, rows } }))
  const peers = within(region).getByRole('region', { name: 'Peers' })
  expect(within(peers).queryByRole('columnheader', { name: 'Free cash flow yield' })).toBeNull()
  await user.click(within(peers).getByRole('button', { name: 'All their numbers' }))
  expect(within(peers).queryByRole('columnheader', { name: 'Operating margin' })).toBeNull()
  expect(within(peers).getByRole('columnheader', { name: 'Free cash flow yield' })).toBeInTheDocument()
})

// ---------- the AI take ----------

// The toolbar's Write a take, which the card has too until there is a take to show.
const topTake = () => within(document.querySelector('.top') as HTMLElement).getByRole('button', { name: /take/ })
const takePart = (region: HTMLElement) => within(within(region).getByRole('region', { name: 'AI take' }))
const withTakes = (changes: Parameters<typeof takeList>[1]) => bridge.listTakes.mockResolvedValue(ok(takeList(320193, changes)))
const progress = (step: string) => emit('take_progress', { take_id: 'take-new', cik: 320193, step })
const takeDone = (over: object = {}) => emit('take_done', { take_id: 'take-new', cik: 320193, saved: true, code: null, message: null, reset_at: null, ...over })

describe('the AI take', () => {
  test('with no take yet, it says what the AI reads and offers to write one', async () => {
    const { region } = await openDig()
    const take = takePart(region)
    expect(await take.findByRole('button', { name: 'Write a take' })).toBeEnabled()
    expect(take.getByText(/answers five questions from this page, the report and the news/)).toBeInTheDocument()
    expect(bridge.listTakes).toHaveBeenCalledWith(320193)
  })

  test('the button is greyed with the engine’s reason when a take can’t start', async () => {
    withTakes({ blocked: 'A report is running. You can write the take when it’s done.' })
    const { region } = await openDig()
    const take = takePart(region)
    expect(await take.findByRole('button', { name: 'Write a take' })).toBeDisabled()
    expect(take.getByText('A report is running. You can write the take when it’s done.')).toBeInTheDocument()
    expect(topTake()).toBeDisabled()
    expect(topTake()).toHaveAttribute('title', 'A report is running. You can write the take when it’s done.')
  })

  test('writing shows each step, then the take with its five questions', async () => {
    const { region, user } = await openDig()
    const take = takePart(region)
    await user.click(await take.findByRole('button', { name: 'Write a take' }))
    expect(bridge.writeTake).toHaveBeenCalledWith(320193)
    progress('refreshing')
    expect(await take.findByText('Getting today’s numbers…')).toBeInTheDocument()
    progress('writing')
    expect(await take.findByText('Writing the take…')).toBeInTheDocument()
    expect(take.getByRole('button', { name: 'Cancel' })).toBeInTheDocument()
    expect(topTake()).toBeDisabled()
    expect(topTake()).toHaveTextContent('Writing a take')
    withTakes({ takes: [digTake()] })
    takeDone()
    expect(await take.findByText('Written Nov 17 by Claude Code, checked by Codex', { exact: false })).toBeInTheDocument()
    expect(take.getAllByRole('heading', { level: 4 }).map((h) => h.textContent)).toEqual([
      'Is it a great business?',
      'Is the price below what it’s worth, with room to spare?',
      'What could kill it?',
      'Are the sector and the market behind it?',
      'What would make you sell?',
      'Next move'
    ])
    expect(take.getByText('No sentence on this question passed the checks.')).toBeInTheDocument()
    // With a take to show, the toolbar's button writes the next one.
    expect(take.queryByRole('button', { name: 'Write a take' })).toBeNull()
    expect(topTake()).toBeEnabled()
    // The take may have fetched today's numbers first, so the page reads them again.
    await waitFor(() => expect(bridge.getDigDeeper).toHaveBeenCalledTimes(2))
  })

  test('the toolbar’s button writes a take too, and is gone off the page', async () => {
    withTakes({ takes: [digTake()] })
    const { region, user } = await openDig()
    await takePart(region).findByRole('group', { name: 'Next move' })
    await user.click(topTake())
    expect(bridge.writeTake).toHaveBeenCalledWith(320193)
    expect(await takePart(region).findByText('Starting…')).toBeInTheDocument()
    await user.click(sidebar().getByRole('button', { name: /^Settings/ }))
    await waitFor(() => expect(screen.queryByRole('region', { name: /^Dig deeper/ })).toBeNull())
    expect(within(document.querySelector('.top') as HTMLElement).queryByRole('button', { name: /take/ })).toBeNull()
  })

  test('an engine restart mid-take ends the spinner and says the take wasn’t saved', async () => {
    const { region, user } = await openDig()
    const take = takePart(region)
    await user.click(await take.findByRole('button', { name: 'Write a take' }))
    progress('writing')
    expect(await take.findByText('Writing the take…')).toBeInTheDocument()
    emit('engine_restarted', { run_id: null })
    expect(await take.findByText('The engine stopped and was restarted, so the take wasn’t saved. You can write it again.')).toBeInTheDocument()
    expect(take.queryByText('Writing the take…')).not.toBeInTheDocument()
    expect(take.getByRole('button', { name: 'Write a take' })).toBeEnabled()
    // Once the engine is back, the takes are read again.
    const before = bridge.listTakes.mock.calls.length
    emit('hello', { engine_version: 'x', protocol_version: 12 })
    await waitFor(() => expect(bridge.listTakes.mock.calls.length).toBe(before + 1))
  })

  test('a take under way when the page opens shows its step, and Cancel stops it', async () => {
    withTakes({ running: { take_id: 'take-old', cik: 320193, ticker: 'AAPL', step: 'checking' } })
    const { region, user } = await openDig()
    const take = takePart(region)
    expect(await take.findByText('Checking it…')).toBeInTheDocument()
    await user.click(take.getByRole('button', { name: 'Cancel' }))
    expect(bridge.cancelTake).toHaveBeenCalledWith(320193)
  })

  test('a take that ends without saving says why and offers the button again', async () => {
    const { region, user } = await openDig()
    const take = takePart(region)
    await user.click(await take.findByRole('button', { name: 'Write a take' }))
    progress('writing')
    takeDone({ saved: false, code: 'USAGE_LIMIT', message: 'Usage limit reached.', reset_at: null })
    expect(await take.findByText('Your plan’s usage limit is reached. Try again later.')).toBeInTheDocument()
    expect(take.getByRole('button', { name: 'Write a take' })).toBeEnabled()
  })

  test('a take that won’t start says why', async () => {
    bridge.writeTake.mockResolvedValueOnce(fail('Neither Claude Code nor Codex was found.'))
    const { region, user } = await openDig()
    const take = takePart(region)
    await user.click(await take.findByRole('button', { name: 'Write a take' }))
    expect(await take.findByText('The take didn’t start: Neither Claude Code nor Codex was found.')).toBeInTheDocument()
  })

  test('each sentence’s numbered sources open their cited text', async () => {
    withTakes({ takes: [digTake()] })
    const { region, user } = await openDig()
    const take = takePart(region)
    await user.click((await take.findAllByRole('button', { name: 'Source 1: Report source: Item 7' }))[0])
    const cited = take.getByRole('note', { name: 'Report source: Item 7' })
    expect(cited).toHaveTextContent('We sell iPhone, Mac and services.')
    await user.click(take.getAllByRole('button', { name: 'Source 1: News: Example Wire, Nov 16' })[0])
    const news = take.getByRole('note', { name: 'News: Example Wire, Nov 16' })
    await user.click(within(news).getByRole('button', { name: 'Open' }))
    expect(bridge.openExternal).toHaveBeenCalledWith('https://www.reuters.com/technology/apple-chip-example')
    expect(take.getByText('Checker’s note: One article; others are calmer.')).toBeInTheDocument()
  })

  test('the Next move box gives code’s Buy price, both lists and the two fixed lines', async () => {
    withTakes({ takes: [digTake()] })
    const { region } = await openDig()
    const box = within(await takePart(region).findByRole('group', { name: 'Next move' }))
    expect(box.getByText('Our numbers say Buy below $238.00')).toBeInTheDocument()
    expect(box.getByText('Today’s close: $236.50')).toBeInTheDocument()
    expect(box.getByRole('heading', { name: 'Check first' })).toBeInTheDocument()
    expect(box.getByText('What the next filing says about supplier orders.', { exact: false })).toBeInTheDocument()
    expect(box.getByRole('heading', { name: 'What would prove it wrong' })).toBeInTheDocument()
    expect(box.getByText(TAKE_LINE)).toBeInTheDocument()
    expect(box.getByText(ADVICE_SHORT)).toBeInTheDocument()
  })

  test('a price line that is a sentence (a red-flag cap) is set smaller than a Buy price', async () => {
    const capped = digTake(320193, { next_move: { ...digTake().next_move, price_line: 'A red flag holds our rating at Hold, whatever the price.', close_line: null } })
    withTakes({ takes: [capped] })
    const { region } = await openDig()
    const box = within(await takePart(region).findByRole('group', { name: 'Next move' }))
    expect(box.getByText('A red flag holds our rating at Hold, whatever the price.')).toHaveClass('dprice', 'said')
  })

  test('the removed sentences are counted and can be shown', async () => {
    withTakes({ takes: [digTake()] })
    const { region, user } = await openDig()
    const take = takePart(region)
    await user.click(await take.findByText('1 sentence was removed by the checks.'))
    expect(take.getByText('Revenue grew 12% last year.', { exact: false })).toBeVisible()
    expect(take.getByText(/a number outside a placeholder/)).toBeVisible()
  })

  test('an earlier take opens from the list', async () => {
    const older = digTake(320193, { take_id: 'take-older', created_at: '2026-11-12T15:00:00+00:00', writer: 'Codex', checked_by: 'self', checker: null })
    withTakes({ takes: [digTake(), older] })
    const { region, user } = await openDig()
    const take = takePart(region)
    await user.click(await take.findByRole('button', { name: /^Nov 12/ }))
    expect(take.getByText('Written Nov 12 by Codex, self-checked', { exact: false })).toBeInTheDocument()
    await user.click(take.getByRole('button', { name: /^Newest, Nov 17/ }))
    expect(take.getByText('Written Nov 17 by Claude Code, checked by Codex', { exact: false })).toBeInTheDocument()
  })
})
