// A number that counts to its new value (home/Count.tsx): at once under Reduce motion, and over
// about a quarter of a second otherwise, ending on the value even when no frame is drawn.

import { act, render } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'

import * as motion from '../motion'
import { Count } from './Count'

afterEach(() => {
  vi.useRealTimers()
  vi.restoreAllMocks()
})

test('shows its value at once under Reduce motion', () => {
  const { container, rerender } = render(<Count value={7208} />)
  expect(container).toHaveTextContent(/^7,208$/)
  rerender(<Count value={34} />)
  expect(container).toHaveTextContent(/^34$/)
})

test('counts up otherwise, and ends on the value', () => {
  vi.spyOn(motion, 'reduced').mockReturnValue(false)
  vi.useFakeTimers()
  const { container, rerender } = render(<Count value={1000} />)
  expect(container).toHaveTextContent(/^0$/)
  act(() => void vi.advanceTimersByTime(120))
  const mid = Number(container.textContent?.replace(/,/g, ''))
  expect(mid).toBeGreaterThan(0)
  expect(mid).toBeLessThan(1000)
  act(() => void vi.advanceTimersByTime(400))
  expect(container).toHaveTextContent(/^1,000$/)
  // No frames, as in a window that isn't drawn: it still gets there.
  vi.stubGlobal('requestAnimationFrame', () => 0)
  rerender(<Count value={12} />)
  act(() => void vi.advanceTimersByTime(400))
  expect(container).toHaveTextContent(/^12$/)
  vi.unstubAllGlobals()
})
