// Runs before every test file. The logic tests run in Node and need none of it; the screen tests
// (.test.tsx, in jsdom) get a pretend screen, a fresh fake bridge and empty storage before each
// test, and the screen is taken down after it.

// The DOM matchers (toHaveClass, toBeInTheDocument…) for expect.
import '@testing-library/jest-dom/vitest'

import { afterEach, beforeEach, expect, vi } from 'vitest'

// The renderer's tests run on one day. The app leaves the year off a date from this year, and the
// tests' made-up data is from 2026: on the real clock they all failed at New Year. The day stands
// still, so the main process's tests, which time things, keep the real clock.
if (expect.getState().testPath?.includes('/src/renderer/')) {
  const today = new Date(2026, 11, 31, 12)
  vi.setSystemTime(today)
  beforeEach(() => void vi.setSystemTime(today))
}

if (typeof window !== 'undefined') {
  const { cleanup } = await import('@testing-library/react')
  const { installScreen, resetScreen } = await import('./screen')
  const { installBridge } = await import('./bridge')
  installScreen()
  beforeEach(() => {
    resetScreen()
    localStorage.clear()
    document.documentElement.removeAttribute('data-motion')
    document.documentElement.style.removeProperty('--sw')
    installBridge()
  })
  afterEach(() => cleanup())
}
