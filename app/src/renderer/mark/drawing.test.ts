import { readFileSync } from 'node:fs'
import { join } from 'node:path'

import { describe, expect, it } from 'vitest'

import { fillForSteps, markSvg } from './drawing'

describe('the Midnight mark', () => {
  it('fillForSteps counts done steps out of 14', () => {
    expect(fillForSteps({ resolve: 'done', fetch: 'done' })).toBeCloseTo(2 / 14)
  })
  it('fillForSteps is 0 with nothing done', () => {
    expect(fillForSteps({})).toBe(0)
  })
  it('markSvg without fill has no dash offset', () => {
    expect(markSvg({})).not.toContain('stroke-dashoffset')
  })
  it('markSvg fill 0.5 sets offset 0.5', () => {
    expect(markSvg({ fill: 0.5 })).toContain('stroke-dashoffset="0.500"')
  })
  it('the full drawing has its two lines of text; the small one leaves them out', () => {
    expect(markSvg({}).match(/<rect x="352"/g)).toHaveLength(2)
    expect(markSvg({ small: true })).not.toContain('<rect x="352"')
  })
  it('draws the sheet and the line of the app icon', () => {
    const icon = readFileSync(join(__dirname, '../../../build/icon/icon.svg'), 'utf8')
    const numbers = (d: string) => d.replace(/([VH])/g, ' ').match(/-?\d+(\.\d+)?/g)!.map(Number)
    const line = /<polyline points="([^"]+)"/.exec(icon)![1]
    expect(numbers(/ d="(M352[^"]+)"/.exec(markSvg({}))![1])).toEqual(numbers(line))
    const teeth = /d="(M300,268[^"]+?)L724,752/.exec(icon)![1]
    expect(numbers(/ d="(M300[^V]+)V752/.exec(markSvg({}))![1])).toEqual(numbers(teeth))
    for (const colour of ['#24365F', '#101B36', '#2350D2', '#1FA9E0', '#C7D2E8', '#DEE5F2']) {
      expect(icon).toContain(colour)
      expect(markSvg({})).toContain(colour)
    }
  })
  it('gives each instance its own gradient ids', () => {
    expect(markSvg({ id: 'a' })).toContain('id="a-b"')
    expect(markSvg({ id: 'b' })).not.toContain('id="a-b"')
  })
  it('clamps fill to 0–1', () => {
    expect(markSvg({ fill: -1 })).toContain('stroke-dashoffset="1.000"')
    expect(markSvg({ fill: 2 })).toContain('stroke-dashoffset="0.000"')
  })
  it('treats a non-finite fill as 0', () => {
    expect(markSvg({ fill: NaN })).toContain('stroke-dashoffset="1.000"')
    expect(markSvg({ fill: NaN })).not.toContain('NaN')
  })
  it('the ring at the end comes on once the line reaches it', () => {
    expect(markSvg({})).toContain('<circle')
    expect(markSvg({ fill: 0.5 })).not.toContain('<circle')
    expect(markSvg({ fill: 1 })).toContain('<circle')
  })
})
