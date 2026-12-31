// An answer on its own: what the AI or a filing wrote stays words on the page, never markup or a
// link of its own; the source pop-over; and what the drawings do under the pointer.

import { fireEvent, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, test, vi } from 'vitest'

import type { AskAnswer, AskBlock } from '../../shared/protocol'
import { answer, block, line, source } from '../test/ask'
import { bridge } from '../test/bridge'
import { Answer, type AnswerProps } from './Answer'
import { startTurn, type Turn } from './turns'

const turn = (a: Partial<AskAnswer> = {}, over: Partial<Turn> = {}): Turn => {
  const made = answer(a)
  return {
    ...startTurn('t1', 'What does Apple say?', { question: 'What does Apple say?', mode: 'fast' }, 'c1', 0),
    running: false,
    lines: made.lines,
    sources: Object.fromEntries(made.sources.map((s) => [s.id, s])),
    blocks: Object.fromEntries(made.blocks.map((b) => [b.id, b])),
    answer: made,
    ...over
  }
}
const show = (t: Turn, over: Partial<AnswerProps> = {}) => {
  const props = { turn: t, last: true, blocked: false, onAsk: vi.fn(), onOpenReport: vi.fn(), ...over }
  return { ...render(<Answer {...props} />), ...props, user: userEvent.setup() }
}
const shown = (b: Partial<AskBlock>) => turn({ lines: [line(1, { kind: 'show', block: 'b1' })], blocks: [block(b)] })

const HOSTILE = '<img src=x onerror="alert(1)"><script>alert(2)</script><a href="javascript:alert(3)">click</a>'

describe('outside words stay words', () => {
  test('markup in a line, its label, a source or a filing page is shown as text', async () => {
    const { container, user } = show(
      turn({
        lines: [line(1, { text: HOSTILE, label: HOSTILE, sources: ['s1'] }), line(2, { kind: 'head', text: HOSTILE }), line(3, { kind: 'general', text: HOSTILE }), line(4, { kind: 'show', block: 'b1' })],
        sources: [source({ title: HOSTILE, text: HOSTILE })],
        blocks: [block({ kind: 'passage', title: HOSTILE, note: HOSTILE, text: HOSTILE })],
        searched: [HOSTILE],
        next: [HOSTILE]
      })
    )
    await user.click(container.querySelector<HTMLElement>('.achip')!)
    expect(screen.getByRole('dialog', { name: 'Sources' })).toHaveTextContent('<script>alert(2)</script>')
    expect(document.querySelectorAll('img, script, a, iframe, object')).toHaveLength(0)
  })

  test('markup in a table, the score parts, bars and ranges is shown as text too', () => {
    for (const b of [
      { kind: 'table', title: HOSTILE, note: HOSTILE, columns: [HOSTILE, 'x'], rows: [[HOSTILE, HOSTILE]] },
      { kind: 'score_parts', title: HOSTILE, columns: ['Part', HOSTILE], rows: [[HOSTILE, '80'], ['Growth', HOSTILE]] },
      { kind: 'bars', title: HOSTILE, bars: [{ label: HOSTILE, value: 2, text: HOSTILE }, { label: 'B', value: null, text: HOSTILE }] },
      { kind: 'ranges', title: HOSTILE, ranges: [{ ticker: 'AAPL', name: HOSTILE, low: 1, middle: 2, high: 3, price: 2 }] }
    ] as Partial<AskBlock>[]) {
      const { container, unmount } = show(shown(b))
      expect(container.querySelector('figure')).toHaveTextContent('<script>')
      expect(container.querySelectorAll('img, script, a')).toHaveLength(0)
      unmount()
    }
  })

  test('only https links are offered, at most six, and they open through the main process', async () => {
    const links = ['javascript:alert(1)', 'http://sec.gov/a', 'file:///etc/passwd', ...Array.from({ length: 8 }, (_, i) => `https://www.sec.gov/${i}`)].map((url, i) => ({ id: `l${i}`, url, text: i === 3 ? '' : `Link ${i}` }))
    const { container, user, onOpenReport } = show(turn({ lines: [line(1, { sources: ['s1', 'missing'] })], sources: [source({ url: 'javascript:alert(1)', report_id: 'rep-1', links })] }))
    await user.click(container.querySelector<HTMLElement>('.achip')!)
    const pop = within(screen.getByRole('dialog', { name: 'Sources' }))
    expect(pop.queryByRole('button', { name: 'Open the filing at SEC' })).toBeNull()
    expect(pop.getAllByRole('button').map((b) => b.textContent)).toEqual(['Open the report', 'Filing', 'Link 4', 'Link 5', 'Link 6', 'Link 7', 'Link 8'])
    await user.click(pop.getByRole('button', { name: 'Filing' }))
    expect(bridge.openExternal).toHaveBeenCalledWith('https://www.sec.gov/0')
    await user.click(pop.getByRole('button', { name: 'Open the report' }))
    expect(onOpenReport).toHaveBeenCalledWith('rep-1')
  })
})

