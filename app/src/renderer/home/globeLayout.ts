// Where each company sits on the New report page's globe (home/Globe.tsx), as plain numbers. The
// sectors are the globe's continents: each gets ground in proportion to its companies, with the
// largest company in the middle. The same list always gives the same globe.

import type { GroupCompany } from '../../shared/protocol'

export type Vec = readonly [number, number, number]

export interface GlobeLayout {
  companies: readonly GroupCompany[]
  // A company's place in the list, by ticker.
  index: ReadonlyMap<string, number>
  // Each company's point on a globe of radius 1.
  home: readonly Vec[]
  // The middle of each sector's ground.
  core: ReadonlyMap<string, Vec>
  // Neighbours in the same sector, joined by a thin line so the sector reads as one web.
  web: readonly (readonly [number, number])[]
}

export const dot = (a: Vec, b: Vec) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2]

const unit = (v: Vec): Vec => {
  const l = Math.hypot(...v) || 1
  return [v[0] / l, v[1] / l, v[2] / l]
}

// n points spread evenly over the globe (a Fibonacci spiral).
export function spread(n: number): Vec[] {
  return Array.from({ length: n }, (_, i) => {
    const y = 1 - (2 * (i + 0.5)) / n
    const r = Math.sqrt(1 - y * y)
    const a = i * 2.39996
    return [Math.cos(a) * r, y, Math.sin(a) * r]
  })
}

export function layOut(companies: readonly GroupCompany[]): GlobeLayout {
  const sectors = [...new Set(companies.map((c) => c.sector))].sort()
  const members = sectors.map((s) => companies.map((c, i) => ({ c, i })).filter(({ c }) => c.sector === s).sort((a, b) => b.c.weight - a.c.weight).map(({ i }) => i))
  const spots = spread(companies.length)
  const middles = spread(sectors.length)

  // Every spot goes to the sector nearest to it that still has room, larger sectors reaching
  // further, so each sector is one piece of ground.
  const pairs: [number, number, number][] = []
  spots.forEach((p, i) => middles.forEach((m, k) => pairs.push([Math.acos(Math.max(-1, Math.min(1, dot(p, m)))) / Math.sqrt(members[k].length), i, k])))
  pairs.sort((a, b) => a[0] - b[0])
  const ground: Vec[][] = sectors.map(() => [])
  const taken = new Set<number>()
  for (const [, i, k] of pairs) {
    if (taken.has(i) || ground[k].length === members[k].length) continue
    taken.add(i)
    ground[k].push(spots[i])
  }

  const home = new Array<Vec>(companies.length)
  const core = new Map<string, Vec>()
  sectors.forEach((sector, k) => {
    const middle = unit(ground[k].reduce<Vec>((a, p) => [a[0] + p[0], a[1] + p[1], a[2] + p[2]], [0, 0, 0]))
    core.set(sector, middle)
    ground[k].sort((a, b) => dot(b, middle) - dot(a, middle))
    // Drawn in a little toward the middle, so there is sea between the sectors.
    members[k].forEach((i, n) => {
      const p = ground[k][n]
      home[i] = unit([p[0] * 0.86 + middle[0] * 0.14, p[1] * 0.86 + middle[1] * 0.14, p[2] * 0.86 + middle[2] * 0.14])
    })
  })

  const web: [number, number][] = []
  const seen = new Set<number>()
  for (const list of members)
    for (const i of list) {
      const near = list.filter((j) => j !== i).sort((a, b) => dot(home[b], home[i]) - dot(home[a], home[i]))
      for (const j of near.slice(0, 3)) {
        const key = Math.min(i, j) * companies.length + Math.max(i, j)
        if (seen.has(key) || dot(home[i], home[j]) <= 0.93) continue
        seen.add(key)
        web.push([i, j])
      }
    }
  return { companies, index: new Map(companies.map((c, i) => [c.ticker, i])), home, core, web }
}

// The companies a report on `ticker` is compared with, as the engine picks them (peers.py): the
// 40 largest others in its sector, largest first.
export function peersOf(layout: GlobeLayout, ticker: string): number[] {
  const me = layout.index.get(ticker)
  if (me === undefined) return []
  const { sector } = layout.companies[me]
  return layout.companies
    .map((c, i) => ({ c, i }))
    .filter(({ c, i }) => c.sector === sector && i !== me)
    .sort((a, b) => b.c.weight - a.c.weight)
    .slice(0, 40)
    .map(({ i }) => i)
}

