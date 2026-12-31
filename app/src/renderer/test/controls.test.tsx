// The small controls screens share, each on its own: the pop-up menu, the sliding switch, the
// button that asks first, and the flag sheet.

import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, test, vi } from 'vitest'

import { ConfirmButton } from '../home/Confirm'
import { Seg } from '../home/Seg'
import { FlagSheet } from '../overlays/FlagSheet'
import { Menu } from '../shell/Menu'

describe('the pop-up menu', () => {
  const show = () => {
    const onClose = vi.fn()
    render(
      <Menu
        label="Things"
        at={{ left: 10, top: 80 }}
        entries={[
          { kind: 'heading', label: 'A heading' },
          { kind: 'item', label: 'First', onSelect: vi.fn() },
          { kind: 'separator' },
          { kind: 'item', label: 'Last', onSelect: vi.fn() }
        ]}
        onClose={onClose}
      />
    )
    return { onClose, first: screen.getByRole('menuitem', { name: 'First' }), last: screen.getByRole('menuitem', { name: 'Last' }) }
  }

  test('has one highlight: the pointer moves it, keys take over, and leaving puts it out', async () => {
    const user = userEvent.setup()
    const { first, last } = show()
    const menu = screen.getByRole('menu', { name: 'Things' })
    expect(first).toHaveFocus()
    fireEvent.mouseOver(screen.getByText('A heading'))
    expect(menu).not.toHaveClass('pointing')
    fireEvent.mouseOver(last)
    expect(menu).toHaveClass('pointing')
    expect(last).toHaveFocus()
    await user.keyboard('{ArrowDown}')
    expect(menu).not.toHaveClass('pointing')
    expect(first).toHaveFocus()
    await user.keyboard('{ArrowUp}')
    expect(last).toHaveFocus()
    await user.keyboard('{Home}{End}')
    expect(last).toHaveFocus()
    fireEvent.mouseOver(first)
    fireEvent.mouseLeave(menu)
    expect(menu).not.toHaveClass('pointing')
  })

  test('a right-click outside closes it, as does Tab', async () => {
    const { onClose } = show()
    fireEvent.contextMenu(document.querySelector('.menu4-scrim')!)
    expect(onClose).toHaveBeenCalledTimes(1)
    await userEvent.setup().keyboard('{Tab}')
    expect(onClose).toHaveBeenCalledTimes(2)
  })
})

describe('the sliding switch', () => {
  const choices = [
    { key: 'a', label: 'A' },
    { key: 'b', label: 'B', disabled: true },
    { key: 'c', label: 'C' }
  ]

  test('the arrow keys pick, passing over a choice that can’t be, and round the ends', () => {
    const onPick = vi.fn()
    render(<Seg labelledBy="x" choices={choices} value="a" onPick={onPick} />)
    const group = screen.getByRole('radiogroup')
    fireEvent.keyDown(group, { key: 'ArrowRight' })
    expect(onPick).toHaveBeenLastCalledWith('c')
    expect(screen.getByRole('radio', { name: 'C' })).toHaveFocus()
    fireEvent.keyDown(group, { key: 'ArrowUp' })
    expect(onPick).toHaveBeenCalledTimes(2)
    fireEvent.keyDown(group, { key: 'ArrowRight', metaKey: true })
    fireEvent.keyDown(group, { key: 'x' })
    expect(onPick).toHaveBeenCalledTimes(2)
  })

  test('while a pick is being checked nothing new is picked', () => {
    const onPick = vi.fn()
    render(<Seg labelledBy="x" choices={choices} value="a" disabled onPick={onPick} />)
    fireEvent.keyDown(screen.getByRole('radiogroup'), { key: 'ArrowDown' })
    fireEvent.click(screen.getByRole('radio', { name: 'C' }))
    expect(onPick).not.toHaveBeenCalled()
  })
})

test('the button that asks first does nothing until its second press; Esc and the way back close it', async () => {
  const user = userEvent.setup()
  const onConfirm = vi.fn()
  render(<ConfirmButton label="Clear" question="Clear them all?" yes="Clear them" no="Keep them" onConfirm={onConfirm} />)
  await user.click(screen.getByRole('button', { name: 'Clear' }))
  expect(screen.getByRole('button', { name: 'Clear them' })).toHaveFocus()
  await user.keyboard('x{Escape}')
  expect(screen.getByRole('button', { name: 'Clear' })).toHaveFocus()
  await user.click(screen.getByRole('button', { name: 'Clear' }))
  await user.click(screen.getByRole('button', { name: 'Keep them' }))
  expect(onConfirm).not.toHaveBeenCalled()
  await user.click(screen.getByRole('button', { name: 'Clear' }))
  await user.click(screen.getByRole('button', { name: 'Clear them' }))
  expect(onConfirm).toHaveBeenCalledTimes(1)
})

test('a flag that wasn’t saved keeps the sheet, its note and the reason; ⌘Return tries again', async () => {
  const user = userEvent.setup()
  const onClose = vi.fn()
  const onSave = vi.fn<(note: string) => Promise<string | null>>().mockResolvedValueOnce('The engine didn’t answer.').mockResolvedValue(null)
  render(<FlagSheet claim="<b>Sales</b> rose." source={null} onSave={onSave} onClose={onClose} />)
  expect(screen.getByRole('dialog')).toHaveTextContent('<b>Sales</b> rose.')
  await user.keyboard('Wrong year')
  await user.keyboard('{Meta>}{Enter}{/Meta}')
  expect(await screen.findByText(/The engine didn’t answer\./)).toBeInTheDocument()
  expect(screen.getByRole('textbox')).toHaveValue('Wrong year')
  expect(onClose).not.toHaveBeenCalled()
  await user.keyboard('{Meta>}{Enter}{/Meta}')
  expect(onSave).toHaveBeenLastCalledWith('Wrong year')
  await waitFor(() => expect(onClose).toHaveBeenCalled())
})