describe('the source pop-over', () => {
  const open = async () => {
    const view = show(turn({ lines: [line(1, { sources: ['s1', 's2'] })], sources: [source(), source({ id: 's2', title: 'Another' })] }))
    await view.user.click(screen.getByRole('button', { name: '2 sources' }))
    expect(screen.getByRole('dialog', { name: 'Sources' })).toBeInTheDocument()
    return view
  }

  test('a click outside, a new window size, a second click or Esc closes it', async () => {
    const { user } = await open()
    const chip = screen.getByRole('button', { name: '2 sources' })
    fireEvent.pointerDown(screen.getByRole('dialog', { name: 'Sources' }))
    expect(screen.getByRole('dialog', { name: 'Sources' })).toBeInTheDocument()
    fireEvent.pointerDown(document.body)
    expect(screen.queryByRole('dialog', { name: 'Sources' })).toBeNull()
    await user.click(chip)
    fireEvent(window, new Event('resize'))
    expect(screen.queryByRole('dialog', { name: 'Sources' })).toBeNull()
    await user.click(chip)
    await user.click(chip)
    expect(screen.queryByRole('dialog', { name: 'Sources' })).toBeNull()
    await user.click(chip)
    await user.keyboard('x{Escape}')
    expect(screen.queryByRole('dialog', { name: 'Sources' })).toBeNull()
    expect(chip).toHaveFocus()
  })

  test('only a real move of the page closes it', async () => {
    await open()
    fireEvent.scroll(document)
    expect(screen.getByRole('dialog', { name: 'Sources' })).toBeInTheDocument()
    vi.spyOn(screen.getByRole('button', { name: '2 sources' }), 'getBoundingClientRect').mockReturnValue(new DOMRect(0, 90, 10, 10))
    fireEvent.scroll(document)
    expect(screen.queryByRole('dialog', { name: 'Sources' })).toBeNull()
  })
})