// ---------- the flat pictures of a run ----------
// Points as [x, y, part, along]: the page, section or check a dot belongs to, and how far along
// that part it is (0 to 1). `size` is the dots' radius.
export interface Box {
  x: number
  y: number
  w: number
  h: number
}
export interface Picture {
  points: [number, number, number, number][]
  size: number
}
// No more parts than this are drawn, so each is still made of enough dots to read.
export const MOST_PARTS = 48

// Rows and columns for n parts in the box, each `tall` times as high as it is wide.
function grid(box: Box, n: number, tall: number, widest: number) {
  let best = { cols: 1, w: 0 }
  for (let cols = 1; cols <= n; cols++) {
    const w = Math.min(box.w / cols, box.h / Math.ceil(n / cols) / tall, widest)
    if (w > best.w) best = { cols, w }
  }
  const { cols, w } = best
  const h = w * tall
  const x0 = box.x + (box.w - w * Math.min(cols, n)) / 2
  const y0 = box.y + (box.h - h * Math.ceil(n / cols)) / 2
  return { w, h, corner: (k: number): [number, number] => [x0 + (k % cols) * w, y0 + Math.floor(k / cols) * h] }
}

// The pages being read: a sheet of dots for each.
export function pages(box: Box, n: number, dots: number): Picture {
  const { w, h, corner } = grid(box, n, 1.3, 130)
  const each = Math.min(20, Math.floor(dots / n))
  const points: Picture['points'] = []
  for (let k = 0; k < n; k++) {
    const [x, y] = corner(k)
    for (let j = 0; j < each; j++) points.push([x + w * (0.2 + 0.2 * (j % 4)), y + h * (0.16 + 0.17 * Math.floor(j / 4)), k, j / each])
  }
  return { points, size: Math.min(w * 0.074, 5.5) }
}

// The sections being written: a paragraph of dots for each, its last line shorter.
export function paragraphs(box: Box, n: number, dots: number): Picture {
  const { w, h, corner } = grid(box, n, 0.55, 320)
  const each = Math.min(80, Math.floor(dots / n))
  // A line of 16 dots, or of what there is for very many sections.
  const wide = Math.min(16, each)
  const rows = Math.max(1, Math.round(each / 16))
  const points: Picture['points'] = []
  for (let k = 0; k < n; k++) {
    const [x, y] = corner(k)
    for (let row = 0; row < rows; row++) {
      const long = row === rows - 1 && rows > 1 ? 10 : wide
      for (let j = 0; j < long; j++) points.push([x + w * (0.08 + (0.84 * j) / Math.max(1, wide - 1)), y + h * (0.16 + (0.68 * (row + 0.5)) / rows), k, (row * 16 + j) / (rows * 16)])
    }
  }
  return { points, size: Math.min(w * 0.021, 5.5) }
}

// The checks: a ring for each one to come, a tick for each one done.
export function checks(box: Box, n: number, done: number, dots: number): Picture {
  const { w, h, corner } = grid(box, n, 0.8, 260)
  const each = Math.min(78, Math.floor(dots / n / 3) * 3)
  const steps = each / 3
  const s = Math.min(w, h) * 0.32
  const points: Picture['points'] = []
  for (let k = 0; k < n; k++) {
    const [x0, y0] = corner(k)
    const [cx, cy] = [x0 + w / 2, y0 + h / 2]
    for (let j = 0; j < each; j++) {
      const u = Math.floor(j / 3) / Math.max(1, steps - 1)
      const across = (j % 3) - 1
      if (k < done) {
        const short = u < 0.34
        const v = short ? u / 0.34 : (u - 0.34) / 0.66
        const px = short ? -s + v * s * 0.7 : -s * 0.3 + v * s * 1.4
        const py = short ? v * s * 0.7 : s * 0.7 - v * s * 1.4
        points.push([cx + px + across * s * 0.14, cy + py + across * s * (short ? -0.14 : 0.14), k, u])
      } else {
        const a = (Math.floor(j / 3) / steps) * 2 * Math.PI
        const r = s * (0.8 + 0.18 * across)
        points.push([cx + Math.cos(a) * r, cy + Math.sin(a) * r, k, u])
      }
    }
  }
  return { points, size: Math.min(s * 0.1, 5.5) }
}
