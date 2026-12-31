// The Ask box on its own: the Skills menu by keyboard and pointer, and choosing companies.

import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createRef } from 'react'
import { describe, expect, test, vi } from 'vitest'

import type { AskSkill } from '../../shared/protocol'
import { bridge } from '../test/bridge'
import { AskBox, type AskBoxProps } from './AskBox'

const SKILLS: AskSkill[] = [
  { id: 'compare', title: 'Compare', about: 'Two or more side by side', least: 2, most: 3, subject: null },
  { id: 'one', title: 'One company', about: 'The basics', least: 1, most: 1, subject: null },
  { id: 'market', title: 'The market', about: 'All of it', least: 0, most: 0, subject: null }
]

const show = (over: Partial<AskBoxProps> = {}) => {
  const props: AskBoxProps = { draft: { current: { text: '', mode: 'fast', skill: null, picked: [] } }, skills: SKILLS, answering: false, field: createRef<HTMLTextAreaElement>() as AskBoxProps['field'], onAsk: vi.fn(), onStop: vi.fn(), onSay: vi.fn(), onMode: vi.fn(), ...over }
  render(<AskBox {...props} />)
  return { ...props, user: userEvent.setup() }
}
const items = () => screen.getAllByRole('menuitem')

describe('the Skills menu', () => {
  test('the arrow keys, Home and End move through it, and Esc or a click elsewhere closes it', async () => {
    const { user } = show()
    const button = screen.getByRole('button', { name: 'Skills' })
    await user.click(button)
    expect(items()[0]).toHaveFocus()
    await user.keyboard('{ArrowUp}')
    expect(items()[2]).toHaveFocus()
    await user.keyboard('{ArrowDown}{ArrowDown}')
    expect(items()[1]).toHaveFocus()
    await user.keyboard('{End}{Home}')
    expect(items()[0]).toHaveFocus()
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('menu')).toBeNull()
    expect(button).toHaveFocus()
    await user.click(button)
    fireEvent.pointerDown(items()[1])
    expect(screen.getByRole('menu')).toBeInTheDocument()
    fireEvent.pointerDown(document.body)
    expect(screen.queryByRole('menu')).toBeNull()
  })

  test('one that needs no company puts the cursor in the question, and Cancel takes it off', async () => {
    const { user, onAsk } = show()
    await user.click(screen.getByRole('button', { name: 'Skills' }))
    await user.click(screen.getByRole('menuitem', { name: /The market/ }))
    const field = screen.getByLabelText('Your question')
    expect(field).toHaveFocus()
    expect(field).toHaveAttribute('placeholder', 'Press Return to ask')
    await user.keyboard('{Enter}')
    expect(onAsk).toHaveBeenCalledWith({ question: '', mode: 'fast', skill: 'market', ciks: [] }, 'The market')
    await user.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(field).toHaveAttribute('placeholder', 'Ask a question')
  })
})

describe('choosing companies', () => {
  test('typed, picked by Return or a click, taken out by ⌫ or their chip, and asked with', async () => {
    const { user, onAsk, onSay } = show()
    await user.click(screen.getByRole('button', { name: 'Skills' }))
    await user.click(screen.getByRole('menuitem', { name: /Compare/ }))
    const input = screen.getByLabelText('Add a company')
    expect(input).toHaveFocus()
    await user.type(input, 'AAPL')
    const found = () => screen.findByRole('group', { name: 'Companies found' })
    await found()
    await user.keyboard('{Enter}')
    expect(screen.getByRole('button', { name: 'Take out AAPL' })).toBeInTheDocument()
    // One is too few to compare.
    await user.keyboard('{Enter}')
    expect(screen.getByLabelText('Your question')).toHaveFocus()
    await user.keyboard('{Enter}')
    expect(onSay).toHaveBeenLastCalledWith('Choose at least 2 companies.')
    await user.type(screen.getByLabelText('Add a company'), 'MSFT')
    await user.click(within(await found()).getAllByRole('button')[0])
    await user.keyboard('{Backspace}')
    expect(screen.queryByRole('button', { name: 'Take out MSFT' })).toBeNull()
    await user.click(screen.getByRole('button', { name: 'Take out AAPL' }))
    expect(screen.queryByRole('button', { name: /^Take out/ })).toBeNull()
    expect(onAsk).not.toHaveBeenCalled()
  })

  test('a search that fails finds nothing and breaks nothing', async () => {
    bridge.searchCompanies.mockRejectedValue(new Error('gone'))
    const { user, onSay } = show()
    await user.click(screen.getByRole('button', { name: 'Skills' }))
    await user.click(screen.getByRole('menuitem', { name: /One company/ }))
    await user.type(screen.getByLabelText('Add a company'), 'zz{Enter}')
    await waitFor(() => expect(bridge.searchCompanies).toHaveBeenCalled())
    expect(screen.queryByRole('group', { name: 'Companies found' })).toBeNull()
    await user.click(screen.getByRole('button', { name: 'Ask' }))
    expect(onSay).toHaveBeenLastCalledWith('Choose a company first.')
  })
})

test('while answering, Return asks nothing and the button stops it', async () => {
  const { user, onAsk, onStop, onMode } = show({ answering: true })
  await user.type(screen.getByLabelText('Your question'), 'Hello{Enter}')
  expect(onAsk).not.toHaveBeenCalled()
  await user.click(screen.getByRole('button', { name: 'Stop' }))
  expect(onStop).toHaveBeenCalled()
  await user.click(screen.getByRole('button', { name: 'In depth' }))
  expect(onMode).toHaveBeenCalledWith('depth')
})
