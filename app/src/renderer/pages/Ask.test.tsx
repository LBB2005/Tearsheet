// Ask in the whole app: a question from the starters or typed, its answer as the notes come, a
// saved chat, and what happens when the answer is stopped, refused or outlives the page.

import { screen, waitFor, within } from '@testing-library/react'
import { describe, expect, test, vi } from 'vitest'

import { answer, block, chat, line, message, source } from '../test/ask'
import { renderApp } from '../test/app'
import { bridge, emit, fail, menu, ok } from '../test/bridge'

const at = { chat_id: 'chat-new', message_id: 'msg-new' }
const field = () => screen.getByRole('textbox', { name: 'Your question' })
const page = () => within(document.querySelector('.ask') as HTMLElement)
const side = () => within(screen.getByRole('complementary', { name: 'Sidebar' }))
const send = (method: string, more: Record<string, unknown> = {}, ids = at) => emit(method, { ...ids, ...more })
const done = (over = {}, more = {}) => send('ask_done', { status: 'done', code: null, message: null, reset_at: null, answer: answer(over), ...more })

async function openAsk() {
  const app = await renderApp()
  menu('ask')
  await waitFor(() => expect(field()).toHaveFocus())
  return app
}

describe('a new chat', () => {
  test('⌘E opens it with the cursor in the box, and the sidebar shows the chats', async () => {
    await openAsk()
    expect(page().getByRole('heading', { name: 'Ask about your companies' })).toBeInTheDocument()
    expect(side().getByRole('button', { name: 'Chats' })).toHaveAttribute('aria-pressed', 'true')
    expect(side().getByRole('button', { name: /^Ask/ })).toHaveAttribute('aria-current', 'page')
  })

  test('Return asks, ⇧Return is a new line, and an empty box asks for a question', async () => {
    const { user } = await openAsk()
    await user.keyboard('{Enter}')
    expect(page().getByRole('status')).toHaveTextContent('Type a question first.')
    expect(bridge.ask).not.toHaveBeenCalled()
    await user.type(field(), 'One{Shift>}{Enter}{/Shift}two')
    expect(field()).toHaveValue('One\ntwo')
    await user.keyboard('{Enter}')
    expect(bridge.ask).toHaveBeenCalledWith({ question: 'One\ntwo', mode: 'fast' })
    expect(field()).toHaveValue('')
  })
})

