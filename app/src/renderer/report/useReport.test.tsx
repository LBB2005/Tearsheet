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

test("the menu's other reports come from the company's own list, so an old version shows past the sidebar's cap", async () => {
  const old = { report_id: 'r-aapl-0', run_id: 'run-a0', cik: 320193, ticker: 'AAPL', name: 'Apple Inc.', created_at: '2025-01-02T14:00:00Z', rating: 'Hold', narrative_complete: true, kept_because: null }
  bridge.getReport.mockImplementation((async (id: string) => ok(report(id))) as never)
  const own = bridge.listReports.getMockImplementation()!
  bridge.listReports.mockImplementation(async (limit?: number, hidden?: boolean, cik?: number) => {
    const r = await own(limit, hidden, cik)
    return cik === undefined ? r : ok([...(r.result ?? []), old])
  })
  const { result } = renderHook(() => useReport({ reportId: 'r-aapl-2', wide: true, active: true, notify: vi.fn() }))
  await vi.waitFor(() => expect(result.current.others.map((r) => r.report_id)).toEqual(['r-aapl-1', 'r-aapl-0']))
  expect(bridge.listReports).toHaveBeenCalledWith(undefined, false, 320193)
})

test('a report opened before the source of analyst ratings was changed loads again on the way back from Settings', async () => {
  bridge.getReport.mockImplementation((async (id: string) => ok(report(id))) as never)
  type Props = { active: boolean; analysts: 'off' | 'helper' }
  const { result, rerender } = renderHook((p: Props) => useReport({ reportId: 'r-aapl-2', wide: true, notify: vi.fn(), ...p }), {
    initialProps: { active: true, analysts: 'off' } as Props
  })
  await vi.waitFor(() => expect(result.current.report).not.toBeNull())
  const first = result.current.textKey

  rerender({ active: false, analysts: 'off' }) // to Settings and back, with nothing changed
  rerender({ active: true, analysts: 'off' })
  expect(bridge.getReport).toHaveBeenCalledTimes(1)

  rerender({ active: false, analysts: 'off' })
  rerender({ active: false, analysts: 'helper' }) // the choice is saved in Settings
  expect(bridge.getReport).toHaveBeenCalledTimes(1)
  rerender({ active: true, analysts: 'helper' })
  await vi.waitFor(() => expect(result.current.textKey).not.toBe(first))
  expect(bridge.getReport).toHaveBeenCalledTimes(2)
})
