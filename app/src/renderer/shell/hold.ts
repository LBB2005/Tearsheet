// One thing takes another's place in one picture. A page being opened is put together out of
// sight while the one on show stays, and is shown once it has something to show; then the page,
// its toolbar and its title change at the same moment, with a short cross-fade from one whole
// picture to the other (the window's own view transition; styles.css). Nothing in between is ever
// seen: no empty page, and no title over another page's contents.

import { flushSync } from 'react-dom'

import { reduced } from '../motion'

// How long a page is waited for before it is shown as it is, with its own "Loading…" line. A
// report is waited for longer: until then the page on show is better than an empty one.
const WAIT_MS = 400
const REPORT_WAIT_MS = 4000

// Whether there are pictures to go by. A test's window draws nothing, so nothing waits there.
export const draws = (): boolean => typeof document.startViewTransition === 'function'

// Makes a change that is ready to be seen, as one picture.
export function swap(change: () => void): void {
  if (!draws() || reduced() || document.hidden) return flushSync(change)
  const going = document.startViewTransition(() => flushSync(change))
  // Another change came while this one faded: it is simply there.
  going.ready.catch(() => undefined)
}

// What still has something to come: its own loading line, or a part marked `data-wait`.
const WAITING = '.loading, [data-wait]'

// Calls `then` once a page (in the document, out of sight) has what it shows. Gives the way to
// stop waiting.
export function whenSettled(page: HTMLElement, report: boolean, then: () => void): () => void {
  let over = false
  const end = () => {
    over = true
    watch.disconnect()
    window.clearTimeout(cap)
  }
  const look = () => {
    if (over || page.matches('[data-wait]') || page.querySelector(WAITING)) return
    end()
    then()
  }
  const watch = new MutationObserver(look)
  watch.observe(page, { subtree: true, childList: true, attributes: true, attributeFilter: ['class', 'data-wait'] })
  const cap = window.setTimeout(() => {
    if (over) return
    end()
    then()
  }, report ? REPORT_WAIT_MS : WAIT_MS)
  // Not while React is still putting the page in.
  queueMicrotask(look)
  return end
}
