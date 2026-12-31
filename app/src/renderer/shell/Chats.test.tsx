// The sidebar's chats: the Reports / Chats switch, the list and its groups, the search, and the
// menu's Rename, Pin to top and Delete with Undo. The reports' own list is Sidebar.test.tsx.

import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { beforeEach, describe, expect, test, vi } from 'vitest'

import { chat } from '../test/ask'
import { renderApp } from '../test/app'
import { bridge, ok } from '../test/bridge'
import { groupChats } from './Chats'
import { UNDO_MS } from './useMarks'

const side = () => within(screen.getByRole('complementary', { name: 'Sidebar' }))
const rows = () => Array.from(document.querySelectorAll('.side4 [data-chat]')).map((b) => b.querySelector('.nm4')!.textContent)
const row = (title: string) => document.querySelector(`.side4 [data-chat][title="${title}"]`) as HTMLButtonElement

const ago = (days: number) => new Date(Date.now() - days * 864e5).toISOString()
const saved = [chat('c1', 'Best tech stocks', { updated_at: ago(0) }), chat('c2', 'Apple and tariffs', { updated_at: ago(3) }), chat('c3', 'Visa or Mastercard', { updated_at: ago(400) })]

beforeEach(() => {
  let now = saved.map((c) => ({ ...c }))
  bridge.listChats.mockImplementation(async () => ok({ chats: now.map((c) => ({ ...c })), running: null }))
  bridge.renameChat.mockImplementation(async (id, title) => {
    now = now.map((c) => (c.chat_id === id ? { ...c, title } : c))
    return ok({ ok: true })
  })
  bridge.pinChat.mockImplementation(async (id, pinned) => {
    now = now.map((c) => (c.chat_id === id ? { ...c, pinned } : c))
    return ok({ ok: true })
  })
  bridge.deleteChat.mockImplementation(async (id) => {
    now = now.filter((c) => c.chat_id !== id)
    return ok({ ok: true })
  })
})

async function showChats(opts: Parameters<typeof renderApp>[0] = {}) {
  const app = await renderApp(opts)
  await app.user.click(side().getByRole('button', { name: 'Chats' }))
  await waitFor(() => expect(rows()).toHaveLength(3))
  return app
}
const pick = async (user: Awaited<ReturnType<typeof renderApp>>['user'], title: string, item: RegExp) => {
  await user.click(side().getByRole('button', { name: `Options for ${title}` }))
  await user.click(screen.getByRole('menuitem', { name: item }))
}

describe('the switch', () => {
  test('changes the list and nothing else', async () => {
    const { user } = await showChats()
    expect(document.querySelector('.ask')).toBeNull()
    expect(side().queryByRole('button', { name: /^Sort and filter/ })).toBeNull()
    await user.click(side().getByRole('button', { name: 'Reports' }))
    expect(side().getByRole('button', { name: /^AAPL\b/ })).toBeInTheDocument()
    expect(rows()).toEqual([])
  })

  test('stays in the page as the list changes, with the cursor on it', async () => {
    const { user } = await renderApp()
    const chats = side().getByRole('button', { name: 'Chats' })
    await user.click(chats)
    await waitFor(() => expect(rows()).toHaveLength(3))
    expect(side().getByRole('button', { name: 'Chats' })).toBe(chats)
    expect(chats).toHaveFocus()
    expect(chats).toHaveAttribute('aria-pressed', 'true')
  })

  test('changing lists closes the chats’ search', async () => {
    const { user } = await showChats()
    await user.click(side().getByRole('button', { name: 'Search your chats' }))
    await user.type(side().getByRole('textbox', { name: 'Search your chats' }), 'visa')
    await user.click(side().getByRole('button', { name: 'Reports' }))
    expect(side().queryByRole('textbox')).toBeNull()
    await user.click(side().getByRole('button', { name: 'Chats' }))
    expect(rows()).toHaveLength(3)
    expect(side().queryByRole('textbox')).toBeNull()
  })

  test.each(['Reports', 'Chats'])('with %s showing, a second press on Search closes it', async (list) => {
    const { user } = await showChats()
    await user.click(side().getByRole('button', { name: list }))
    const button = side().getByRole('button', { name: `Search your ${list.toLowerCase()}` })
    await user.click(button)
    expect(side().getByRole('textbox')).toHaveFocus()
    await user.click(button)
    expect(side().queryByRole('textbox')).toBeNull()
  })

  test('with no chats, says where they will be', async () => {
    bridge.listChats.mockResolvedValue(ok({ chats: [], running: null }))
    const { user } = await renderApp()
    await user.click(side().getByRole('button', { name: 'Chats' }))
    expect(side().getByText('Your chats will show here.')).toBeInTheDocument()
    expect(side().queryByRole('button', { name: 'Search your chats' })).toBeNull()
  })
})

