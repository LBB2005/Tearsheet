// The globe keeps still while lists are tried: pointing at or picking any ready-made list or
// sector, then clearing the box, leaves it as large, as close and in the same place, with every
// company where it was on it. Only what is lit, the names and the way it is turned change.

import { act, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, test, vi } from 'vitest'

import type { GroupCompany } from '../../shared/protocol'
import { setMotionLevel } from '../motion'
import { renderApp } from '../test/app'
import { bridge, line, LINE_GROUPS, lineItem, ok } from '../test/bridge'
import { setWindowWidth } from '../test/screen'
import { GlobeDrawing } from './globeDraw'

// An index as large as the real one, with lists as long as Liam's own: 11, 9 and 489.
const COUNTS: Record<string, number> = {
  'Communication Services': 19,
  'Consumer Discretionary': 47,
  'Consumer Staples': 33,
  Energy: 21,
  Financials: 76,
  'Health Care': 60,
  Industrials: 83,
  'Information Technology': 76,
  Materials: 24,
  'Real Estate': 30,
  Utilities: 31,
  // And one of a single company, which is still a list.
  Other: 1
}
const INDEX: GroupCompany[] = Object.entries(COUNTS)
  .flatMap(([sector, n]) => Array.from({ length: n }, () => sector))
  .map((sector, i) => ({
    ticker: `T${i}`,
    cik: i + 1,
    name: `Company ${i}`,
    sector,
    weight: 7 / (1 + ((i * 37) % 501)),
    groups: [...(i % 47 === 3 ? ['watchlist' as const] : []), ...(i % 59 === 5 ? ['rest' as const] : ['out_of_date' as const])]
  }))
const inList = (group: GroupCompany['groups'][number]) => INDEX.filter((c) => c.groups.includes(group)).map((c) => c.ticker)

interface Insides {
  cx: number
  cy: number
  r: number
  n: number
  cam: { m: number }
  sx: Float32Array
  sy: Float32Array
  goal: Float32Array
}
let globe: Insides
let queue: { id: number; run: FrameRequestCallback }[] = []
let clock = 0

const nothing = () => undefined
const paper = new Proxy({} as Record<string, unknown>, {
  get: (t, k: string) => t[k] ?? (k === 'measureText' ? (s: string) => ({ width: s.length * 7 }) : k === 'createRadialGradient' ? () => ({ addColorStop: nothing }) : nothing),
  set: (t, k: string, v) => ((t[k] = v), true)
})

beforeEach(() => {
  queue = []
  clock = 0
  let id = 0
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockImplementation((() => paper) as never)
  vi.spyOn(HTMLCanvasElement.prototype, 'clientWidth', 'get').mockReturnValue(1195)
  vi.spyOn(HTMLElement.prototype, 'clientHeight', 'get').mockReturnValue(840)
  vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (this: HTMLElement) {
    const w = this.classList.contains('hcol') ? 440 : 1195
    return { x: 0, y: 0, left: 0, top: 0, right: w, bottom: 840, width: w, height: 840, toJSON: () => null }
  })
  vi.spyOn(performance, 'now').mockImplementation(() => clock)
  vi.spyOn(document, 'hasFocus').mockReturnValue(true)
  vi.stubGlobal('requestAnimationFrame', (run: FrameRequestCallback) => (queue.push({ id: ++id, run }), id))
  vi.stubGlobal('cancelAnimationFrame', (gone: number) => (queue = queue.filter((f) => f.id !== gone)))
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener: nothing, removeEventListener: nothing }))
  const setScene = GlobeDrawing.prototype.setScene
  vi.spyOn(GlobeDrawing.prototype, 'setScene').mockImplementation(function (this: GlobeDrawing, scene) {
    globe = this as unknown as Insides
    setScene.call(this, scene)
  })
  bridge.lineGroups.mockResolvedValue(
    ok({
      ...LINE_GROUPS,
      companies: INDEX,
      all: INDEX.length,
      rest: inList('rest').length,
      watchlist: inList('watchlist').length,
      out_of_date: inList('out_of_date').length,
      sectors: Object.entries(COUNTS).map(([name, count]) => ({ name, count }))
    })
  )
  bridge.planLine.mockImplementation(async (_queries, opts = {}) => {
    const all = INDEX.filter((c) => opts.group === 'all' || (opts.group === 'sector' ? c.sector === opts.sector : c.groups.some((g) => g === opts.group)))
    return ok({ items: all.map((c) => lineItem(c.ticker)), skipped: [], line: line() })
  })
})
afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

