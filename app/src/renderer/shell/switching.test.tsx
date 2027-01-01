// Going from one report or page to another: what is on show stays until the next one can take its
// place whole. Every change to the window is looked at, so nothing in between goes unseen: no empty
// page, no "Loading…" line, and never one report's name over another's page.

import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, test } from 'vitest'

import { setMotionLevel } from '../motion'
import { answer, chat, line, message } from '../test/ask'
import { openReport, renderApp } from '../test/app'
import { bridge, ok, report } from '../test/bridge'

type User = Awaited<ReturnType<typeof renderApp>>['user']

const side = () => within(screen.getByRole('complementary', { name: 'Sidebar' }))
const main = () => document.querySelector('main:not(.coming)') as HTMLElement
const title = () => document.querySelector('.top h1')?.firstChild?.textContent ?? ''
// The report whose page can be seen: the last frame that isn't waiting.
const body = () => {
  const frame = [...main().querySelectorAll<HTMLIFrameElement>('iframe.report-frame.on')].filter((f) => !f.classList.contains('wait')).at(-1)
  return /<h1>(\w+)/.exec(frame?.srcdoc ?? '')?.[1] ?? 'nothing'
}
const note = () => main().querySelector('.rmove')?.textContent ?? 'nothing'

// What `see` gives after every change to the window while `act` runs, each different one once.
async function watched(see: () => string, run: () => Promise<unknown>): Promise<string[]> {
  const seen = [see()]
  const watch = new MutationObserver(() => {
    const now = see()
    if (now !== seen.at(-1)) seen.push(now)
  })
  watch.observe(document.body, { subtree: true, childList: true, attributes: true, characterData: true })
  await run()
  await act(() => new Promise((r) => setTimeout(r, 30)))
  watch.disconnect()
  return seen
}

const load = () => document.querySelectorAll('iframe.report-frame').forEach((f) => fireEvent.load(f))

beforeEach(() => {
  // A window that draws pictures, as the app's does: the change is made, then shown.
  Object.assign(document, {
    startViewTransition: (change: () => void) => {
      const done = Promise.resolve().then(() => act(() => change()))
      return { ready: done, finished: done, updateCallbackDone: done, skipTransition: () => undefined }
    }
  })
  bridge.getReport.mockImplementation((async (id: string, opts: object) => {
    const r = report(id, opts)
    return ok({ ...r, bar: { ...r.bar, move_note: `${r.ticker} moved` } })
  }) as never)
  bridge.listChats.mockResolvedValue(ok({ chats: [chat('c2', 'Apple and tariffs')], running: null }))
  bridge.getChat.mockResolvedValue(ok({ ...chat('c2', 'Apple and tariffs'), messages: [message({ answer: answer({ lines: [line(1)] }) })] }))
})
afterEach(() => {
  delete (document as { startViewTransition?: unknown }).startViewTransition
  localStorage.clear()
  document.documentElement.removeAttribute('data-motion')
})

test('from one report to another and back, the name, the note and the page change together', async () => {
  const { user } = await renderApp()
  await openReport(user, 'AAPL')
  await waitFor(() => expect(document.querySelector('iframe.report-frame')).not.toBeNull())
  load()
  await waitFor(() => expect(title()).toBe('AAPL'))
  await act(() => new Promise((r) => setTimeout(r, 500)))

  const go = (ticker: string) =>
    watched(
      () => `${title()} / ${note()} / ${body()}`,
      async () => {
        await openReport(user, ticker)
        await waitFor(() => expect(document.querySelectorAll('iframe.report-frame')).toHaveLength(2))
        load()
        await waitFor(() => expect(document.querySelectorAll('iframe.report-frame')).toHaveLength(1))
      }
    )
  expect(await go('MSFT')).toEqual(['AAPL / AAPL moved / AAPL', 'MSFT / MSFT moved / MSFT'])
  expect(await go('AAPL')).toEqual(['MSFT / MSFT moved / MSFT', 'AAPL / AAPL moved / AAPL'])
})

describe('from page to page', () => {
  const row = (name: RegExp) => (user: User) => user.click(side().getByRole('button', { name }))
  const pages: [string, string, (user: User) => Promise<unknown>][] = [
    ['New report', 'home', row(/^New report/)],
    ['Ask', 'ask', row(/^Ask/)],
    ['Watchlist', 'watch', row(/^Watchlist/)],
    ['Prediction log', 'log', row(/^Prediction log/)],
    ['Settings', 'settings', row(/^Settings/)]
  ]
  const ways = pages.flatMap((from) => pages.filter((to) => to !== from).map((to) => ({ way: `${from[0]} to ${to[0]}`, from, to })))

  // The page on show, and what is wrong with it.
  const see = () => {
    const on = main()
    const waiting = on.querySelector('.loading') !== null
    return `${on.dataset.page}, ${title()}${waiting ? ', still loading' : ''}${on.textContent ? '' : ', empty'}`
  }

  test.each(ways)('$way', async ({ from: [, , goFrom], to: [name, page, goTo] }) => {
    const { user } = await renderApp()
    await goFrom(user)
    await act(() => new Promise((r) => setTimeout(r, 60)))
    const seen = await watched(see, async () => {
      await goTo(user)
      await waitFor(() => expect(main().dataset.page).toBe(page))
    })
    expect(seen).toHaveLength(2)
    expect(seen[1]).toBe(`${page}, ${name}`)
  })

  test('with Animations on Full, the page on show still stays until the next one is ready', async () => {
    const { user } = await renderApp()
    act(() => setMotionLevel('full'))
    await row(/^Prediction log/)(user)
    await act(() => new Promise((r) => setTimeout(r, 300)))
    const seen = await watched(
      () => `${see()}${main().classList.contains('leave') ? ', going' : ''}`,
      async () => {
        await row(/^Watchlist/)(user)
        await waitFor(() => expect(main().dataset.page).toBe('watch'))
      }
    )
    expect(seen).toEqual(['log, Prediction log', 'watch, Watchlist'])
  })

  test('to a report', async () => {
    const { user } = await renderApp()
    await row(/^Prediction log/)(user)
    await act(() => new Promise((r) => setTimeout(r, 60)))
    const seen = await watched(
      () => `${main().dataset.page}, ${title()}, ${body()}`,
      async () => {
        await openReport(user, 'AAPL')
        await waitFor(() => expect(document.querySelector('iframe.report-frame')).not.toBeNull())
        load()
        await waitFor(() => expect(body()).toBe('AAPL'))
      }
    )
    expect(seen).toEqual(['log, Prediction log, nothing', 'report, AAPL, AAPL'])
  })

  test('from a new chat to a saved one', async () => {
    const { user } = await renderApp()
    await row(/^Ask/)(user)
    await act(() => new Promise((r) => setTimeout(r, 60)))
    const seen = await watched(
      () => `${title()}, ${main().querySelector('.ahello') ? 'new chat' : main().querySelector('.aans') ? 'answer' : 'nothing'}`,
      async () => {
        await user.click(await side().findByRole('button', { name: /^Apple and tariffs/ }))
        await waitFor(() => expect(main().querySelector('.aans')).not.toBeNull())
      }
    )
    expect(seen).toEqual(['Ask, new chat', 'Apple and tariffs, answer'])
  })
})
