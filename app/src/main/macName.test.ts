import { expect, test, vi } from 'vitest'

import { cleanMacName } from './macName'

test('the account’s name is one line of plain text', () => {
  expect(cleanMacName('Ada Lovelace\n')).toBe('Ada Lovelace')
  expect(cleanMacName('Ada\u0007 Lovelace\nsecond line')).toBe('Ada Lovelace')
  expect(cleanMacName('x'.repeat(200))).toHaveLength(60)
  expect(cleanMacName('')).toBe('')
})

test('macOS is asked once', async () => {
  vi.resetModules()
  const { macName } = await import('./macName')
  const run = vi.fn((done: (text: string) => void) => done('Ada Lovelace\n'))
  expect(await macName(run)).toBe('Ada Lovelace')
  expect(await macName(run)).toBe('Ada Lovelace')
  expect(run).toHaveBeenCalledTimes(1)
})