// Up to n frames at 60 a second. Gives the furthest any dot went in one frame, in parts of the
// globe's radius, and every size, place and zoom the globe had on the way.
function watch(n: number, started: Float32Array[] = [globe.sx.slice(), globe.sy.slice()]) {
  let [wasX, wasY] = started
  let furthest = 0
  const held = new Set<string>()
  const look = () => {
    for (let i = 0; i < globe.n; i++) furthest = Math.max(furthest, Math.hypot(globe.sx[i] - wasX[i], globe.sy[i] - wasY[i]) / globe.r)
    wasX = globe.sx.slice()
    wasY = globe.sy.slice()
    held.add([globe.cx, globe.cy, globe.r, globe.cam.m.toFixed(4)].join(' '))
  }
  look()
  act(() => {
    for (let k = 0; k < n && queue.length; k++) {
      const now = queue
      queue = []
      clock += 1000 / 60
      now.forEach(({ run }) => run(clock))
      look()
    }
  })
  return { furthest, held: [...held] }
}
const now = () => [globe.sx.slice(), globe.sy.slice()]

const LISTS = [/Your watchlist/, /Never researched/, /Out of date/, /All S&P 500/]
const SECTORS = Object.keys(COUNTS)

describe('the globe keeps still', () => {
  test.each([...LISTS.map((l) => [String(l).slice(1, -1), l, false] as const), ...SECTORS.map((s) => [s, new RegExp(`^${s}`), true] as const)])('%s: pointed at, picked and cleared', async (_name, label, sector) => {
    const { user } = await renderApp()
    act(() => setMotionLevel('full'))
    const starts = await screen.findByRole('group', { name: 'Or start from' })
    watch(120)
    const rest = watch(1).held
    const home = globe.goal.slice()
    if (sector) await user.click(within(starts).getByRole('button', { name: 'One sector' }))
    const row = screen.getByRole('button', { name: label })

    // What went wrong, step by step; nothing should.
    const wrong: string[] = []
    const check = (step: string, seen: ReturnType<typeof watch>) => {
      const other = seen.held.filter((h) => !rest.includes(h))
      if (other.length) wrong.push(`${step}: centre, radius and zoom went from ${rest[0]} to ${other.at(-1)}`)
      if (seen.furthest > 0.25) wrong.push(`${step}: a dot went ${Math.round(seen.furthest * 100)}% of the radius in one frame`)
      const off = Math.max(...Array.from({ length: globe.n }, (_, i) => Math.hypot(...[0, 1, 2].map((j) => globe.goal[i * 3 + j] - home[i * 3 + j]))))
      if (off > 0.001) wrong.push(`${step}: a dot leaves its place by ${Math.round(off * 100)}% of the radius`)
    }
    const steps: [string, () => Promise<unknown>, number][] = [
      // The first frames only: the next step comes while the globe is still on its way.
      ['pointed at', () => user.hover(row), 6],
      ['picked', () => user.click(row), 6],
      // The plan opens and the page's column grows: the same size, told again.
      ['plan open', async () => setWindowWidth(1440), 120],
      ['cleared', async () => user.click(await screen.findByRole('button', { name: 'Clear' })), 120]
    ]
    for (const [step, go, n] of steps) {
      const before = now()
      await go()
      check(step, watch(n, before))
    }
    expect(wrong).toEqual([])
  })
})