describe('an answer', () => {
  test('shows its steps, then its lines as they come, then how it was made and what to ask next', async () => {
    const { user } = await openAsk()
    await user.click(page().getByRole('button', { name: 'What does Apple say about tariffs?' }))
    expect(page().getByRole('heading', { name: 'What does Apple say about tariffs?' })).toBeInTheDocument()
    expect(page().getByText('Working out what to look up')).toBeInTheDocument()
    send('ask_step', { step: 'look', text: 'Looking' })
    expect(page().getByText('Worked out what to look up')).toBeInTheDocument()
    expect(document.querySelector('.aghost.data')).not.toBeNull()
    send('ask_line', { line: line(1, { text: 'They may **raise costs**.', sources: ['s1'] }), sources: [source()], block: null })
    expect(page().getByText('raise costs').tagName).toBe('B')
    expect(document.querySelector('.aghost')).toBeNull()
    done({ lines: [line(1, { text: 'They may raise costs.', sources: ['s1'] })], sources: [source()], next: ['How big is that cost?'], searched: ['3 filings'], check: 'done' })
    expect(page().getByText(/^Fast.*second check done$/)).toBeInTheDocument()
    await user.click(page().getByRole('button', { name: 'How big is that cost?' }))
    expect(bridge.ask).toHaveBeenLastCalledWith({ question: 'How big is that cost?', mode: 'fast', chat_id: 'chat-new' })
  })

  test('ordinary chat reads as plain paragraphs, and says once that it is not from the data', async () => {
    const { user } = await openAsk()
    await user.type(field(), 'whats up{Enter}')
    done({ kind: 'chat', lines: [line(1, { kind: 'say', text: 'Not much!\nYou?' }), line(2, { kind: 'say', style: 'point', label: 'Light', text: 'Keep it dark.' })] })
    const said = page().getByText(/Not much!/)
    expect(said).toHaveClass('say')
    expect(said).not.toHaveClass('fine')
    expect(page().getByRole('listitem')).toHaveTextContent('Light. Keep it dark.')
    expect(page().getByText(/^Fast.*general chat, not from your data$/)).toBeInTheDocument()
    expect(page().queryByText(/General explanation/)).toBeNull()
  })

  test('a source opens over the page with its words and the filing at SEC; Esc closes it', async () => {
    const { user } = await openAsk()
    await user.type(field(), 'Tariffs?{Enter}')
    done({ lines: [line(1, { sources: ['s1'] })], sources: [source()] })
    const chip = page().getByRole('button', { name: /^10-K, Oct 31\b/ })
    await user.click(chip)
    const pop = within(screen.getByRole('dialog', { name: 'Sources' }))
    expect(pop.getByText('Tariffs may raise our costs.')).toBeInTheDocument()
    await user.click(pop.getByRole('button', { name: 'Open the filing at SEC' }))
    expect(bridge.openExternal).toHaveBeenCalledWith('https://www.sec.gov/a.htm')
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('dialog', { name: 'Sources' })).toBeNull()
    expect(chip).toHaveFocus()
  })

  test('a table, a chart, ranges, bars and a filing page all draw', async () => {
    const { user } = await openAsk()
    await user.type(field(), 'Compare them{Enter}')
    const day = [['2026-01-02', 0], ['2026-02-02', 0.1]]
    const blocks = [
      block({ id: 'b1', columns: ['Company', 'Rating', '1 year'], rows: [['Apple', 'Buy', '-4.0%']], tickers: ['AAPL'] }),
      block({ id: 'b2', kind: 'line', unit: 'percent', title: 'Price moves', series: [{ name: 'Apple', ticker: 'AAPL', points: day }, { name: 'Tesla', ticker: 'TSLA', points: day }] as never }),
      block({ id: 'b3', kind: 'ranges', title: 'Value ranges', ranges: [{ ticker: 'AAPL', name: 'Apple', low: 90, middle: 100, high: 120, price: 95 }] as never }),
      block({ id: 'b4', kind: 'bars', title: 'Margins', bars: [{ label: 'Apple', value: 0.3, text: '30%' }, { label: 'Tesla', value: null, text: '' }] as never }),
      block({ id: 'b5', kind: 'passage', title: 'Apple 10-K filed 3 Nov 2026', text: 'On 31 October 2026 we said so.' }),
      block({ id: 'b6', kind: 'score_parts', title: 'Score', columns: ['', 'Value'], rows: [['AAPL', '72'], ['TSLA', 'No score']] })
    ]
    done({ blocks, lines: blocks.map((b, i) => line(i + 1, { kind: 'show', block: b.id, text: '' })) })
    expect(page().getByRole('cell', { name: '−4.0%' })).toHaveClass('fell')
    expect(page().getByRole('img', { name: 'Price moves: Apple +10.0%, Tesla +10.0%' })).toBeInTheDocument()
    expect(page().getByRole('img', { name: /^Apple: low \$90\.00, middle \$100\.00, high \$120\.00, price \$95\.00$/ })).toBeInTheDocument()
    expect(page().getByText('No figure')).toBeInTheDocument()
    // A filing's own words are never touched, its dates included.
    expect(page().getByText('On 31 October 2026 we said so.')).toBeInTheDocument()
    expect(page().getByText(/^Apple 10-K filed Nov 3\b/)).toBeInTheDocument()
    expect(page().getByTitle('No score')).toHaveTextContent('–')
  })

  test('notes that overtake the reply naming the question still count', async () => {
    const { user } = await openAsk()
    let reply = (_: unknown) => {}
    bridge.ask.mockImplementationOnce(() => new Promise((r) => (reply = r as never)))
    await user.type(field(), 'Quick?{Enter}')
    send('ask_line', { line: line(1, { text: 'Early.' }), sources: [], block: null })
    done({ lines: [line(1, { text: 'Early.' })] })
    reply(ok(at))
    expect(await page().findByText('Early.')).toBeInTheDocument()
    await waitFor(() => expect(page().getByRole('button', { name: 'Ask' })).toBeInTheDocument())
  })
})

describe('when it does not go to plan', () => {
  test('Stop stops it, and Try again asks the same question', async () => {
    const { user } = await openAsk()
    await user.type(field(), 'Long one{Enter}')
    await user.click(page().getByRole('button', { name: 'Stop' }))
    expect(bridge.stopAsk).toHaveBeenCalled()
    done({ lines: [], error: 'Stopped.' }, { status: 'stopped' })
    expect(page().getByRole('alert')).toHaveTextContent('Stopped.')
    await user.click(page().getByRole('button', { name: 'Try again' }))
    expect(bridge.ask).toHaveBeenLastCalledWith({ question: 'Long one', mode: 'fast', chat_id: 'chat-new' })
  })

  test('a refused question says why, and asking again takes its place', async () => {
    const { user } = await openAsk()
    bridge.ask.mockResolvedValueOnce(fail('The safety check is running.', 'SAFETY_CHECK_RUNNING'))
    await user.type(field(), 'Now?{Enter}')
    expect(await page().findByRole('alert')).toHaveTextContent('The safety check is running.')
    await user.click(page().getByRole('button', { name: 'Try again' }))
    expect(page().getAllByRole('heading', { name: 'Now?' })).toHaveLength(1)
    expect(page().queryByRole('alert')).toBeNull()
  })

  test('the engine stopping ends the answer in plain words', async () => {
    const { user } = await openAsk()
    await user.type(field(), 'Hello{Enter}')
    emit('engine_restarted', {})
    expect(await page().findByRole('alert')).toHaveTextContent('Tearsheet’s engine stopped while it was answering.')
  })
})

