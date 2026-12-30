// The globe on the New report page: what its canvas draws for each scene, pointing at it, pressing
// and turning it, and the lists beside it. jsdom draws nothing, so a pretend canvas (`paper`)
// keeps what was drawn, and frames go by when a test says so.

import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, test, vi } from 'vitest'

import type { CompanyRow, GroupCompany } from '../../shared/protocol'
import { setMotionLevel } from '../motion'
import { renderApp } from '../test/app'
import { bridge, COMPANIES, fail, line, lineItem, ok } from '../test/bridge'
import { Globe } from './Globe'
import type { Scene } from './globeScene'

const SECTORS = ['Energy', 'Financials', 'Health Care', 'Industrials', 'Information Technology']
const MANY: GroupCompany[] = Array.from({ length: 200 }, (_, i) => ({ ticker: `T${i}`, cik: i, name: `Company ${i}`, sector: SECTORS[i % 5], weight: 8 / (i + 1), groups: i < 6 ? [] : ['rest'] }))
const RATINGS = ['Buy', 'Hold', 'Sell', null, 'Buy', 'Hold', 'Buy']
// Seven reports: six finished, and T6's unfinished.
const ROWS: CompanyRow[] = RATINGS.map((rating, i) => ({ ...COMPANIES[0], ticker: `T${i}`, cik: i, rating, report_date: '2026-11-05' }))

// What the canvas was told to draw since it was last cleared.
const paper = { dots: [] as [number, number, number][], text: [] as { said: string; x: number; y: number }[], frames: 0 }
const spot = (said: string) => paper.text.find((t) => t.said === said)
const words = () => paper.text.map((t) => t.said)

function pretendCanvas() {
  const kept: Record<string, unknown> = {
    clearRect: () => {
      paper.dots = []
      paper.text = []
      paper.frames++
    },
    arc: (x: number, y: number, r: number) => paper.dots.push([x, y, r]),
    fillText: (said: string, x: number, y: number) => paper.text.push({ said, x, y }),
    measureText: (text: string) => ({ width: text.length * 60, actualBoundingBoxAscent: 70 }),
    createRadialGradient: () => ({ addColorStop: () => undefined }),
    // Off screen, the rating's letters: a solid block, as good as any word.
    getImageData: (_x: number, _y: number, w: number, h: number) => ({ data: new Uint8ClampedArray(w * h * 4).fill(255) })
  }
  return new Proxy(kept, { get: (t, k: string) => t[k] ?? (() => undefined), set: (t, k: string, v) => ((t[k] = v), true) })
}

let queue: { id: number; run: FrameRequestCallback }[] = []
let clock = 0
// Lets up to n frames go by, 16 ms each; gives how many were asked for.
function frames(n: number): number {
  let ran = 0
  act(() => {
    for (; ran < n && queue.length; ran++) {
      const now = queue
      queue = []
      clock += 16
      now.forEach(({ run }) => run(clock))
    }
  })
  return ran
}

const W = 1000
const H = 700
const LEFT = 400

beforeEach(() => {
  queue = []
  clock = 0
  let id = 0
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockImplementation((() => pretendCanvas()) as never)
  vi.spyOn(HTMLCanvasElement.prototype, 'clientWidth', 'get').mockReturnValue(W)
  vi.spyOn(HTMLElement.prototype, 'clientHeight', 'get').mockReturnValue(H)
  vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (this: HTMLElement) {
    const w = this.classList.contains('hcol') || this.classList.contains('op') ? LEFT : W
    return { x: 0, y: 0, left: 0, top: 0, right: w, bottom: H, width: w, height: H, toJSON: () => null }
  })
  vi.spyOn(performance, 'now').mockImplementation(() => clock)
  vi.spyOn(document, 'hasFocus').mockReturnValue(true)
  vi.stubGlobal('requestAnimationFrame', (run: FrameRequestCallback) => (queue.push({ id: ++id, run }), id))
  vi.stubGlobal('cancelAnimationFrame', (gone: number) => (queue = queue.filter((f) => f.id !== gone)))
  HTMLElement.prototype.setPointerCapture = vi.fn()
})
afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

// Moves for real: the pretend screen has Reduce motion on.
function moving() {
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener: () => undefined, removeEventListener: () => undefined }))
  setMotionLevel('full')
}

