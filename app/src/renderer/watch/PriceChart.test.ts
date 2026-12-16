import { describe, expect, test } from 'vitest'

import { apart } from './PriceChart'

// The chart's price labels share one gutter: they keep their distance, stay in it, and keep the
// order of their prices.
describe('the gutter’s labels', () => {
  const at = (ys: number[], top = 10, bottom = 100) => apart(ys.map((y, i) => ({ kind: 'mid' as const, text: String(i), y })), 16, top, bottom).map((l) => l.at)

  test('labels with room stay at their price', () => {
    expect(at([20, 50, 80])).toEqual([20, 50, 80])
  })
  test('crowded labels move only as far as they must, the higher price still on top', () => {
    expect(at([52, 50])).toEqual([50, 66])
  })
  test('at the bottom they stack upwards and stay inside', () => {
    expect(at([95, 98, 99])).toEqual([68, 84, 100])
  })
  test('above the top they come down to it', () => {
    expect(at([2, 5])).toEqual([10, 26])
  })
})
