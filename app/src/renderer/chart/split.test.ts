import { describe, expect, it } from 'vitest'

import { CHART_MIN, DIV, fitsBeside, halfSplit, snapWidth, splitWidth, TEXT_MIN } from './split'

// A 1,280 px window with the 232 px sidebar shown.
const AVAIL = 1280 - 232

describe('snapWidth', () => {
  it('snaps to half within the band around it', () => {
    for (const raw of [524 - 10, 524, 524 + 10]) expect(snapWidth(raw, AVAIL)).toEqual({ width: 524, mode: 'half', label: 'Half' })
  })

  it('follows the drag between the snaps', () => {
    expect(snapWidth(600, AVAIL)).toEqual({ width: 600, mode: 'free', label: null })
  })

  it('stops at the report’s limit and asks to drag further for full', () => {
    expect(snapWidth(AVAIL - TEXT_MIN - DIV + 10, AVAIL)).toMatchObject({ width: AVAIL - TEXT_MIN - DIV, label: 'Drag further for full' })
  })

  it('goes to full past the limit by more than the overshoot', () => {
    expect(snapWidth(AVAIL - TEXT_MIN - DIV + 31 + 1, AVAIL)).toMatchObject({ mode: 'full', width: 1048 })
    expect(snapWidth(AVAIL - TEXT_MIN - DIV + 31 + 1, AVAIL).label).toBe('Full')
  })

  it('never goes narrower than the chart’s limit', () => {
    expect(snapWidth(200, AVAIL)).toEqual({ width: CHART_MIN, mode: 'min', label: 'Narrowest' })
  })

  it('gives the whole width when the window is too narrow for both', () => {
    expect(snapWidth(500, 650)).toEqual({ width: 650, mode: 'full', label: 'Full' })
  })

  it('is never negative and never wider than the space', () => {
    expect(snapWidth(-50, AVAIL).width).toBe(CHART_MIN)
    expect(snapWidth(5000, AVAIL).width).toBe(AVAIL)
    expect(snapWidth(-50, 0).width).toBe(0)
  })
})

describe('halfSplit', () => {
  it('opens the chart at half the space, the report keeping its least', () => {
    expect(halfSplit(1200)).toEqual({ mode: 'half', width: 600 })
    expect(halfSplit(740)).toEqual({ mode: 'half', width: 740 - TEXT_MIN - DIV })
  })

  it('gives the whole width when the window is too narrow for both', () => {
    expect(halfSplit(700)).toEqual({ mode: 'full', width: 700 })
  })

  it('keeps both at the sizes the design gives them: the chart 340, the report 380', () => {
    expect([CHART_MIN, TEXT_MIN]).toEqual([340, 380])
  })
})

describe('splitWidth', () => {
  it('keeps half and full as the space changes', () => {
    expect(splitWidth({ mode: 'half', width: 524 }, 1280)).toBe(640)
    expect(splitWidth({ mode: 'full', width: 1048 }, 1280)).toBe(1280)
  })

  it('keeps a dragged width inside both limits as the space changes', () => {
    expect(splitWidth({ mode: 'free', width: 900 }, AVAIL)).toBe(AVAIL - TEXT_MIN - DIV)
    expect(splitWidth({ mode: 'min', width: 300 }, AVAIL)).toBe(CHART_MIN)
    expect(splitWidth({ mode: 'free', width: 600 }, 650)).toBe(650)
  })

  it('keeps half inside the limits in the narrowest split', () => {
    const avail = CHART_MIN + TEXT_MIN + DIV + 4
    const half = splitWidth({ mode: 'half', width: 0 }, avail)
    expect(half).toBeGreaterThanOrEqual(CHART_MIN)
    expect(avail - half - DIV).toBeGreaterThanOrEqual(TEXT_MIN)
  })
})

describe('fitsBeside', () => {
  it('fits the chart beside the report down to both their limits', () => {
    expect(fitsBeside(CHART_MIN + TEXT_MIN + DIV)).toBe(true)
    expect(fitsBeside(CHART_MIN + TEXT_MIN + DIV - 1)).toBe(false)
  })

  it('fits in every window Tearsheet allows, so a narrow window keeps the split', () => {
    // The narrowest window (820 px, main/index.ts), with the sidebar over the page.
    expect(fitsBeside(820)).toBe(true)
    // The narrowest wide window (1,100 px) with the sidebar as wide as it goes there (styles.css
    // leaves 740 px beside it).
    expect(fitsBeside(740)).toBe(true)
  })
})

describe('the split as the window changes', () => {
  it('keeps Half at half, frame by frame, as a window is dragged across 1,100 px', () => {
    for (let avail = 1048; avail >= 820; avail -= 4) {
      const w = splitWidth({ mode: 'half', width: 524 }, avail)
      expect(Math.abs(w - avail / 2)).toBeLessThanOrEqual(0.5)
    }
  })
})
