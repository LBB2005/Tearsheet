// The sidebar always says one thing about where you are: Reports or Chats, never both, and never
// the Ask row as well. Opening a report, whichever way, picks Reports; opening Ask or a chat picks
// Chats; pressing the switch only changes the list.

import { screen, waitFor, within } from '@testing-library/react'
import { beforeEach, describe, expect, test } from 'vitest'

import { answer, chat, line, message, source } from '../test/ask'
import { openReport, renderApp, win } from '../test/app'
import { bridge, menu, ok } from '../test/bridge'

type User = Awaited<ReturnType<typeof renderApp>>['user']

const side = () => within(screen.getByRole('complementary', { name: 'Sidebar' }))
const askRow = () => document.querySelector('.nav4 .row4:nth-of-type(3)') as HTMLElement
const pressed = () => within(side().getByRole('group', { name: 'What the list shows' })).getAllByRole('button').filter((b) => b.getAttribute('aria-pressed') === 'true').map((b) => b.textContent)
// What is picked: the switch, and the Ask row if it is lit.
const picked = () => [...pressed(), ...(askRow().matches('.on') ? ['the Ask row'] : [])]
const show = (user: User, list: 'Reports' | 'Chats') => user.click(side().getByRole('button', { name: list }))
const openChat = async (user: User) => {
  await show(user, 'Chats')
  await user.click(await side().findByRole('button', { name: /^Apple and tariffs/ }))
  await screen.findByRole('textbox', { name: 'Your question' })
}

beforeEach(() => {
  bridge.listChats.mockResolvedValue(ok({ chats: [chat('c2', 'Apple and tariffs')], running: null }))
  bridge.getChat.mockResolvedValue(ok({ ...chat('c2', 'Apple and tariffs'), messages: [message({ answer: answer({ lines: [line(1, { sources: ['s1'] })], sources: [source({ report_id: 'r-aapl-2' })] }) })] }))
})

describe('opening a report picks Reports', () => {
  const routes: [string, (user: User) => Promise<unknown>][] = [
    [
      'the sidebar',
      async (user) => {
        await openChat(user)
        await show(user, 'Reports')
        await openReport(user, 'AAPL')
      }
    ],
    [
      'Type a ticker',
      async (user) => {
        await openChat(user)
        await user.click(side().getByRole('button', { name: /^Type a ticker/ }))
        await user.type(await screen.findByRole('combobox'), 'aapl')
        await screen.findByRole('option', { name: /AAPL/ })
        await user.keyboard('{Enter}')
      }
    ],
    [
      'a link in a chat',
      async (user) => {
        await openChat(user)
        await waitFor(() => expect(document.querySelector('.achip')).not.toBeNull())
        await user.click(document.querySelector('.achip') as HTMLElement)
        await user.click(screen.getByRole('button', { name: 'Open the report' }))
      }
    ],
    [
      'Watchlist',
      async (user) => {
        await openChat(user)
        await user.click(side().getByRole('button', { name: /Watchlist/ }))
        await user.click((await screen.findAllByRole('button', { name: /^AMD/ }))[0])
        await user.click(await screen.findByRole('button', { name: 'Open report' }))
      }
    ],
    [
      'Prediction log',
      async (user) => {
        await openChat(user)
        await user.click(side().getByRole('button', { name: /Prediction log/ }))
        await user.click((await screen.findAllByRole('button', { name: /^Open the .* report$/ }))[0])
      }
    ],
    [
      'Dig deeper, and back',
      async (user) => {
        await openReport(user, 'AAPL')
        await show(user, 'Chats')
        await user.click(await screen.findByRole('button', { name: 'Dig deeper' }))
        await waitFor(() => expect(win()).toHaveClass('on-dig'))
        expect(picked(), 'on Dig deeper').toEqual(['Reports'])
        expect(side().getByRole('button', { name: /^AAPL/, current: 'page' })).toBeVisible()
        await show(user, 'Chats')
        await user.click(await screen.findByRole('button', { name: /AAPL report/ }))
      }
    ],
    ['⌘]', async (user) => (await openChat(user), menu('next'))],
    ['⌘[', async (user) => (await openChat(user), menu('prev'))],
    [
      '⌘] from another report',
      async (user) => {
        await openReport(user, 'AAPL')
        await show(user, 'Chats')
        menu('next')
      }
    ],
    [
      'leaving Settings for the report',
      async (user) => {
        await openReport(user, 'AAPL')
        menu('settings')
        await show(user, 'Chats')
        menu('settings')
      }
    ]
  ]
  test.each(routes)('from %s', async (_name, route) => {
    const { user } = await renderApp()
    await route(user)
    await waitFor(() => expect(win()).toHaveClass('on-report'))
    await waitFor(() => expect(picked()).toEqual(['Reports']))
  })
})

describe('opening Ask or a chat picks Chats', () => {
  test.each<[string, (user: User) => Promise<unknown>]>([
    ['the Ask row', (user) => user.click(askRow())],
    ['⌘E', async () => menu('ask')],
    ['a chat', openChat],
    [
      'the Ask row, with Ask open and Reports showing',
      async (user) => {
        await user.click(askRow())
        await show(user, 'Reports')
        await user.click(askRow())
      }
    ],
    [
      'leaving Settings for Ask',
      async (user) => {
        await user.click(askRow())
        menu('settings')
        await show(user, 'Reports')
        menu('settings')
      }
    ]
  ])('from %s', async (_name, route) => {
    const { user } = await renderApp()
    await openReport(user, 'AAPL')
    await route(user)
    await waitFor(() => expect(win()).toHaveClass('on-ask'))
    expect(picked()).toEqual(['Chats'])
  })
})

describe('the switch', () => {
  test('only changes the list: the page stays, and the Ask row is never lit', async () => {
    const { user } = await renderApp()
    await openReport(user, 'AAPL')
    for (const list of ['Chats', 'Reports', 'Chats'] as const) {
      await show(user, list)
      expect(picked()).toEqual([list])
      expect(win()).toHaveClass('on-report')
    }
    await user.click(askRow())
    for (const list of ['Reports', 'Chats', 'Reports'] as const) {
      await show(user, list)
      expect(picked()).toEqual([list])
      expect(win()).toHaveClass('on-ask')
    }
  })

  test('on every other page, one of the two is picked', async () => {
    const { user } = await renderApp()
    for (const name of [/New report/, /Watchlist/, /Prediction log/, /Settings/]) {
      await user.click(side().getByRole('button', { name }))
      expect(picked()).toEqual(['Reports'])
    }
  })
})