function show(scene: Scene, over: { companies?: GroupCompany[]; onPick?: (c: GroupCompany) => void; lead?: HTMLElement } = {}) {
  const page = (next: Scene) => (
    <div className="pagebody">
      <Globe companies={over.companies ?? MANY} reports={ROWS} scene={next} onPick={over.onPick} lead={over.lead} />
      <div className="hcol" />
    </div>
  )
  const view = render(page(scene))
  return { ...view, to: (next: Scene) => view.rerender(page(next)), canvas: document.querySelector('canvas') as HTMLCanvasElement }
}
const tip = () => document.querySelector('.gtip') as HTMLElement
const run = (stage: number, part: number, of: number, stopped: 'no' | 'hold' | 'bad' = 'no'): Scene => ({ kind: 'run', ticker: 'T1', stage, part, of, stopped })

describe('what it draws', () => {
  test('at rest: every company, the sectors, and how many have a finished report', () => {
    const { to } = show({ kind: 'rest' })
    expect(paper.dots.length).toBeGreaterThan(200)
    expect(words()).toContain('6 of 200 have a report')
    to({ kind: 'sectors', on: null })
    expect(words().filter((w) => SECTORS.includes(w)).length).toBeGreaterThan(0)
  })

  test('a short list gathers with every ticker on; a longer one names what fits', () => {
    const few = Array.from({ length: 9 }, (_, i) => `T${i * 7}`)
    const { to } = show({ kind: 'some', tickers: few })
    for (const t of few) expect(words()).toContain(t)
    expect(words()).toContain('9 of 200 companies')
    to({ kind: 'sectors', on: 'Energy' })
    const named = words().filter((w) => /^T\d/.test(w))
    expect(named.length).toBeGreaterThan(5)
    for (const t of named) expect(Number(t.slice(1)) % 5).toBe(0)
    // The one picked is named in its row, and its label would cover its companies.
    expect(words()).not.toContain('Energy')
    to({ kind: 'some', tickers: ['T4'] })
    expect(words()).toContain('T4')
    to({ kind: 'some', tickers: MANY.map((c) => c.ticker) })
    expect(words()).toContain('200 of 200 companies')
  })

  test('typing: the company found, larger than the other matches, then no match', () => {
    const { to } = show({ kind: 'found', ticker: 'T3', among: ['T3', 'T30'] })
    expect(words()).toEqual(expect.arrayContaining(['T3', 'Industrials']))
    to({ kind: 'none' })
    expect(words()).toContain('No match')
  })

  test('one company up close: none of its peers touches it, or another', () => {
    show({ kind: 'one', ticker: 'T1' })
    const names = paper.text.filter((t) => /^T\d/.test(t.said))
    expect(names).toHaveLength(10)
    for (const a of names) for (const b of names) if (a !== b) expect(Math.hypot(a.x - b.x, a.y - b.y)).toBeGreaterThan(50)
  })

  test('a run: the peers, the reads, the sections, the checks, then the rating in dots', () => {
    const { to } = show(run(0, 2, 5))
    expect(words()).toContain('T1')
    to(run(2, 5, 9))
    expect(words()).toEqual(['5 of 9 AI reads done'])
    to(run(3, 1, 7))
    expect(words()).toEqual(['1 of 7 sections written'])
    to(run(4, 3, 7))
    const three = paper.dots.map((d) => d.join())
    to(run(4, 4, 7))
    expect(words()).toEqual(['4 of 7 sections checked'])
    expect(paper.dots.map((d) => d.join())).not.toEqual(three)
    to(run(4, 4, 7, 'hold'))
    to(run(0, 2, 5, 'bad'))
    expect(words()).toContain('T1')
    to({ kind: 'done', ticker: 'T1', rating: 'Buy' })
    expect(paper.dots.length).toBeGreaterThan(100)
    // A company the list doesn't have: the whole globe.
    to({ kind: 'one', ticker: 'NOPE' })
    expect(paper.dots.length).toBeGreaterThan(200)
  })

  test('nothing is drawn under the page’s own column', () => {
    show({ kind: 'some', tickers: MANY.slice(0, 40).map((c) => c.ticker) })
    for (const [x, , r] of paper.dots) expect(x + r).toBeGreaterThan(LEFT - 10)
  })

  test('a canvas with no drawing (or no companies yet) is no trouble', () => {
    show({ kind: 'rest' }, { companies: [] }).unmount()
    vi.mocked(HTMLCanvasElement.prototype.getContext).mockReturnValue(null)
    const { to } = show({ kind: 'rest' })
    to({ kind: 'done', ticker: 'T1', rating: 'Buy' })
    expect(document.querySelector('canvas')).toBeInTheDocument()
  })
})

