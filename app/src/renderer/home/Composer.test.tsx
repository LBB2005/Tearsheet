// The big box on the New report page and its plan, on their own (home/Composer.tsx): companies in
// and out of it, when to run, and the keys. pages/Home.test.tsx, Line.test.tsx and BigLine.test.tsx
// cover it in the app.

import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, test, vi } from 'vitest'

import type { LineState } from '../../shared/protocol'
import { bridge, line, lineItem, linePlan, ok } from '../test/bridge'
import { Composer, type ComposerProps } from './Composer'

const field = () => screen.getByRole('combobox', { name: 'Look up a company' })
const chips = () => {
  const list = screen.queryByRole('list', { name: 'Companies to write' })
  return list ? within(list).getAllByRole('listitem').map((li) => li.querySelector('b')?.textContent) : []
}
const when = () => within(screen.getByRole('radiogroup', { name: 'When to run' }))
const button = (name: string | RegExp) => screen.getByRole('button', { name })

// Midday, so Tonight is today, with a usage reset two hours off when `resets` is set.
function open(over: Partial<ComposerProps> = {}, resets = false) {
  vi.useFakeTimers({ shouldAdvanceTime: true, now: new Date(2026, 11, 15, 12, 0) })
  const at = new Date(2026, 11, 15, 14, 2).toISOString()
  const now: LineState = line(resets ? { usage_resets_at: at } : {})
  bridge.planLine.mockImplementation(async (queries: string[]) => ok({ ...linePlan(queries), line: now }))
  const onStart = vi.fn(async (): Promise<string | null> => null)
  const onStartLine = vi.fn(async (): Promise<string | null> => null)
  const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
  render(<Composer line={now} busy={false} starts="groups" onStart={onStart} onStartLine={onStartLine} {...over} />)
  return { user, onStart, onStartLine, at }
}

afterEach(() => {
  vi.useRealTimers()
})

describe('companies in the box', () => {
  test('come out with ×, or Delete in the empty field, and the last one puts the plan away', async () => {
    const { user } = open()
    await user.type(field(), 'nvda, msft, aapl,')
    await waitFor(() => expect(chips()).toEqual(['NVDA', 'MSFT', 'AAPL']))
    await user.click(button('Remove MSFT'))
    expect(chips()).toEqual(['NVDA', 'AAPL'])
    expect(button('Write 2 reports')).toBeInTheDocument()
    await user.click(field())
    await user.keyboard('{Backspace}')
    expect(chips()).toEqual(['NVDA'])
    await user.keyboard('{Backspace}')
    expect(screen.queryByRole('group', { name: 'The plan' })).toBeNull()
    expect(await screen.findByRole('group', { name: 'Or start from' })).toBeInTheDocument()
  })

  test('taken out and typed again, a company is back', async () => {
    const { user } = open()
    await user.type(field(), 'nvda, msft,')
    await waitFor(() => expect(chips()).toEqual(['NVDA', 'MSFT']))
    await user.click(button('Remove NVDA'))
    await user.type(field(), 'nvda,')
    await waitFor(() => expect([...chips()].sort()).toEqual(['MSFT', 'NVDA']))
  })

  test('Esc clears what is typed, then the box', async () => {
    const { user } = open()
    await user.type(field(), 'nvda, ms')
    await user.keyboard('{Escape}')
    expect(field()).toHaveValue('')
    await waitFor(() => expect(chips()).toEqual(['NVDA']))
    await user.keyboard('{Escape}')
    expect(chips()).toEqual([])
  })

  test('cleared while one is checked, its answer is dropped', async () => {
    const { user } = open()
    let answer: (v: unknown) => void = () => undefined
    bridge.planLine.mockReturnValueOnce(new Promise((resolve) => (answer = resolve)) as never)
    await user.type(field(), 'nvda,')
    expect(chips()).toEqual(['nvda'])
    await user.click(button('Clear'))
    await act(async () => answer(ok(linePlan(['nvda']))))
    expect(chips()).toEqual([])
    expect(screen.queryByRole('group', { name: 'The plan' })).toBeNull()
  })
})