describe('leaving and coming back', () => {
  test('an answer carries on while another page shows, and what was typed stays', async () => {
    const { user } = await openAsk()
    await user.type(field(), 'First{Enter}')
    await user.type(field(), 'half a thought')
    await user.click(side().getByRole('button', { name: /^New report/ }))
    expect(document.querySelector('.ask')).toBeNull()
    done({ lines: [line(1, { text: 'Finished meanwhile.' })] })
    bridge.listChats.mockResolvedValue(ok({ chats: [chat('chat-new', 'First')], running: null }))
    menu('ask')
    expect(field()).toHaveValue('half a thought')
    expect(page().queryByText('Finished meanwhile.')).toBeNull()
  })

  test('a saved chat opens with its answers; a question still running there carries on', async () => {
    bridge.listChats.mockResolvedValue(ok({ chats: [chat('c1', 'Apple and tariffs')], running: { chat_id: 'c1', message_id: 'm2' } }))
    bridge.getChat.mockResolvedValue(ok({ chat_id: 'c1', title: 'Apple and tariffs', created_at: '', updated_at: '', messages: [message({ answer: answer({ lines: [line(1, { text: 'Saved.' })] }) }), message({ message_id: 'm2', question: 'And now?', status: 'running', answer: null })] }))
    const { user } = await openAsk()
    await user.click(await side().findByRole('button', { name: /^Apple and tariffs/ }))
    expect(await page().findByText('Saved.')).toBeInTheDocument()
    expect(page().getByRole('button', { name: 'Stop' })).toBeInTheDocument()
    send('ask_done', { status: 'done', code: null, message: null, reset_at: null, answer: answer({ lines: [line(1, { text: 'Now this.' })] }) }, { chat_id: 'c1', message_id: 'm2' })
    expect(page().getByText('Now this.')).toBeInTheDocument()
    expect(page().getByRole('button', { name: 'Ask' })).toBeInTheDocument()
  })

  test('while another chat is being answered, a new one says so and does not ask', async () => {
    const { user } = await openAsk()
    await user.type(field(), 'First{Enter}')
    menu('ask')
    expect(page().getByRole('status')).toHaveTextContent('Tearsheet is answering in another chat.')
    await user.type(field(), 'Second{Enter}')
    expect(bridge.ask).toHaveBeenCalledTimes(1)
    expect(field()).toHaveValue('Second')
  })
})

describe('the box', () => {
  test('a ready-made question asks for its company, and goes with it', async () => {
    bridge.getAsk.mockResolvedValue(ok({ skills: [{ id: 'risks', title: 'Biggest risks', about: 'What could go wrong', least: 1, most: 1, subject: null }], running: null, blocked: null, usage: null, search_ready: true }))
    const { user } = await openAsk()
    await waitFor(() => expect(page().getByRole('button', { name: 'Skills' })).toBeEnabled())
    await user.click(page().getByRole('button', { name: 'Skills' }))
    await user.click(page().getByRole('menuitem', { name: /Biggest risks/ }))
    const company = page().getByRole('textbox', { name: 'Add a company' })
    expect(company).toHaveFocus()
    await user.click(page().getByRole('button', { name: 'Ask' }))
    expect(page().getByRole('status')).toHaveTextContent('Choose a company first.')
    await user.type(company, 'aapl')
    await page().findByRole('group', { name: 'Companies found' })
    await user.keyboard('{Enter}')
    await waitFor(() => expect(field()).toHaveFocus())
    await user.keyboard('{Enter}')
    expect(bridge.ask).toHaveBeenCalledWith(expect.objectContaining({ question: '', skill: 'risks', ciks: [expect.any(Number)] }))
    expect(page().getByRole('heading', { name: 'Biggest risks: AAPL' })).toBeInTheDocument()
  })

  test('In depth says how much of the plan is used, and is what gets asked', async () => {
    bridge.getAsk.mockResolvedValue(ok({ skills: [], running: null, blocked: null, usage: 'You’ve used 85% of this window.', search_ready: true }))
    const { user } = await openAsk()
    await waitFor(() => expect(bridge.getAsk).toHaveBeenCalled())
    await user.click(page().getByRole('button', { name: 'In depth' }))
    expect(page().getByRole('status')).toHaveTextContent('You’ve used 85% of this window.')
    await user.type(field(), 'Deep{Enter}')
    expect(bridge.ask).toHaveBeenCalledWith({ question: 'Deep', mode: 'depth' })
  })

  test('says once that the filings are being got ready, and stops when they are', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    try {
      const state = { skills: [], running: null, blocked: null, usage: null }
      bridge.getAsk.mockResolvedValueOnce(ok({ ...state, search_ready: false }))
      await renderApp({ advanceTimers: vi.advanceTimersByTime })
      menu('ask')
      await waitFor(() => expect(page().getByRole('status')).toHaveTextContent('Getting your filings ready to search.'))
      await vi.advanceTimersByTimeAsync(1600)
      await waitFor(() => expect(page().getByRole('status')).toHaveTextContent(/^$/))
    } finally {
      vi.useRealTimers()
    }
  })
})