describe('pointing at it', () => {
  test('the magnifier names the company under the pointer, and a press picks it', () => {
    const onPick = vi.fn()
    const { canvas } = show({ kind: 'rest' }, { onPick })
    expect(tip()).not.toBeVisible()
    fireEvent.pointerMove(canvas, { clientX: 720, clientY: 340 })
    const named = tip().querySelector('b')!.textContent!
    expect(tip()).toBeVisible()
    expect(canvas).toHaveClass('pick')
    expect(words()).toContain(named)
    // Its neighbours have names too, and room for them.
    expect(words().filter((w) => /^T\d/.test(w)).length).toBeGreaterThan(5)
    fireEvent.mouseDown(canvas)
    fireEvent.pointerDown(canvas, { button: 0, clientX: 720, clientY: 340 })
    fireEvent.pointerUp(canvas)
    expect(onPick).toHaveBeenCalledWith(expect.objectContaining({ ticker: named }))
    expect(tip()).not.toBeVisible()
  })

  test('each name shown is where that company is found', () => {
    const { canvas } = show({ kind: 'rest' })
    fireEvent.pointerMove(canvas, { clientX: 720, clientY: 340 })
    for (const { said, x, y } of paper.text.filter((t) => /^T\d/.test(t.said) && Math.hypot(t.x - 720, t.y - 340) < 60)) {
      fireEvent.pointerMove(canvas, { clientX: x, clientY: y })
      expect(tip().querySelector('b')).toHaveTextContent(said)
      fireEvent.pointerMove(canvas, { clientX: 720, clientY: 340 })
    }
    // Nothing to pick while a report is written: no pointing hand.
    expect(canvas).not.toHaveClass('pick')
  })

  test('says what report it has', () => {
    const { canvas, to } = show({ kind: 'some', tickers: ['T0', 'T3', 'T6', 'T7'] })
    const says = (ticker: string) => {
      const at = spot(ticker)!
      fireEvent.pointerMove(canvas, { clientX: at.x, clientY: at.y })
      return tip().querySelector('small')!.textContent
    }
    expect(says('T0')).toBe('Buy')
    expect(says('T3')).toBe('Report from Nov 5')
    expect(says('T6')).toBe('Unfinished report')
    expect(says('T7')).toBe('No report yet')
    to(run(2, 1, 3))
    expect(tip()).not.toBeVisible()
    fireEvent.pointerMove(canvas, { clientX: 700, clientY: 300 })
    fireEvent.pointerDown(canvas, { button: 0, clientX: 700, clientY: 300 })
    fireEvent.pointerUp(canvas)
    expect(tip()).not.toBeVisible()
  })

  test('a drag turns it and picks nothing, and leaving puts the magnifier away', () => {
    const onPick = vi.fn()
    const { canvas } = show({ kind: 'some', tickers: ['T0', 'T1', 'T2'] }, { onPick })
    const before = spot('T0')!
    fireEvent.pointerDown(canvas, { button: 0, clientX: 700, clientY: 340 })
    fireEvent.pointerMove(canvas, { clientX: 702, clientY: 340 })
    expect(spot('T0')).toEqual(before)
    fireEvent.pointerMove(canvas, { clientX: 760, clientY: 360 })
    fireEvent.pointerUp(canvas)
    expect(onPick).not.toHaveBeenCalled()
    expect(spot('T0')!.x).toBeGreaterThan(before.x + 20)
    fireEvent.pointerDown(canvas, { button: 2, clientX: 700, clientY: 340 })
    fireEvent.pointerUp(canvas)
    fireEvent.pointerDown(canvas, { button: 0, clientX: 700, clientY: 340 })
    fireEvent.pointerCancel(canvas)
    fireEvent.pointerMove(canvas, { clientX: 700, clientY: 340 })
    fireEvent.pointerLeave(canvas)
    expect(tip()).not.toBeVisible()
  })
})

