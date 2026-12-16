// The profile row at the sidebar's foot: its name and picture, its menu, and the sheet that sets them.

import { screen, waitFor, within } from '@testing-library/react'
import { beforeEach, describe, expect, test } from 'vitest'

import { renderApp, win } from '../test/app'
import { bridge } from '../test/bridge'
import { cleanProfileName, initials, loadProfile, PICTURE_DEFAULT, PROFILE_NAME_MAX, reloadProfile } from './me'

beforeEach(() => reloadProfile())

const row = () => document.querySelector('.me4') as HTMLButtonElement
const openMenu = async (user: Awaited<ReturnType<typeof renderApp>>['user']) => {
  await user.click(row())
  return within(await screen.findByRole('menu', { name: 'Profile' }))
}
const openSheet = async (user: Awaited<ReturnType<typeof renderApp>>['user']) => {
  await user.click((await openMenu(user)).getByRole('menuitem', { name: 'Profile picture…' }))
  return within(await screen.findByRole('dialog', { name: 'Profile picture' }))
}

describe('the row', () => {
  test('shows the Mac account’s first name until one is typed, and the Aurora picture', async () => {
    await renderApp()
    await waitFor(() => expect(row()).toHaveTextContent('Ada'))
    expect(row()).not.toHaveTextContent('Lovelace')
    expect(row().querySelector(`.av-${PICTURE_DEFAULT}`)).toHaveTextContent('A')
  })

  test('says “You” when the Mac gives no name', async () => {
    bridge.macName.mockResolvedValue('')
    await renderApp()
    await waitFor(() => expect(bridge.macName).toHaveBeenCalled())
    expect(row()).toHaveTextContent('You')
  })

  test('its menu opens Settings, the shortcuts and help', async () => {
    const { user } = await renderApp()
    const items = (await openMenu(user)).getAllByRole('menuitem').map((b) => b.textContent)
    expect(items).toEqual(['Profile picture…', 'Settings⌘,', 'Keyboard shortcuts', 'Help', 'About Tearsheet'])
    expect(row()).toHaveAttribute('aria-expanded', 'true')
    await user.click(screen.getByRole('menuitem', { name: 'Help' }))
    await waitFor(() => expect(win()).toHaveClass('on-settings'))
    expect(await screen.findByRole('heading', { level: 2, name: 'About and help' })).toBeInTheDocument()
  })
})

describe('the sheet', () => {
  test('ten pictures; a pick shows in the sidebar at once and is kept', async () => {
    const { user } = await renderApp()
    const sheet = await openSheet(user)
    const cards = sheet.getAllByRole('radio')
    expect(cards).toHaveLength(10)
    expect(cards[PICTURE_DEFAULT - 1]).toHaveFocus()
    expect(cards[PICTURE_DEFAULT - 1]).toHaveAttribute('aria-checked', 'true')
    await user.click(cards[7])
    expect(row().querySelector('.av-8')).toBeInTheDocument()
    await user.keyboard('{ArrowRight}{ArrowRight}')
    // The monogram key shows two letters.
    expect(row().querySelector('.av-10')).toHaveTextContent('AL')
    expect(cards[9]).toHaveFocus()
    await user.click(sheet.getByRole('button', { name: 'Done' }))
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Profile picture' })).toBeNull())
    expect(loadProfile().picture).toBe(10)
  })

  test('a typed name replaces the Mac’s, and an empty one gives it back', async () => {
    const { user } = await renderApp()
    const sheet = await openSheet(user)
    const name = sheet.getByRole('textbox', { name: 'Name' })
    await user.type(name, 'Grace Hopper')
    expect(row()).toHaveTextContent('Grace Hopper')
    expect(loadProfile().name).toBe('Grace Hopper')
    await user.clear(name)
    expect(row()).toHaveTextContent('Ada')
    expect(localStorage.getItem('profile.name')).toBeNull()
    await user.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Profile picture' })).toBeNull())
  })
})

describe('what is kept', () => {
  test('odd storage falls back, and names are plain text', () => {
    localStorage.setItem('profile.picture', '99')
    localStorage.setItem('profile.name', 'A\u202eB\n')
    expect(loadProfile()).toEqual({ name: 'AB', picture: PICTURE_DEFAULT })
    expect(cleanProfileName('x'.repeat(200))).toHaveLength(PROFILE_NAME_MAX)
  })

  test('the letters on the picture', () => {
    expect([initials('ada lovelace'), initials('ada lovelace', true), initials('Cher', true), initials('  ')]).toEqual(['A', 'AL', 'C', 'T'])
  })
})
