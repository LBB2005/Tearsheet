import { describe, expect, it } from 'vitest'

import { DOTS, place, SHEET_FROM_S, SHEET_TAKES_S, sheetness } from './scene'

const SETTLED = SHEET_FROM_S + SHEET_TAKES_S

describe('the start-up globe', () => {
  it('has every part of the icon’s sheet in it', () => {
    expect(new Set(DOTS.map((d) => d.kind))).toEqual(new Set(['paper', 'ring', 'line', 'text']))
    expect(DOTS.length).toBeGreaterThan(1500)
    expect(DOTS.length).toBeLessThan(2500)
  })

  it('is a round globe first, then the flat sheet', () => {
    expect(sheetness(0)).toBe(0)
    for (const d of DOTS) expect(Math.hypot(...d.globe)).toBeCloseTo(1, 5)
    for (const d of DOTS) {
      const p = place(d, SETTLED, 0)!
      expect(p.x).toBeCloseTo(d.sheet[0] * 0.62, 3)
      expect(p.y).toBeCloseTo(d.sheet[1] * 0.62, 3)
      expect(p.alpha).toBeCloseTo(1, 5)
    }
  })

  it('goes back to the globe and out to the sheet again in a long wait, without a jump', () => {
    expect(sheetness(SHEET_FROM_S + 4.8)).toBe(0)
    expect(sheetness(SHEET_FROM_S + 5.2 + SHEET_TAKES_S)).toBeCloseTo(1, 5)
    for (let t = 0; t < 20; t += 1 / 60) expect(Math.abs(sheetness(t + 1 / 60) - sheetness(t))).toBeLessThan(0.03)
  })

  it('leaves from any moment: no jump as it starts, and nothing left at the end', () => {
    for (const t of [0.05, 0.4, 1, SETTLED, 5]) {
      for (const d of DOTS.filter((_, i) => i % 50 === 0)) {
        const [still, going] = [place(d, t, 0)!, place(d, t, 0.001)!]
        expect(Math.hypot(going.x - still.x, going.y - still.y)).toBeLessThan(0.5)
        expect(place(d, t, 1)?.alpha ?? 0).toBe(0)
      }
    }
  })
})