describe('when to run', () => {
  test('is now, tonight at 11:00 pm or when usage resets, with the finish time for each', async () => {
    const { user, onStart, onStartLine, at } = open({}, true)
    await user.type(field(), 'nvda,')
    await screen.findByRole('button', { name: 'Write 1 report' })
    expect(when().getAllByRole('radio').map((r) => r.textContent)).toEqual(['Start now', 'Tonight', 'When usage resets'])
    expect(when().getByRole('radio', { name: 'Start now' })).toBeChecked()
    expect(screen.getByText(/^Starts now, done about 12:\d\d pm\.$/)).toBeInTheDocument()
    await user.click(when().getByRole('radio', { name: 'When usage resets' }))
    expect(screen.getByText(/^Starts at 2:02 pm, done about 2:\d\d pm\.$/)).toBeInTheDocument()
    await user.click(button('Schedule 1 report'))
    // Even one report goes by the line when it is set for later, as the line holds it.
    expect(onStart).not.toHaveBeenCalled()
    expect(onStartLine).toHaveBeenCalledWith([{ tickers: ['NVDA'], existing: 'update' }], at)
    expect(chips()).toEqual([])
  })

  test('the arrow keys move between the choices, past one that can’t be picked', async () => {
    const { user } = open()
    await user.type(field(), 'nvda,')
    await screen.findByRole('button', { name: 'Write 1 report' })
    const resets = when().getByRole('radio', { name: 'When usage resets' })
    expect(resets).toBeDisabled()
    expect(screen.getByText(/Your usage reset time isn’t known until a report has run\.$/)).toBeInTheDocument()
    when().getByRole('radio', { name: 'Start now' }).focus()
    await user.keyboard('{ArrowRight}')
    expect(when().getByRole('radio', { name: 'Tonight' })).toBeChecked()
    expect(when().getByRole('radio', { name: 'Tonight' })).toHaveFocus()
    await user.keyboard('{ArrowRight}')
    expect(when().getByRole('radio', { name: 'Start now' })).toBeChecked()
  })

  test('⌥1 to ⌥3 pick it from anywhere on the page, and leave the field’s text alone', async () => {
    const { user } = open({}, true)
    await user.keyboard('{Alt>}2{/Alt}')
    expect(screen.queryByRole('radiogroup', { name: 'When to run' })).toBeNull()
    await user.type(field(), 'nvda,')
    await screen.findByRole('button', { name: 'Write 1 report' })
    await user.keyboard('{Alt>}2{/Alt}')
    expect(when().getByRole('radio', { name: 'Tonight' })).toBeChecked()
    field().blur()
    await user.keyboard('{Alt>}3{/Alt}')
    expect(when().getByRole('radio', { name: 'When usage resets' })).toBeChecked()
    await user.keyboard('{Alt>}1{/Alt}')
    expect(when().getByRole('radio', { name: 'Start now' })).toBeChecked()
    expect(field()).toHaveValue('')
  })

  test('⌥3 does nothing when the reset isn’t known', async () => {
    const { user } = open()
    await user.type(field(), 'nvda,')
    await screen.findByRole('button', { name: 'Write 1 report' })
    await user.keyboard('{Alt>}3{/Alt}')
    expect(when().getByRole('radio', { name: 'Start now' })).toBeChecked()
  })
})

describe('⌘↩', () => {
  test('starts what the plan says', async () => {
    const { user, onStartLine } = open()
    await user.type(field(), 'nvda, msft,')
    await screen.findByRole('button', { name: 'Write 2 reports' })
    await user.keyboard('{Meta>}{Enter}{/Meta}')
    expect(onStartLine).toHaveBeenCalledWith([{ tickers: ['NVDA', 'MSFT'], existing: 'update' }], null)
  })

  test('with one company still in the field, adds it and starts once it is checked', async () => {
    const { user, onStart } = open()
    let answer: (v: unknown) => void = () => undefined
    bridge.planLine.mockReturnValueOnce(new Promise((resolve) => (answer = resolve)) as never)
    await user.type(field(), 'nvda')
    await screen.findByRole('option', { name: /NVDA/ })
    await user.keyboard('{Meta>}{Enter}{/Meta}')
    expect(chips()).toEqual(['NVDA'])
    expect(onStart).not.toHaveBeenCalled()
    await act(async () => answer(ok(linePlan(['NVDA']))))
    await waitFor(() => expect(onStart).toHaveBeenCalledWith('NVDA'))
  })

  test('with several in the field, only adds them, so the plan is read first', async () => {
    const { user, onStart, onStartLine } = open()
    await user.type(field(), 'NVDA MSFT')
    await user.keyboard('{Meta>}{Enter}{/Meta}')
    await screen.findByRole('button', { name: 'Write 2 reports' })
    expect(onStart).not.toHaveBeenCalled()
    expect(onStartLine).not.toHaveBeenCalled()
  })

  test('a company that isn’t found starts nothing', async () => {
    const { user, onStart, onStartLine } = open()
    bridge.searchCompanies.mockResolvedValue(ok([]))
    await user.type(field(), 'zz')
    await user.keyboard('{Meta>}{Enter}{/Meta}')
    await waitFor(() => expect(screen.getByText('None of these can be written')).toBeInTheDocument())
    expect(onStart).not.toHaveBeenCalled()
    expect(onStartLine).not.toHaveBeenCalled()
  })

  test('does nothing with an empty box, or under a sheet', async () => {
    const { user, onStart } = open()
    await user.keyboard('{Meta>}{Enter}{/Meta}')
    expect(bridge.planLine).not.toHaveBeenCalled()
    await user.type(field(), 'nvda,')
    await screen.findByRole('button', { name: 'Write 1 report' })
    const sheet = document.createElement('div')
    sheet.setAttribute('role', 'dialog')
    sheet.innerHTML = '<button>In a sheet</button>'
    document.body.append(sheet)
    sheet.querySelector('button')!.focus()
    await user.keyboard('{Meta>}{Enter}{/Meta}')
    expect(onStart).not.toHaveBeenCalled()
    sheet.remove()
  })
})

test('one update goes by the line, which writes only what is out of date', async () => {
  const { user, onStart, onStartLine } = open()
  bridge.planLine.mockResolvedValueOnce(ok({ items: [lineItem('AAPL', { kind: 'update', sections: null, calls: 4 })], skipped: [], line: line() }))
  await user.type(field(), 'aapl,')
  await user.click(await screen.findByRole('button', { name: 'Update 1 report' }))
  expect(onStart).not.toHaveBeenCalled()
  expect(onStartLine).toHaveBeenCalledWith([{ tickers: ['AAPL'], existing: 'update' }], null)
})