describe('the list', () => {
  test('groups by day last used, pinned first', () => {
    const now = new Date()
    expect(groupChats([...saved, chat('c4', 'Pinned one', { pinned: true, updated_at: ago(500) })], '', now).map((g) => [g.label, g.rows.map((c) => c.title)])).toEqual([
      ['Pinned', ['Pinned one']],
      ['Today', ['Best tech stocks']],
      ['Previous 7 days', ['Apple and tariffs']],
      ['Older', ['Visa or Mastercard']]
    ])
  })

  test('a click opens the chat; its row is raised and the page takes its name', async () => {
    const { user } = await showChats()
    await user.click(row('Apple and tariffs'))
    expect(bridge.getChat).toHaveBeenCalledWith('c2')
    expect(row('Apple and tariffs')).toHaveAttribute('aria-current', 'page')
    expect(side().getByRole('button', { name: /^Ask/ })).not.toHaveAttribute('aria-current')
    expect(document.querySelector('.top')).toHaveTextContent('Apple and tariffs')
  })

  test('the search narrows it, and says when nothing matches', async () => {
    const { user } = await showChats()
    await user.click(side().getByRole('button', { name: 'Search your chats' }))
    const field = side().getByRole('textbox', { name: 'Search your chats' })
    await user.type(field, 'visa')
    expect(rows()).toEqual(['Visa or Mastercard'])
    await user.type(field, 'zz')
    expect(side().getByText('No chats match “visazz”.')).toBeInTheDocument()
    await user.keyboard('{Escape}')
    expect(rows()).toHaveLength(3)
  })

  test('says which chat is being answered; with Reports showing, the Ask row says so', async () => {
    const { user } = await showChats()
    bridge.ask.mockResolvedValue(ok({ chat_id: 'c2', message_id: 'm9' }))
    await user.click(row('Apple and tariffs'))
    await user.type(await screen.findByRole('textbox', { name: 'Your question' }), 'More?{Enter}')
    await waitFor(() => expect(row('Apple and tariffs')).toHaveTextContent('answering…'))
    await user.click(side().getByRole('button', { name: 'Reports' }))
    expect(side().getByRole('button', { name: /^Ask/ })).toHaveTextContent('answering…')
    expect(side().getByRole('button', { name: /^Ask/ })).toHaveAttribute('aria-current', 'page')
  })
})

describe('the menu', () => {
  test('Rename types in the row: Return keeps the name, Esc does not', async () => {
    const { user } = await showChats()
    await pick(user, 'Apple and tariffs', /^Rename/)
    const field = await side().findByRole('textbox', { name: 'Chat name' })
    expect(field).toHaveFocus()
    await user.clear(field)
    await user.type(field, 'Tariffs{Enter}')
    expect(bridge.renameChat).toHaveBeenCalledWith('c2', 'Tariffs')
    await waitFor(() => expect(row('Tariffs')).toHaveFocus())
    await pick(user, 'Tariffs', /^Rename/)
    await user.type(await side().findByRole('textbox', { name: 'Chat name' }), 'x{Escape}')
    expect(bridge.renameChat).toHaveBeenCalledTimes(1)
    expect(rows()).toContain('Tariffs')
  })

  test('an emptied name is left as it was', async () => {
    const { user } = await showChats()
    await pick(user, 'Apple and tariffs', /^Rename/)
    const field = await side().findByRole('textbox', { name: 'Chat name' })
    await user.clear(field)
    await user.keyboard('{Enter}')
    expect(bridge.renameChat).not.toHaveBeenCalled()
    expect(rows()).toContain('Apple and tariffs')
  })

  test('Pin to top, and Unpin', async () => {
    const { user } = await showChats()
    fireEvent.contextMenu(row('Visa or Mastercard'))
    await user.click(screen.getByRole('menuitem', { name: 'Pin to top' }))
    await waitFor(() => expect(rows()[0]).toBe('Visa or Mastercard'))
    expect(side().getByText('Pinned')).toBeInTheDocument()
    await pick(user, 'Visa or Mastercard', /^Unpin/)
    await waitFor(() => expect(rows()[2]).toBe('Visa or Mastercard'))
  })
})

