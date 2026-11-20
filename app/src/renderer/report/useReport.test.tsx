// The report page's loads (useReport): only the newest ask counts, including when the page goes
// back to the report already on show before another one has answered.

import { act, renderHook } from '@testing-library/react'
import { expect, test, vi } from 'vitest'

import { bridge, ok, report } from '../test/bridge'
import { useReport } from './useReport'

test('an answer for B that comes after going back to A leaves A on show', async () => {
  const waiting: Record<string, () => void> = {}
  bridge.getReport.mockImplementation(
    (id: string) =>
      new Promise((resolve) => {
        waiting[id] = () => resolve(ok(report(id)))
      }) as never
  )
  const { result, rerender } = renderHook((p: { reportId: string }) => useReport({ reportId: p.reportId, wide: true, active: true, notify: vi.fn() }), {
    initialProps: { reportId: 'r-aapl-2' }
  })
  await act(async () => waiting['r-aapl-2']())
  expect(result.current.report?.report_id).toBe('r-aapl-2')

  rerender({ reportId: 'r-msft-1' })
  rerender({ reportId: 'r-aapl-2' }) // back before MSFT has answered
  await act(async () => waiting['r-msft-1']())
  expect(result.current.report?.report_id).toBe('r-aapl-2')
  expect(result.current.error).toBeNull()
})