describe('moving', () => {
  test('under Reduce motion no frame is ever asked for', () => {
    const { to } = show({ kind: 'rest' })
    to({ kind: 'one', ticker: 'T1' })
    expect(queue).toHaveLength(0)
  })

  test('it eases to a list and stops there; at rest it turns, while the window is in front', () => {
    moving()
    const { to } = show({ kind: 'rest' })
    expect(frames(40)).toBe(40)
    vi.mocked(document.hasFocus).mockReturnValue(false)
    expect(frames(400)).toBeLessThan(400)
    to({ kind: 'some', tickers: ['T0', 'T1', 'T2'] })
    const start = paper.frames
    const took = frames(600)
    expect(took).toBeGreaterThan(10)
    expect(took).toBeLessThan(200)
    expect(paper.frames - start).toBeGreaterThanOrEqual(took)
    expect(words()).toEqual(expect.arrayContaining(['T0', 'T1', 'T2']))
    // Changed half way: it goes on from where it is, to the new picture.
    to(run(2, 5, 9))
    frames(5)
    to(run(3, 1, 7))
    frames(600)
    expect(words()).toEqual(['1 of 7 sections written'])
    expect(queue).toHaveLength(0)
    // Back in front: it turns again.
    to({ kind: 'rest' })
    frames(600)
    vi.mocked(document.hasFocus).mockReturnValue(true)
    act(() => void window.dispatchEvent(new Event('focus')))
    expect(frames(30)).toBe(30)
  })

  test('the magnifier opens and closes, and data runs along the lines while it is fetched', () => {
    moving()
    const { canvas, to } = show({ kind: 'rest' })
    fireEvent.pointerMove(canvas, { clientX: 720, clientY: 340 })
    frames(80)
    fireEvent.pointerMove(canvas, { clientX: 800, clientY: 420 })
    frames(80)
    expect(words().filter((w) => /^T\d/.test(w)).length).toBeGreaterThan(5)
    fireEvent.pointerLeave(canvas)
    frames(80)
    expect(words().filter((w) => /^T\d/.test(w))).toHaveLength(0)
    to(run(0, 2, 5))
    expect(frames(300)).toBe(300)
  })

  test('it takes the look’s new colours, and stops for good when the page goes', async () => {
    moving()
    const { unmount } = show({ kind: 'rest' })
    vi.mocked(document.hasFocus).mockReturnValue(false)
    frames(400)
    const before = paper.frames
    document.documentElement.setAttribute('data-shade', 'light')
    await waitFor(() => expect(paper.frames).toBeGreaterThan(before))
    document.documentElement.removeAttribute('data-shade')
    unmount()
    expect(queue).toHaveLength(0)
  })
})