describe('what is under an answer', () => {
  test('what to ask next, and In depth, ask with the right question', async () => {
    const { user, onAsk } = show(turn({ next: ['And Microsoft?'], offer_depth: true }))
    await user.click(screen.getByRole('button', { name: 'And Microsoft?' }))
    expect(onAsk).toHaveBeenLastCalledWith({ question: 'And Microsoft?', mode: 'fast' }, 'And Microsoft?')
    await user.click(screen.getByRole('button', { name: 'Try this In depth' }))
    expect(onAsk).toHaveBeenLastCalledWith({ question: 'What does Apple say?', mode: 'depth' }, 'What does Apple say?')
  })

  test('says how it was made: the second check, code alone, chat, and lines left out', () => {
    const said = (a: Partial<AskAnswer>, over: Partial<Turn> = {}) => {
      const { container, unmount } = show(turn(a, over))
      const text = container.querySelector('.ahow')!.textContent
      unmount()
      return text
    }
    expect(said({ check: 'done', left_out: 1 }, { secs: 1 })).toBe('Fast · 1 second · second check done · 1 line left out by the checks')
    expect(said({ check: 'failed', left_out: 2 }, { secs: 3 })).toBe('Fast · 3 seconds · the second check couldn’t run · 2 lines left out by the checks')
    expect(said({ by_ai: false })).toBe('Fast · written by code, no AI')
    expect(said({ kind: 'chat' })).toBe('Fast · general chat, not from your data')
  })

  test('a question with no answer kept says so', () => {
    show(turn({}, { answer: null, lines: [] }), { last: false })
    expect(screen.getByText('No answer was kept.')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Try again' })).toBeNull()
  })

  test('a line struck out by the second check waits for its new words, alone or in a list', () => {
    const { container } = show(turn({ lines: [line(1, { kind: 'gap', label: 'Risk' }), line(2, { style: 'point' }), line(3, { kind: 'gap', style: 'point' })] }))
    expect(container.querySelectorAll('.await').length).toBeGreaterThan(0)
  })
})

describe('the drawings', () => {
  const prices = [
    { ticker: 'AAPL', name: 'Apple Inc. with a long name', points: [['2026-01-02', 0], ['2026-01-05', 5], ['2026-01-06', 8]] },
    { ticker: 'MSFT', name: 'Microsoft', points: [['2026-01-02', 0], ['2026-01-05', -2], ['2026-01-06', 1]] }
  ] as unknown as AskBlock['series']

  test('pointing at a line chart shows that day’s figures, highest first, until the pointer leaves', () => {
    const { container } = show(shown({ kind: 'line' as AskBlock['kind'], title: 'Prices', unit: '%', series: prices, marks: [{ date: '2026-01-05', label: 'Buy' }] as unknown as AskBlock['marks'] }))
    const plot = container.querySelector('.aplot')!
    expect(container.querySelector('.atip')).toBeNull()
    fireEvent.pointerMove(plot, { clientX: 10_000 })
    const tip = container.querySelector('.atip')!
    expect(tip).toHaveTextContent('Jan 6')
    expect([...tip.querySelectorAll('div')].map((d) => d.textContent)).toEqual([expect.stringContaining('Apple'), expect.stringContaining('Microsoft')])
    fireEvent.pointerLeave(plot)
    expect(container.querySelector('.atip')).toBeNull()
    expect(container.querySelector('.when title')).toHaveTextContent('Buy, Jan 5')
  })

  test('with no prices it says so, and a table of charted companies has their colours', () => {
    const none = show(shown({ kind: 'line' as AskBlock['kind'], title: 'Prices', series: [] }))
    expect(screen.getByText('There are no prices to draw.')).toBeInTheDocument()
    none.unmount()
    const { container } = show(
      turn({
        lines: [line(1, { kind: 'show', block: 'b1' }), line(2, { kind: 'show', block: 'b2' })],
        blocks: [block({ kind: 'line' as AskBlock['kind'], title: 'Prices', series: prices }), block({ id: 'b2', columns: ['Company', 'Rating', 'Move'], rows: [['Apple', 'Buy', '-3%'], ['Microsoft', 'Hold', '+2%']], tickers: ['AAPL', 'MSFT'] })]
      })
    )
    expect(container.querySelectorAll('.asktable .dot')).toHaveLength(2)
    expect(container.querySelector('.tag4.buy')).toHaveTextContent('Buy')
  })

  test('the prices under a range are laid out inside its width', () => {
    const width = vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(300)
    const own = vi.spyOn(HTMLElement.prototype, 'offsetWidth', 'get').mockReturnValue(40)
    try {
      const { container } = show(shown({ kind: 'ranges', ranges: [{ ticker: 'AAPL', name: 'Apple', low: 100, middle: 101, high: 200, price: 150 }] as AskBlock['ranges'] }))
      const at = [...container.querySelectorAll<HTMLElement>('.t span')].map((s) => parseFloat(s.style.left))
      expect(at).toHaveLength(3)
      expect(at[1] - at[0]).toBeGreaterThanOrEqual(40)
      expect(at[2] + 40).toBeLessThanOrEqual(300)
      expect(container.querySelector<HTMLElement>('.today span')!.style.left).toMatch(/px$/)
    } finally {
      width.mockRestore()
      own.mockRestore()
    }
  })
})