describe('Delete', () => {
  test('hides it at once, and Undo brings it back with nothing deleted', async () => {
    const { user } = await showChats()
    await pick(user, 'Apple and tariffs', /^Delete chat/)
    expect(rows()).toEqual(['Best tech stocks', 'Visa or Mastercard'])
    await user.click(screen.getByRole('button', { name: 'Undo' }))
    expect(rows()).toHaveLength(3)
    expect(bridge.deleteChat).not.toHaveBeenCalled()
  })

  test('is done when the time to undo has passed; a second delete settles the first', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    try {
      await showChats({ advanceTimers: vi.advanceTimersByTime })
      row('Apple and tariffs').focus()
      fireEvent.keyDown(row('Apple and tariffs'), { key: 'Backspace', metaKey: true })
      expect(bridge.deleteChat).not.toHaveBeenCalled()
      fireEvent.keyDown(row('Best tech stocks'), { key: 'Backspace', metaKey: true })
      expect(bridge.deleteChat).toHaveBeenCalledWith('c2')
      await act(() => vi.advanceTimersByTimeAsync(UNDO_MS + 50))
      expect(bridge.deleteChat).toHaveBeenLastCalledWith('c1')
      expect(rows()).toEqual(['Visa or Mastercard'])
    } finally {
      vi.useRealTimers()
    }
  })

  test('the open chat gives way to a new one', async () => {
    const { user } = await showChats()
    await user.click(row('Apple and tariffs'))
    await pick(user, 'Apple and tariffs', /^Delete chat/)
    expect(await screen.findByRole('heading', { name: 'Ask about your companies' })).toBeInTheDocument()
  })
})

describe('by keyboard', () => {
  test('the arrow keys move through the rows, and the search leads into them', async () => {
    const { user } = await showChats()
    row('Best tech stocks').focus()
    await user.keyboard('{ArrowDown}')
    expect(row('Apple and tariffs')).toHaveFocus()
    await user.keyboard('{End}')
    expect(row('Visa or Mastercard')).toHaveFocus()
    await user.keyboard('{Home}')
    expect(row('Best tech stocks')).toHaveFocus()
    await user.click(side().getByRole('button', { name: 'Search your chats' }))
    const field = side().getByRole('textbox', { name: 'Search your chats' })
    await user.type(field, 'apple')
    expect(rows()).toEqual(['Apple and tariffs'])
    await user.keyboard('{ArrowDown}')
    expect(row('Apple and tariffs')).toHaveFocus()
    await user.keyboard('{ArrowUp}')
    expect(field).toHaveFocus()
    await user.click(side().getByRole('button', { name: 'Clear the search' }))
    expect(field).toHaveValue('')
    expect(rows()).toHaveLength(3)
    await user.type(field, 'visa{Enter}')
    await waitFor(() => expect(row('Visa or Mastercard')).toHaveAttribute('aria-current', 'page'))
  })

  test('a right-click or ⇧F10 opens the menu, and ⌘⌫ deletes', async () => {
    const { user } = await showChats()
    fireEvent.contextMenu(row('Apple and tariffs'))
    expect(screen.getByRole('menuitem', { name: /^Rename/ })).toBeInTheDocument()
    await user.keyboard('{Escape}')
    row('Best tech stocks').focus()
    fireEvent.keyDown(row('Best tech stocks'), { key: 'F10', shiftKey: true })
    expect(screen.getByRole('menuitem', { name: /^Delete chat/ })).toBeInTheDocument()
    await user.keyboard('{Escape}')
    row('Best tech stocks').focus()
    fireEvent.keyDown(row('Best tech stocks'), { key: 'Backspace', metaKey: true })
    await waitFor(() => expect(rows()).toEqual(['Apple and tariffs', 'Visa or Mastercard']))
  })

  test('Esc on a row closes the search', async () => {
    const { user } = await showChats()
    await user.click(side().getByRole('button', { name: 'Search your chats' }))
    await user.type(side().getByRole('textbox', { name: 'Search your chats' }), 'apple{ArrowDown}{Escape}')
    expect(side().queryByRole('textbox', { name: 'Search your chats' })).toBeNull()
  })
})

test('a refused rename puts the old name back and says why', async () => {
  const { user } = await showChats()
  bridge.renameChat.mockResolvedValueOnce({ ok: false, error: { code: 'X', message: 'That chat is gone.' } } as never)
  await pick(user, 'Apple and tariffs', /^Rename/)
  await user.type(await side().findByRole('textbox', { name: 'Chat name' }), '!{Enter}')
  expect(await screen.findByText('That chat is gone.')).toBeInTheDocument()
  await waitFor(() => expect(rows()).toContain('Apple and tariffs'))
})
