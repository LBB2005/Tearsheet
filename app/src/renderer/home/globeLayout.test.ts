import { describe, expect, it } from 'vitest'

import type { GroupCompany } from '../../shared/protocol'
import { checks, dot, layOut, MOST_PARTS, pages, paragraphs, peersOf, spread, type Box, type Picture } from './globeLayout'

const SECTORS = ['Energy', 'Financials', 'Health Care', 'Information Technology']
// 100 companies, the later ones smaller, in four sectors of 10, 20, 30 and 40.
const companies: GroupCompany[] = Array.from({ length: 100 }, (_, i) => ({
  ticker: `T${i}`,
  cik: i,
  name: `Company ${i}`,
  sector: SECTORS[i % 10 === 0 ? 0 : i % 10 < 3 ? 1 : i % 10 < 6 ? 2 : 3],
  weight: 100 - i,
  groups: []
}))

describe('where each company sits', () => {
  const layout = layOut(companies)

  it('gives each one a place of its own on the globe', () => {
    expect(layout.home).toHaveLength(100)
    for (const p of layout.home) expect(Math.hypot(...p)).toBeCloseTo(1, 6)
    for (let i = 0; i < 100; i++) for (let j = 0; j < i; j++) expect(dot(layout.home[i], layout.home[j])).toBeLessThan(0.999)
    expect(layout.index.get('T7')).toBe(7)
  })

  it('keeps a sector together, its largest company nearest the middle', () => {
    expect([...layout.core.keys()]).toEqual(SECTORS)
    for (const sector of SECTORS) {
      const middle = layout.core.get(sector)!
      const own = companies.map((c, i) => ({ c, i })).filter(({ c }) => c.sector === sector)
      const near = own.map(({ i }) => dot(layout.home[i], middle))
      expect(near[0]).toBe(Math.max(...near))
    }
    for (const [i, j] of layout.web) expect(companies[i].sector).toBe(companies[j].sector)
    expect(layout.web.length).toBeGreaterThan(50)
  })

  it('is the same every time, and copes with no companies', () => {
    expect(layOut(companies).home).toEqual(layout.home)
    expect(layOut([])).toMatchObject({ home: [], web: [] })
    expect(spread(0)).toEqual([])
  })

  it('takes a company’s peers as the engine does: the 40 largest others in its sector', () => {
    const peers = peersOf(layout, 'T6')
    expect(peers).toHaveLength(39)
    expect(peers.slice(0, 3)).toEqual([7, 8, 9])
    expect(peers).not.toContain(6)
    expect(peersOf(layout, 'NOPE')).toEqual([])
    const all = layOut(companies.map((c) => ({ ...c, sector: 'Energy' })))
    expect(peersOf(all, 'T0')).toHaveLength(40)
  })
})

describe('the pictures of a run', () => {
  const box: Box = { x: 100, y: 40, w: 500, h: 600 }
  const inBox = ({ points, size }: Picture) => {
    for (const [x, y] of points) {
      expect(x).toBeGreaterThanOrEqual(box.x - size)
      expect(x).toBeLessThanOrEqual(box.x + box.w + size)
      expect(y).toBeGreaterThanOrEqual(box.y - size)
      expect(y).toBeLessThanOrEqual(box.y + box.h + size)
    }
  }

  it.each([1, 7, 23, MOST_PARTS])('fits %i parts in the box, with no more dots than there are companies', (n) => {
    for (const picture of [pages(box, n, 503), paragraphs(box, n, 503), checks(box, n, 3, 503)]) {
      inBox(picture)
      expect(picture.points.length).toBeLessThanOrEqual(503)
      expect(new Set(picture.points.map((p) => p[2])).size).toBe(n)
      expect(picture.size).toBeGreaterThan(0)
    }
  })

  it('draws a tick for a check done and a ring for one to come', () => {
    const [none, one] = [checks(box, 2, 0, 200), checks(box, 2, 1, 200)]
    const part = (p: Picture, k: number) => p.points.filter((q) => q[2] === k)
    expect(part(one, 1)).toEqual(part(none, 1))
    expect(part(one, 0)).not.toEqual(part(none, 0))
  })
})