describe('on the New report page', () => {
  const field = () => screen.getByRole('combobox', { name: 'Look up a company' })
  const starts = () => screen.findByRole('group', { name: 'Or start from' })

  test('it is drawn as tall as the page, and shows the row pointed at', async () => {
    const { user } = await renderApp()
    const rows = within(await starts())
    expect((document.querySelector('.globe canvas') as HTMLElement).style.height).toBe(`${H}px`)
    await waitFor(() => expect(words()).toContain('2 of 8 have a report'))
    await user.hover(rows.getByRole('button', { name: /Your watchlist/ }))
    expect(words()).toEqual(expect.arrayContaining(['NVDA', 'JPM', '2 of 8 companies']))
    expect(rows.getByText(/NVDA, JPM and 2 more\./)).toBeInTheDocument()
    await user.hover(rows.getByRole('button', { name: 'One sector' }))
    expect(rows.getByText(/Pick one of/)).toBeInTheDocument()
    await user.unhover(await starts())
    expect(words()).toContain('2 of 8 have a report')
  })

  test('a company pressed on it goes in the box, and in the sectors a press picks the sector', async () => {
    const { user } = await renderApp()
    await starts()
    const canvas = document.querySelector('.globe canvas') as HTMLElement
    const press = (said: string) => {
      const at = spot(said)!
      fireEvent.pointerDown(canvas, { button: 0, clientX: at.x, clientY: at.y })
      fireEvent.pointerUp(canvas)
    }
    await user.hover(within(await starts()).getByRole('button', { name: /Your watchlist/ }))
    press('NVDA')
    expect(bridge.planLine).toHaveBeenLastCalledWith(['NVDA'], expect.objectContaining({ group: undefined }))
    await screen.findByRole('button', { name: 'Write 1 report' })
    expect(field()).toHaveFocus()
    expect(words()).toContain('NVDA')
    await user.click(screen.getByRole('button', { name: 'Clear' }))
    await user.click(within(await starts()).getByRole('button', { name: 'One sector' }))
    await user.hover(screen.getByRole('button', { name: /^Energy/ }))
    press('XOM')
    expect(bridge.planLine).toHaveBeenLastCalledWith([], expect.objectContaining({ group: 'sector', sector: 'Energy' }))
  })

  test('the lists by keyboard: down from the field, into the sectors, and back', async () => {
    const { user } = await renderApp()
    const rows = within(await starts()).getAllByRole('button')
    expect(field()).toHaveFocus()
    await user.keyboard('{ArrowDown}')
    expect(rows[0]).toHaveFocus()
    await user.keyboard('{ArrowUp}')
    expect(field()).toHaveFocus()
    await user.keyboard('{ArrowDown}'.repeat(rows.length + 2))
    expect(rows.at(-1)).toHaveFocus()
    expect(rows.at(-1)).toHaveAccessibleName('One sector')
    await user.keyboard('{Enter}')
    const sectors = within(screen.getByRole('group', { name: 'Sectors' }))
    expect(sectors.getByRole('button', { name: /^Energy/ })).toHaveFocus()
    expect(words()).toContain('2 of 8 companies')
    await user.keyboard('{Escape}')
    expect(within(await starts()).getByRole('button', { name: 'One sector' })).toHaveFocus()
    await user.keyboard('{Enter}')
    await user.click(screen.getByRole('button', { name: 'All lists' }))
    await user.keyboard('{Escape}')
    expect(field()).toHaveFocus()
    // A letter goes on in the field.
    await user.keyboard('{ArrowDown}n')
    expect(field()).toHaveFocus()
    expect(field()).toHaveValue('n')
  })

  test('Return adds a company, and Return again writes its report; a longer list waits for its button', async () => {
    const { user } = await renderApp()
    await user.type(field(), 'nv')
    await screen.findByRole('option', { name: /NVDA/ })
    expect(words()).toContain('NVDA')
    await user.keyboard('{Enter}')
    await screen.findByRole('button', { name: 'Write 1 report' })
    expect(bridge.runReport).not.toHaveBeenCalled()
    await user.type(field(), 'MSFT,')
    await screen.findByRole('button', { name: 'Write 2 reports' })
    await user.keyboard('{Enter}')
    expect(bridge.addToLine).not.toHaveBeenCalled()
    expect(bridge.runReport).not.toHaveBeenCalled()
    expect(screen.getByRole('button', { name: 'Write 2 reports' })).toBeEnabled()
    await user.keyboard('{Backspace}')
    await screen.findByRole('button', { name: 'Write 1 report' })
    await user.keyboard('{Enter}')
    await waitFor(() => expect(bridge.runReport).toHaveBeenCalledWith('NVDA'))
  })

  test('a group being checked shows as the whole group; a failed look-up and no match say so', async () => {
    bridge.planLine.mockImplementationOnce(() => new Promise(() => undefined))
    const { user } = await renderApp()
    await user.click(within(await starts()).getByRole('button', { name: /Your watchlist/ }))
    expect(words()).toContain('2 of 8 companies')
    await user.click(screen.getByRole('button', { name: 'Clear' }))
    bridge.searchCompanies.mockResolvedValue(ok([]))
    await user.type(field(), 'zz')
    await waitFor(() => expect(words()).toContain('No match'))
    bridge.searchCompanies.mockResolvedValue(fail('Offline'))
    await user.type(field(), 'y')
    await waitFor(() => expect(words()).toContain('2 of 8 have a report'))
  })

  test('the lists stay away until the engine answers', async () => {
    bridge.lineGroups.mockResolvedValue(fail('no'))
    await renderApp()
    expect(screen.queryByRole('group', { name: 'Or start from' })).toBeNull()
    expect(field()).toHaveFocus()
  })

  test('Type a ticker in the sidebar opens the look-up box on this page too, and a company without a report is written', async () => {
    bridge.planLine.mockResolvedValue(ok({ items: [lineItem('NVDA')], skipped: [], line: line() }))
    const { user } = await renderApp()
    await user.click(screen.getByRole('button', { name: /Type a ticker/ }))
    const box = within(screen.getByRole('dialog', { name: 'Look up a company' }))
    expect(box.getByRole('combobox')).toHaveFocus()
    await user.keyboard('nv')
    await box.findByRole('button', { name: /NVDA/ })
    await user.keyboard('{Enter}')
    await waitFor(() => expect(bridge.runReport).toHaveBeenCalledWith('NVDA'))
  })
})
