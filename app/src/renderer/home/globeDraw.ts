// Draws the globe on the New report page, and the picture of a report being written, on a canvas
// (home/Globe.tsx puts it on the page and hands it the pointer). Every company is one dot that
// springs from where it is to where the scene (home/globeScene.ts) wants it, so a change can come
// at any moment and nothing jumps. Point at the globe and a magnifier spreads the companies there
// apart, each with its ticker. It draws only while something moves: it stops once all is still,
// turns by itself only while the window is in front, and under Reduce motion goes straight to
// where it ends. Colours and the font are the look's own (appearance/store.ts).

import { reduced } from '../motion'
import { checks, dot, layOut, MOST_PARTS, pages, paragraphs, peersOf, type Box, type GlobeLayout, type Picture, type Vec } from './globeLayout'
import { caption, type Scene } from './globeScene'
import type { GroupCompany } from '../../shared/protocol'

// A dot's colour: far or unlit, a company at rest, lit, and the three ratings.
const FAINT = 0
const PLAIN = 1
const LIT = 2
const HOLD = 3
const BUY = 4
const SELL = 5
const RATING: Record<string, number> = { buy: BUY, hold: HOLD, sell: SELL }

const TURN = 2 * Math.PI
// Peers drawn round a company up close: more would cover each other.
const NEAR = 9
// A list this short has every ticker on, wherever its companies are on the globe.
const FEW = 14
// The disc a ticker stands on.
const DISC = 19
// The gauge's ticks round the globe, with a gap at the foot for its words.
const TICKS = 150
const GAP = 0.5

const clamp = (v: number, lo: number, hi: number) => Math.max(lo, Math.min(hi, v))

interface Ink {
  dots: string[]
  text: string
  sub: string
  on: string
  accent: string
  surface: string
  font: string
  dark: boolean
}

export interface Spot {
  company: GroupCompany
  // Where the name goes, in the canvas's own pixels.
  x: number
  y: number
}

export class GlobeDrawing {
  private readonly g: CanvasRenderingContext2D | null
  private layout: GlobeLayout = layOut([])
  private n = 0
  private ratings = new Map<string, number>()
  private scene: Scene = { kind: 'rest' }

  // Each dot: where it is, how fast it goes, where it is going, its size, and on screen.
  private at = new Float32Array(0)
  private speed = new Float32Array(0)
  private goal = new Float32Array(0)
  private size = new Float32Array(0)
  private sizeGoal = new Float32Array(0)
  private wait = new Float32Array(0)
  private sx = new Float32Array(0)
  private sy = new Float32Array(0)
  private sz = new Float32Array(0)
  // The disc with a ticker on it, as it grows and shrinks.
  private disc = new Float32Array(0)
  private discGoal = new Float32Array(0)
  // A short list's companies, and how far each one's ticker stands from its dot, so that none
  // covers another (place, below).
  private few: number[] = []
  private ox = new Float32Array(0)
  private oy = new Float32Array(0)
  private oxGoal = new Float32Array(0)
  private oyGoal = new Float32Array(0)
  private tone = new Uint8Array(0)
  private tag: string[] = []
  private byWeight: number[] = []

  private density = 0
  private w = 0
  private h = 0
  // Where the page's own column ends: nothing is drawn under it.
  private left = 0
  private cx = 0
  private cy = 0
  private r = 1
  private ring = 1
  private box: Box = { x: 0, y: 0, w: 1, h: 1 }
  private ink: Ink = { dots: [], text: '', sub: '', on: '', accent: '', surface: '', font: '', dark: true }

  private shape: 'globe' | 'near' | 'flat' = 'globe'
  private flatKey = ''
  private links: { from: number[]; to: number; lit: number; tone: number } | null = null
  private cam = { a: 0.6, b: -0.3, m: 1, va: 0, vb: 0, vm: 0, ta: 0.6, tb: -0.3, tm: 1 }
  private free = true
  private gauge = { share: 0, goal: 0, text: '', skin: 0 }
  // The line from the row pointed at to the gauge.
  private lead = { x: 0, y: 0, on: 0, goal: 0 }
  private lens = { x: 0, y: 0, on: 0, goal: 0 }
  private near = -1
  private drag: { x: number; y: number; a: number; b: number; far: boolean; i: number } | null = null

  private frame = 0
  private last = 0
  private clock = 0
  private skipped = false
  private fresh = true

  // `onNear` says which company the pointer is on, and where its name goes; null for none.
  constructor(
    private readonly canvas: HTMLCanvasElement,
    private readonly onNear: (spot: Spot | null) => void
  ) {
    this.g = canvas.getContext('2d')
  }

  // ---------- what the page tells it ----------

  setCompanies(companies: readonly GroupCompany[], ratings: ReadonlyMap<string, string | null>): void {
    this.ratings = new Map([...ratings].map(([ticker, rating]) => [ticker, RATING[rating?.toLowerCase() ?? ''] ?? LIT]))
    // The same companies again (the counts changed, say): the dots stay where they are.
    if (companies.length !== this.n || companies.some((c, i) => c.ticker !== this.layout.companies[i].ticker)) {
      const n = companies.length
      this.layout = layOut(companies)
      this.n = n
      this.at = new Float32Array(n * 3)
      this.speed = new Float32Array(n * 3)
      this.goal = new Float32Array(n * 3)
      for (const k of ['size', 'sizeGoal', 'wait', 'sx', 'sy', 'sz', 'disc', 'discGoal', 'ox', 'oy', 'oxGoal', 'oyGoal'] as const) this[k] = new Float32Array(n)
      this.tone = new Uint8Array(n)
      this.tag = new Array<string>(n).fill('')
      this.byWeight = companies.map((_, i) => i).sort((a, b) => companies[b].weight - companies[a].weight)
      this.near = -1
      this.fresh = true
    }
    // Not counted: a company no longer in the index, and one whose only report is unfinished
    // (Never researched counts it too).
    const finished = new Set(companies.filter((c) => !c.groups.includes('rest')).map((c) => c.ticker))
    for (const ticker of this.ratings.keys()) if (!finished.has(ticker)) this.ratings.delete(ticker)
    this.pose()
  }

  setScene(scene: Scene): void {
    this.scene = scene
    if (!this.lensable()) this.leave()
    this.pose()
  }

  // The middle of the row pointed at, to draw the line to the gauge from; null for none.
  setLead(from: { x: number; y: number } | null): void {
    this.lead.goal = from ? 1 : 0
    if (from) Object.assign(this.lead, from)
    this.go()
  }

  resize(w: number, h: number, left: number): void {
    const d = Math.min(2, globalThis.devicePixelRatio || 1)
    // Told again though nothing changed here: the page's own column grew, as when the plan opens.
    // What is on its way goes on.
    if (w === this.w && h === this.h && left === this.left && d === this.density) return
    this.density = d
    this.w = w
    this.h = h
    this.left = left
    if (w <= 0 || h <= 0) return this.stop()
    this.canvas.width = Math.round(w * d)
    this.canvas.height = Math.round(h * d)
    this.g?.setTransform(d, 0, 0, d, 0, 0)
    const small = w <= 900
    const room = w - left - (small ? 34 : 66)
    this.ring = Math.max(60, Math.min(room / 2, h / 2 - 26) - 9)
    this.r = this.ring * (small ? 0.925 : 0.885)
    this.cx = left + (small ? 17 : 33) + room / 2
    this.cy = h / 2 - 4
    const side = small ? 26 : 56
    this.box = { x: left + side, y: 40, w: Math.max(80, w - left - side * 1.75), h: Math.max(80, h - 110) }
    this.readInk()
    this.flatKey = ''
    // A new size is not a move: the picture is simply there at its new size.
    this.fresh = true
    this.pose()
  }

  // The look changed (Appearance, or the Mac's light and dark).
  recolour(): void {
    this.readInk()
    this.draw()
  }

  // The window came to the front or went behind another: the slow turn goes on or stops.
  wake(): void {
    this.go()
  }

  stop(): void {
    cancelAnimationFrame(this.frame)
    this.frame = 0
  }

  // ---------- the pointer (in the canvas's own pixels) ----------

  down(x: number, y: number): void {
    if (this.shape !== 'globe') return
    this.drag = { x, y, a: this.cam.ta, b: this.cam.tb, far: false, i: this.lens.goal > 0 && this.near >= 0 ? this.near : this.find(x, y) }
    this.go()
  }

  move(x: number, y: number): void {
    const { drag, cam } = this
    if (drag) {
      const [dx, dy] = [x - drag.x, y - drag.y]
      if (Math.hypot(dx, dy) > 5) drag.far = true
      if (!drag.far) return
      cam.ta = drag.a + dx / (this.r * cam.m)
      cam.tb = clamp(drag.b - dy / (this.r * cam.m), -1.3, 1.3)
      this.lens.goal = 0
      this.name(-1)
    } else this.name(this.find(x, y))
    this.go()
  }

  // The company pressed, or null when the globe was turned, or nothing was there.
  up(): GroupCompany | null {
    const { drag } = this
    this.drag = null
    if (drag?.far && this.few.length) {
      // Turned: the tickers find room where their companies are now.
      this.place()
      this.go()
    }
    if (!drag || drag.far || drag.i < 0) return null
    this.leave()
    return this.layout.companies[drag.i]
  }

  leave(): void {
    if (this.drag) return
    this.lens.goal = 0
    this.name(-1)
    this.go()
  }

  cancel(): void {
    this.drag = null
    this.leave()
  }

  private name(i: number): void {
    this.near = i
    this.tell()
  }

  private tell(): void {
    const { near, lens } = this
    if (near < 0 || this.w <= 0) return this.onNear(null)
    const reach = this.reach()
    const magnified = lens.goal > 0
    const below = lens.y + reach + 72 <= this.h
    this.onNear({
      company: this.layout.companies[near],
      x: magnified ? lens.x : this.sx[near] + this.ox[near],
      y: magnified ? (below ? lens.y + reach + 42 : lens.y - reach - 42) : this.sy[near] + this.oy[near] - Math.max(this.size[near], this.disc[near]) - 34
    })
  }

  // The magnifier is for looking round the globe: not while a list is lit on it.
  private lensable(): boolean {
    return this.shape === 'globe' && (this.scene.kind === 'rest' || this.scene.kind === 'found' || this.scene.kind === 'none')
  }

  private reach(): number {
    return clamp(this.r * 0.6, 96, 180)
  }

  private find(x: number, y: number): number {
    if (this.shape !== 'globe') return -1
    const { lens } = this
    if (!this.lensable() || Math.hypot(x - this.cx, y - this.cy) > this.r * this.cam.m * 1.06) {
      lens.goal = 0
      const named = this.ticker(x, y)
      return named < 0 ? this.closest(x, y, 15) : named
    }
    // The magnifier holds still while the pointer moves inside it, so you can go from one company
    // to the next, and follows past that.
    const reach = this.reach()
    const away = Math.hypot(x - lens.x, y - lens.y)
    const hold = reach * 0.36
    if (lens.on < 0.05) Object.assign(lens, { x, y })
    else if (away > hold) Object.assign(lens, { x: x + ((lens.x - x) / away) * hold, y: y + ((lens.y - y) / away) * hold })
    lens.x = clamp(lens.x, this.left + reach + 18, Math.max(this.left + reach + 18, this.w - reach - 16))
    lens.goal = 1
    if (reduced()) lens.on = 1
    this.project()
    const best = this.closest(x, y, 130, true)
    // The named company keeps its name until another is clearly nearer, so it never flickers
    // between two.
    const { near } = this
    if (near < 0 || best === near || best < 0 || this.sz[near] <= 0.03) return best
    const from = (i: number) => Math.hypot(this.sx[i] - x, this.sy[i] - y)
    return from(near) < from(best) + 7 ? near : best
  }

  // The company of a short list whose ticker is at a point, the one drawn last first.
  private ticker(x: number, y: number): number {
    const at = this.stacked().reverse()
    return at.find((i) => Math.hypot(this.sx[i] + this.ox[i] - x, this.sy[i] + this.oy[i] - y) <= this.disc[i] + 1) ?? -1
  }

  // A short list's companies, the farthest first.
  private stacked(): number[] {
    return [...this.few].sort((a, b) => this.sz[a] - this.sz[b])
  }

  private closest(x: number, y: number, within: number, centre = false): number {
    let best = -1
    let least = within
    for (let i = 0; i < this.n; i++) {
      if (this.sz[i] <= 0.03) continue
      const d = Math.hypot(this.sx[i] - x, this.sy[i] - y) - (centre ? 0 : this.size[i])
      if (d < least) {
        least = d
        best = i
      }
    }
    return best
  }

  // ---------- where everything goes ----------

  private put(i: number, p: Vec, lift: number, size: number, tone: number, tag = ''): void {
    this.goal[i * 3] = p[0] * lift
    this.goal[i * 3 + 1] = p[1] * lift
    this.goal[i * 3 + 2] = p[2] * lift
    this.sizeGoal[i] = size
    this.tone[i] = tone
    this.tag[i] = tag
  }

  private dotSize(i: number): number {
    const largest = this.layout.companies[this.byWeight[0]]?.weight || 1
    return this.r * (0.0088 + 0.026 * Math.sqrt(this.layout.companies[i].weight / largest))
  }

  private pose(): void {
    if (this.w <= 0 || this.n === 0) return
    const { scene, layout, cam } = this
    const was = this.shape
    const flatWas = this.flatKey
    const sceneSector = scene.kind === 'some' ? scene.sector : scene.kind === 'sectors' ? scene.on : null
    this.links = null
    this.free = false
    this.few = []
    this.oxGoal.fill(0)
    this.oyGoal.fill(0)
    const find = (tickers: string[]) => tickers.map((t) => layout.index.get(t)).filter((i): i is number => i !== undefined)
    const company = scene.kind === 'found' || scene.kind === 'one' || scene.kind === 'run' || scene.kind === 'done' ? layout.index.get(scene.ticker) : undefined

    if (scene.kind === 'done' && company !== undefined) {
      this.flat(`done:${scene.rating}`, () => this.word(scene.rating), () => RATING[scene.rating.toLowerCase()] ?? PLAIN)
    } else if (scene.kind === 'run' && company !== undefined && scene.stage >= 2 && scene.of > 0) {
      const tone = scene.stopped === 'hold' ? HOLD : scene.stopped === 'bad' ? SELL : LIT
      const parts = Math.min(MOST_PARTS, scene.of)
      const done = Math.floor((Math.min(scene.part, scene.of) / scene.of) * parts)
      const key = `${scene.stage}:${parts}`
      if (scene.stage === 2) this.flat(key, () => pages(this.box, parts, this.n), (k) => (k < done ? tone : FAINT))
      else if (scene.stage === 3) this.flat(key, () => paragraphs(this.box, parts, this.n), (k) => (k < done ? tone : FAINT))
      else this.flat(`${key}:${done}`, () => checks(this.box, parts, done, this.n), (k) => (k < done ? tone : FAINT))
    } else if ((scene.kind === 'one' || scene.kind === 'run') && company !== undefined) {
      this.shape = 'near'
      const peers = peersOf(layout, scene.ticker).slice(0, NEAR)
      const tone = scene.kind === 'run' && scene.stopped !== 'no' ? (scene.stopped === 'hold' ? HOLD : SELL) : LIT
      const lit = scene.kind === 'run' && scene.of > 0 ? Math.round((scene.part / scene.of) * peers.length) : 0
      const place = new Map(peers.map((i, k) => [i, k]))
      const ring = this.ringRound(company, peers)
      for (let i = 0; i < this.n; i++) {
        const k = place.get(i)
        if (i === company) this.put(i, layout.home[i], 1.05, 46, tone, layout.companies[i].ticker)
        else if (k !== undefined) this.put(i, ring[k], 1, 21, k < lit ? tone : PLAIN, layout.companies[i].ticker)
        else this.put(i, layout.home[i], 1, this.dotSize(i) * 1.7, FAINT)
      }
      this.face(layout.home[company], 2.25)
      this.links = { from: peers, to: company, lit, tone }
    } else {
      this.shape = 'globe'
      const lit =
        scene.kind === 'some'
          ? new Set(find(scene.tickers))
          : scene.kind === 'found'
            ? new Set(find(scene.among))
            : scene.kind === 'sectors' && scene.on
              ? new Set(layout.companies.map((c, i) => (c.sector === scene.on ? i : -1)).filter((i) => i >= 0))
              : null
      // A list leaves every dot where it is and only lights its own, so the globe is the same
      // globe whichever is tried. The matches for what is typed stand out from it.
      const typing = scene.kind === 'found'
      const few = lit !== null && lit.size <= FEW
      for (let i = 0; i < this.n; i++) {
        const { ticker } = layout.companies[i]
        if (i === company) this.put(i, layout.home[i], 1.14, 27, LIT, ticker)
        else if (lit?.has(i) && typing) this.put(i, layout.home[i], 1.07, few ? 17 : this.r * 0.0125, LIT, few ? ticker : '')
        else if (lit?.has(i)) this.put(i, layout.home[i], 1, lit.size === this.n ? this.dotSize(i) : Math.max(this.dotSize(i), this.r * 0.0125), LIT)
        else this.put(i, layout.home[i], 1, this.dotSize(i), lit || scene.kind === 'none' ? FAINT : (this.ratings.get(ticker) ?? PLAIN))
      }
      const core = sceneSector ? layout.core.get(sceneSector) : undefined
      if (company !== undefined) this.face(layout.home[company], 1.03)
      else if (core) this.face(core, 1)
      else if (lit && lit.size <= 60) this.showAll([...lit])
      else {
        this.free = true
        cam.tm = 1
        if (Math.abs(cam.tb) > 0.35) cam.tb = -0.3
      }
      if (few && !typing) {
        this.few = [...lit]
        this.place()
      }
    }
    const said = caption(scene, layout.companies, this.ratings.size)
    this.gauge.goal = said.share
    this.gauge.text = said.text
    if (this.shape !== 'flat') this.flatKey = ''
    this.go(was !== this.shape || (this.shape === 'flat' && flatWas !== '' && flatWas.split(':')[0] !== this.flatKey.split(':')[0]))
  }

  // Up close, the peers stand in a ring round the company, each on the side it really lies: where
  // they are on the globe, the largest would cover each other and its name.
  private ringRound(company: number, peers: number[]): Vec[] {
    const { home } = this.layout
    const c = home[company]
    // Two directions along the ground there: across, and down.
    const flat = Math.hypot(c[0], c[2]) || 1
    const across: Vec = [c[2] / flat, 0, -c[0] / flat]
    const down: Vec = [-(c[1] * c[0]) / flat, flat, -(c[1] * c[2]) / flat]
    const side = (i: number) => Math.atan2(dot(home[i], down), dot(home[i], across))
    const order = [...peers].sort((a, b) => side(a) - side(b))
    const turn = order.length ? side(order[0]) : 0
    return peers.map((i) => {
      const a = turn + (order.indexOf(i) / order.length) * TURN
      const [x, y] = [Math.cos(a) * 0.32, Math.sin(a) * 0.32]
      const p: Vec = [c[0] + across[0] * x + down[0] * y, c[1] + across[1] * x + down[1] * y, c[2] + across[2] * x + down[2] * y]
      const long = Math.hypot(...p)
      return [p[0] / long, p[1] / long, p[2] / long]
    })
  }

  private look(a: number, b: number, m: number): void {
    // The short way round.
    this.cam.ta = a + Math.round((this.cam.a - a) / TURN) * TURN
    this.cam.tb = b
    this.cam.tm = m
  }

  private face(d: Vec, m: number): void {
    this.look(Math.atan2(-d[0], d[2]), Math.atan2(d[1], Math.hypot(d[0], d[2])), m)
  }

  // Turns so that as many of a short list as possible face you.
  private showAll(who: number[]): void {
    const { home } = this.layout
    let best = 0
    let most = -1
    for (let k = 0; k < 36; k++) {
      const a = (k / 36) * TURN
      let seen = 0
      for (const i of who) {
        const z = -home[i][0] * Math.sin(a) + home[i][2] * Math.cos(a)
        if (z > 0.1) seen += 1 + z * 0.3
      }
      if (seen > most) {
        most = seen
        best = a
      }
    }
    this.look(best, -0.15, 1)
  }

  // Where a short list's tickers go: on their own dots, or, where two would touch, as near to
  // them as there is room, inside the gauge. The ones facing you choose first.
  private place(): void {
    const { cam, layout, few } = this
    const there = { a: cam.ta, b: cam.tb, m: cam.tm }
    const set: [number, number][] = []
    const inside = this.ring - DISC - 4
    for (const { i, x, y } of few.map((i) => ({ i, p: this.on(layout.home[i], 1, there) })).sort((a, b) => b.p[2] - a.p[2]).map(({ i, p }) => ({ i, x: p[0], y: p[1] }))) {
      let best: [number, number] = [x, y]
      search: for (let away = 0; away <= this.ring * 2; away += 9)
        for (let k = 0; k < (away ? 16 : 1); k++) {
          const turn = (k / 16) * TURN
          const [lx, ly] = [x + Math.cos(turn) * away, y + Math.sin(turn) * away]
          if (Math.hypot(lx - this.cx, ly - this.cy) > inside || set.some(([u, v]) => Math.hypot(u - lx, v - ly) < DISC * 2 + 4)) continue
          best = [lx, ly]
          break search
        }
      set.push(best)
      this.oxGoal[i] = best[0] - x
      this.oyGoal[i] = best[1] - y
    }
  }

  // The flat pictures: each dot goes to the point nearest its own side of the page, and the ones
  // left over wait out of sight.
  private flat(key: string, make: () => Picture, toneOf: (part: number) => number): void {
    this.shape = 'flat'
    if (key !== this.flatKey) {
      this.flatKey = key
      this.picture = make()
      const { points } = this.picture
      const from = [...Array(this.n).keys()].sort((a, b) => this.sx[a] - this.sx[b] || this.sy[a] - this.sy[b])
      const to = points.map((_, k) => k).sort((a, b) => points[a][0] - points[b][0] || points[a][1] - points[b][1])
      this.where = new Int32Array(this.n).fill(-1)
      const gap = this.n / Math.max(1, to.length)
      to.slice(0, this.n).forEach((k, j) => (this.where[from[Math.min(this.n - 1, Math.floor(j * Math.max(1, gap)))]] = k))
    }
    const { points, size } = this.picture
    for (let i = 0; i < this.n; i++) {
      const p = this.where[i]
      if (p < 0) {
        const a = i * 2.39996
        this.put(i, [Math.cos(a) * 1.35, Math.sin(a) * 1.05, -0.5], 1, 0, FAINT)
        continue
      }
      const tone = toneOf(points[p][2])
      this.put(i, [(points[p][0] - this.cx) / this.r, (points[p][1] - this.cy) / this.r, tone === FAINT ? -0.02 : 0.08], 1, size, tone)
    }
    this.look(0, 0, 1)
  }
  private picture: Picture = { points: [], size: 0 }
  private where = new Int32Array(0)

  // The rating, spelled in dots: the word drawn once off screen, and points taken from inside it.
  private word(text: string): Picture {
    const w = Math.floor(this.box.w)
    const h = Math.floor(Math.min(this.box.h, this.box.w * 0.62))
    const off = document.createElement('canvas')
    off.width = w
    off.height = h
    const o = off.getContext('2d', { willReadFrequently: true })
    if (!o) return { points: [], size: 0 }
    const font = (size: number) => (o.font = `700 ${size}px ${this.ink.font}`)
    font(h)
    const wide = o.measureText(text).width
    if (wide > w) font((h * w) / wide)
    o.fillStyle = '#fff'
    o.textAlign = 'center'
    o.textBaseline = 'alphabetic'
    o.fillText(text, w / 2, h / 2 + o.measureText('H').actualBoundingBoxAscent / 2)
    const { data } = o.getImageData(0, 0, w, h)
    const take = (step: number) => {
      const out: Picture['points'] = []
      for (let y = step / 2; y < h; y += step) for (let x = step / 2; x < w; x += step) if (data[(Math.floor(y) * w + Math.floor(x)) * 4 + 3] > 120) out.push([x + this.box.x, y + this.box.y + (this.box.h - h) / 2, 0, 0])
      return out
    }
    // The closest spacing that still takes no more dots than there are companies.
    let [lo, hi] = [3, 40]
    for (let k = 0; k < 14; k++) {
      const mid = (lo + hi) / 2
      if (take(mid).length > this.n) lo = mid
      else hi = mid
    }
    return { points: take(hi), size: hi * 0.42 }
  }

  // ---------- moving ----------

  // Something changed: goes there, over time or, under Reduce motion or while the window can't be
  // seen, at once. `moved`: the dots change places, so they set off a little apart.
  private go(moved = false): void {
    if (this.w <= 0 || this.n === 0) return
    if (moved) for (let i = 0; i < this.n; i++) this.wait[i] = ((i * 37) % 100) / 800
    if (reduced() || this.fresh || document.hidden) {
      this.fresh = false
      this.stop()
      this.settle()
      this.draw()
      if (reduced() || document.hidden) return
    }
    if (this.frame) return
    this.last = performance.now()
    this.frame = requestAnimationFrame(this.step)
  }

  private settle(): void {
    const { cam, gauge, lens, lead } = this
    this.at.set(this.goal)
    this.speed.fill(0)
    this.wait.fill(0)
    this.size.set(this.sizeGoal)
    Object.assign(cam, { a: cam.ta, b: cam.tb, m: cam.tm, va: 0, vb: 0, vm: 0 })
    lens.on = lens.goal
    lead.on = lead.goal
    Object.assign(gauge, { share: gauge.goal, skin: this.shape === 'globe' ? 1 : 0 })
    this.project()
    this.chooseNames()
    this.disc.set(this.discGoal)
    this.ox.set(this.oxGoal)
    this.oy.set(this.oyGoal)
  }

  // The globe turns by itself at rest, while the window is in front and nobody is pointing at it.
  private turning(): boolean {
    return this.free && this.shape === 'globe' && !this.drag && this.near < 0 && this.lens.goal === 0 && document.hasFocus()
  }

  private readonly step = (t: number): void => {
    const dt = Math.min(0.034, Math.max(0, t - this.last) / 1000)
    this.last = t
    const moving = this.advance(dt)
    const turning = this.turning()
    if (turning) this.cam.ta += dt * 0.1
    // Only the slow turn: every other frame is plenty, and half the work.
    this.skipped = !moving && turning && !this.skipped
    if (!this.skipped) this.draw()
    this.frame = moving || turning ? requestAnimationFrame(this.step) : 0
  }

  // One frame on: whether anything but the slow turn still moves.
  private advance(dt: number): boolean {
    const { cam, gauge, lens, lead, at, speed, goal, size, sizeGoal, disc, discGoal, ox, oy, oxGoal, oyGoal } = this
    const h = dt / 2
    let on = this.drag !== null
    this.clock += dt * 1000
    // A spring per dot, just short of overshooting.
    const w = 10.5
    const c = 2 * 0.9 * w
    for (let i = 0; i < this.n; i++) {
      if (this.wait[i] > 0) {
        this.wait[i] -= dt
        on = true
        continue
      }
      let away = 0
      for (let j = i * 3; j < i * 3 + 3; j++) {
        for (let k = 0; k < 2; k++) {
          speed[j] += (w * w * (goal[j] - at[j]) - c * speed[j]) * h
          at[j] += speed[j] * h
        }
        away += Math.abs(goal[j] - at[j])
      }
      size[i] += (sizeGoal[i] - size[i]) * Math.min(1, dt * 10)
      if (away > 0.0006 || Math.abs(sizeGoal[i] - size[i]) > 0.04) on = true
    }
    const ease = (now: number, to: number, rate: number) => {
      const next = now + (to - now) * Math.min(1, dt * rate)
      if (Math.abs(to - next) <= 0.002) return to
      on = true
      return next
    }
    lens.on = ease(lens.on, lens.goal, 14)
    lead.on = ease(lead.on, lead.goal, 13)
    gauge.share = ease(gauge.share, gauge.goal, 9)
    gauge.skin = ease(gauge.skin, this.shape === 'globe' ? 1 : 0, 10)
    const k = 7.5
    const turning = this.turning()
    for (let n = 0; n < 2; n++) {
      cam.va += (k * k * (cam.ta - cam.a) - 2 * k * cam.va) * h
      cam.vb += (k * k * (cam.tb - cam.b) - 2 * k * cam.vb) * h
      cam.vm += (k * k * (cam.tm - cam.m) - 2 * k * cam.vm) * h
      cam.a += cam.va * h
      cam.b += cam.vb * h
      cam.m += cam.vm * h
    }
    // While it turns by itself, it is always a little behind where it is going.
    if (Math.abs(cam.ta - cam.a) > (turning ? 0.05 : 0.0008) || Math.abs(cam.tb - cam.b) + Math.abs(cam.tm - cam.m) > 0.0008) on = true
    this.project()
    this.chooseNames()
    for (let i = 0; i < this.n; i++) {
      disc[i] += (discGoal[i] - disc[i]) * Math.min(1, dt * 16)
      if (Math.abs(discGoal[i] - disc[i]) > 0.15) on = true
      else disc[i] = discGoal[i]
      ox[i] += (oxGoal[i] - ox[i]) * Math.min(1, dt * 10)
      oy[i] += (oyGoal[i] - oy[i]) * Math.min(1, dt * 10)
      if (Math.abs(oxGoal[i] - ox[i]) + Math.abs(oyGoal[i] - oy[i]) > 0.15) on = true
      else {
        ox[i] = oxGoal[i]
        oy[i] = oyGoal[i]
      }
    }
    // What is being fetched runs along the lines.
    if (this.links?.tone === LIT && this.links.lit > 0) on = true
    return on
  }

  // ---------- on the screen ----------

  // A point of the globe's own space: its x and y on the canvas, and how far toward you (−1 to 1).
  // `cam` is how it is turned: as it is now, unless told where it is going.
  private on(p: Vec, lift = 1, cam: { a: number; b: number; m: number } = this.cam): Vec {
    const [ca, sa, cb, sb] = [Math.cos(cam.a), Math.sin(cam.a), Math.cos(cam.b), Math.sin(cam.b)]
    const x = p[0] * ca + p[2] * sa
    const z = -p[0] * sa + p[2] * ca
    const y = p[1] * cb - z * sb
    const deep = p[1] * sb + z * cb
    const k = (this.r * cam.m * lift) / (1 - deep * lift * 0.24)
    return [this.cx + x * k, this.cy + y * k, deep]
  }

  private project(): void {
    const { cam, at, sx, sy, sz, lens } = this
    const [ca, sa, cb, sb] = [Math.cos(cam.a), Math.sin(cam.a), Math.cos(cam.b), Math.sin(cam.b)]
    const r = this.r * cam.m
    const reach = this.reach()
    const magnify = lens.on > 0.003 && this.shape === 'globe'
    for (let i = 0; i < this.n; i++) {
      const [px, py, pz] = [at[i * 3], at[i * 3 + 1], at[i * 3 + 2]]
      const x = px * ca + pz * sa
      const z = -px * sa + pz * ca
      const y = py * cb - z * sb
      const deep = py * sb + z * cb
      const k = r / (1 - deep * 0.24)
      sx[i] = this.cx + x * k
      sy[i] = this.cy + y * k
      sz[i] = deep
      if (!magnify || deep <= 0) continue
      const [dx, dy] = [sx[i] - lens.x, sy[i] - lens.y]
      const out = Math.hypot(dx, dy) / reach
      if (out >= 1 || out < 0.001) continue
      const m = 1 + (2.5 / (1.5 * out + 1) - 1) * lens.on * clamp(deep / 0.12, 0, 1)
      sx[i] = lens.x + dx * m
      sy[i] = lens.y + dy * m
    }
  }

  // Which companies have their ticker on: the one pointed at, then the largest first, as many as
  // fit without touching.
  private chooseNames(): void {
    const { discGoal, sx, sy, sz, lens, near, tag, tone } = this
    discGoal.fill(0)
    if (this.shape !== 'globe') return
    if (this.few.length) {
      for (const i of this.few) discGoal[i] = DISC
      return
    }
    const reach = this.reach()
    const set: [number, number, number][] = []
    let lit = 0
    for (let i = 0; i < this.n; i++) {
      if (tone[i] === LIT) lit++
      if (tag[i] && sz[i] > 0) set.push([sx[i], sy[i], this.size[i] * 1.2])
    }
    const add = (i: number, q: number) => {
      discGoal[i] = q
      set.push([sx[i], sy[i], q])
    }
    if (lens.goal > 0 && near >= 0 && !tag[near]) add(near, 32)
    // A list's own companies are named; at rest, those with a report keep just their colour.
    const listed = this.scene.kind !== 'rest' && this.scene.kind !== 'found' && lit <= 60
    for (const i of this.byWeight) {
      if (i === near || tag[i] || sz[i] < 0.06) continue
      const inside = lens.goal > 0 && Math.hypot(sx[i] - lens.x, sy[i] - lens.y) < reach * 0.97
      if (!inside && !(listed && tone[i] === LIT && sz[i] > 0.25)) continue
      const q = inside ? 22 : DISC
      if (sx[i] - q <= this.left + 4 || sx[i] + q >= this.w - 4) continue
      if (set.every(([x, y, p]) => Math.hypot(sx[i] - x, sy[i] - y) > p + q + 3)) add(i, q)
    }
  }

  private readInk(): void {
    const css = getComputedStyle(this.canvas)
    const v = (name: string) => css.getPropertyValue(name).trim()
    const quiet = v('--text2')
    this.ink = {
      dots: [quiet, quiet, v('--accent'), v('--hold'), v('--up'), v('--down')],
      text: v('--text'),
      sub: v('--text2'),
      on: v('--on-accent'),
      accent: v('--accent-rgb'),
      surface: v('--surface'),
      font: v('--ui') || 'system-ui',
      dark: document.documentElement.dataset.shade !== 'light'
    }
  }

  private circle(x: number, y: number, r: number): void {
    this.g!.beginPath()
    this.g!.arc(x, y, Math.max(0, r), 0, TURN)
  }

  private draw(): void {
    const { g } = this
    if (!g || this.w <= 0) return
    this.project()
    g.clearRect(0, 0, this.w, this.h)
    if (this.gauge.skin > 0.01) this.drawBall(g)
    if (this.shape !== 'flat') this.drawWebs(g)
    if (this.lens.on > 0.01) this.drawLens(g)
    this.drawDots(g)
    if (this.links) this.drawLinks(g)
    this.drawTags(g)
    if (this.shape === 'flat' && this.gauge.text) {
      this.font(g, 13.5, 500)
      g.fillStyle = this.ink.sub
      g.globalAlpha = 1 - this.gauge.skin
      g.fillText(this.gauge.text, this.box.x + this.box.w / 2, this.h - 40)
    }
    if (this.shape === 'globe') {
      this.drawDiscs(g)
      if (this.scene.kind === 'rest' || this.scene.kind === 'sectors') this.drawSectors(g)
    }
    g.globalAlpha = 1
    if (this.near >= 0) this.tell()
  }

  private font(g: CanvasRenderingContext2D, size: number, weight = 600): void {
    g.font = `${weight} ${size.toFixed(1)}px ${this.ink.font}`
    g.textAlign = 'center'
    g.textBaseline = 'middle'
  }

  // The globe's own body: a soft light on one side, its rim, and the gauge round it, which lights
  // the share of the S&P 500 in question.
  private drawBall(g: CanvasRenderingContext2D): void {
    const { cx, cy, ink, gauge, lens, lead, ring } = this
    const r = this.r * this.cam.m * 1.03
    const tint = (a: number) => `rgb(${ink.accent} / ${a})`
    g.globalAlpha = gauge.skin
    let light = g.createRadialGradient(cx - r * 0.36, cy - r * 0.46, r * 0.04, cx, cy, r)
    light.addColorStop(0, tint(0.17))
    light.addColorStop(0.6, tint(0.045))
    light.addColorStop(1, tint(0.08))
    g.fillStyle = light
    this.circle(cx, cy, r)
    g.fill()
    light = g.createRadialGradient(cx, cy, r * 0.88, cx, cy, r * 1.045)
    light.addColorStop(0, tint(0))
    light.addColorStop(0.7, tint(ink.dark ? 0.22 : 0.15))
    light.addColorStop(0.76, tint(0.06))
    light.addColorStop(1, tint(0))
    g.fillStyle = light
    this.circle(cx, cy, r * 1.045)
    g.fill()

    const lit = gauge.share > 0.0005 ? Math.max(1, gauge.share * TICKS) : 0
    for (const on of [false, true]) {
      g.beginPath()
      for (let i = 0; i < TICKS; i++) {
        if (i < lit !== on) continue
        const a = Math.PI / 2 + GAP + ((TURN - 2 * GAP) * (i + 0.5)) / TICKS
        const [c, s] = [Math.cos(a), Math.sin(a)]
        const long = on ? 9 : 5
        g.moveTo(cx + c * ring, cy + s * ring)
        g.lineTo(cx + c * (ring + long), cy + s * (ring + long))
      }
      g.strokeStyle = ink.dots[on ? LIT : PLAIN]
      g.lineWidth = on ? 2.2 : 1.2
      g.globalAlpha = gauge.skin * (on ? 1 : 0.3)
      g.stroke()
    }
    this.font(g, this.r > 200 ? 13.5 : 12, 500)
    g.fillStyle = ink.sub
    g.globalAlpha = gauge.skin * (1 - lens.on)
    g.fillText(gauge.text, cx, cy + ring + 3)

    // A line joins the row pointed at to its share of the gauge.
    const dy = lead.y - cy
    const end = Math.abs(dy) < ring ? cx - Math.sqrt(ring * ring - dy * dy) - 13 : 0
    if (lead.on <= 0.01 || end - lead.x <= 10) return
    const x = lead.x + (end - lead.x) * lead.on
    g.globalAlpha = gauge.skin * lead.on * 0.8
    g.strokeStyle = g.fillStyle = ink.dots[LIT]
    g.lineWidth = 1.2
    g.beginPath()
    g.moveTo(lead.x, lead.y)
    g.lineTo(x, lead.y)
    g.stroke()
    this.circle(x, lead.y, 3)
    g.fill()
  }

  // Drawn in five strengths, one path each, so 900 lines take five strokes.
  private drawWebs(g: CanvasRenderingContext2D): void {
    const { sx, sy, sz, at, tone, tag, ink } = this
    const groups: [number, number][][] = [[], [], [], [], []]
    for (const [i, j] of this.layout.web) {
      // Up close the peers have moved off the ground, and have lines of their own (drawLinks).
      if (this.shape === 'near' && (tag[i] || tag[j])) continue
      const deep = Math.min(sz[i], sz[j])
      if (deep < -0.05 || Math.min(sx[i], sx[j]) < this.left + 14) continue
      if ((at[i * 3] - at[j * 3]) ** 2 + (at[i * 3 + 1] - at[j * 3 + 1]) ** 2 + (at[i * 3 + 2] - at[j * 3 + 2]) ** 2 > 0.3) continue
      groups[tone[i] === LIT && tone[j] === LIT ? 4 : Math.min(3, Math.floor((deep + 0.05) * 4))].push([i, j])
    }
    groups.forEach((lines, k) => {
      if (lines.length === 0) return
      g.beginPath()
      for (const [i, j] of lines) {
        g.moveTo(sx[i], sy[i])
        g.lineTo(sx[j], sy[j])
      }
      const lit = k === 4
      g.strokeStyle = ink.dots[lit ? LIT : PLAIN]
      g.lineWidth = lit ? 1.2 : 0.8
      g.globalAlpha = (lit ? 0.5 : [0.05, 0.1, 0.16, 0.22][k]) * (this.shape === 'near' ? 0.6 : 1)
      g.stroke()
    })
  }

  private drawLens(g: CanvasRenderingContext2D): void {
    const { lens, ink } = this
    this.circle(lens.x, lens.y, this.reach() + 14)
    g.globalAlpha = lens.on
    g.fillStyle = `rgb(${ink.accent} / .07)`
    g.fill()
    g.strokeStyle = ink.dots[LIT]
    g.globalAlpha = lens.on * 0.55
    g.lineWidth = 1.2
    g.stroke()
  }

  // Dots fade toward the page's own column, so none is cut off by it.
  private edge(x: number): number {
    return clamp((x - this.left + 6) / 70, 0, 1)
  }

  private drawDots(g: CanvasRenderingContext2D): void {
    const { sx, sy, sz, size, tone, tag, disc, ox, oy, lens, ink, at, cx, cy } = this
    const ball = this.shape !== 'flat'
    const reach = this.reach()
    const r = this.r * this.cam.m
    // The far side first, then the near one, then the companies with a ticker on.
    for (const pass of [0, 1, 2])
      for (let i = 0; i < this.n; i++) {
        if ((sz[i] < 0 && ball ? 0 : tag[i] ? 2 : 1) !== pass || size[i] < 0.15 || (disc[i] > size[i] && !ox[i] && !oy[i])) continue
        const lit = tone[i] >= LIT
        const inside = lens.on > 0.003 && Math.hypot(sx[i] - lens.x, sy[i] - lens.y) < reach
        let a = this.edge(sx[i]) * (lit ? 1 : tag[i] ? 0.22 : ball ? 0.58 : 0.26)
        if (ball) a *= 0.13 + 0.87 * clamp((sz[i] + 1) / 2, 0, 1) ** 1.35
        // Lit from the upper left.
        if (ball && !lit) a *= clamp(0.94 - ((sx[i] - cx) * 0.3 + (sy[i] - cy) * 0.42) / r + sz[i] * 0.25, 0.45, 1.6)
        // Under the magnifier the far side goes, and the companies with no room for a name fade.
        if (inside) a *= sz[i] < 0 ? 1 - lens.on : disc[i] < 1 && !lit ? 1 - 0.55 * lens.on : 1
        if (a < 0.02) continue
        const q = size[i] * (ball ? 1 / (1 - sz[i] * 0.24) : 1) + (i === this.near && lens.goal === 0 ? 2.5 : 0)
        g.fillStyle = ink.dots[tone[i]]
        if (ball && lit && !tag[i]) {
          // A raised company stands on a thin line, so you can see where on the globe it belongs.
          if (!inside && at[i * 3] ** 2 + at[i * 3 + 1] ** 2 + at[i * 3 + 2] ** 2 > 1.04) {
            const foot = this.on(this.layout.home[i])
            g.globalAlpha = a * 0.5
            g.strokeStyle = ink.dots[tone[i]]
            g.lineWidth = 1
            g.beginPath()
            g.moveTo(foot[0], foot[1])
            g.lineTo(sx[i], sy[i])
            g.stroke()
          }
          if (sz[i] > 0) {
            g.globalAlpha = a * 0.2
            this.circle(sx[i], sy[i], q * 2.3)
            g.fill()
          }
        }
        g.globalAlpha = Math.min(1, a)
        this.circle(sx[i], sy[i], q)
        g.fill()
      }
  }

  // Up close: a line from each peer to the company, lit as its data comes in.
  private drawLinks(g: CanvasRenderingContext2D): void {
    const { sx, sy, ink } = this
    const { from, to, lit, tone } = this.links!
    from.forEach((i, k) => {
      const [ax, ay, bx, by] = [sx[i], sy[i], sx[to], sy[to]]
      const mx = (ax + bx) / 2 + (ay - by) * 0.16
      const my = (ay + by) / 2 - (ax - bx) * 0.16 - 14
      const on = k < lit
      g.globalAlpha = on ? 0.75 : 0.16
      g.strokeStyle = ink.dots[on ? tone : PLAIN]
      g.lineWidth = 1.4
      g.beginPath()
      g.moveTo(ax, ay)
      g.quadraticCurveTo(mx, my, bx, by)
      g.stroke()
      if (!on || tone !== LIT || reduced()) return
      const u = (this.clock / 1400 + k * 0.17) % 1
      g.globalAlpha = Math.sin(u * Math.PI)
      g.fillStyle = ink.text
      this.circle((1 - u) ** 2 * ax + 2 * u * (1 - u) * mx + u * u * bx, (1 - u) ** 2 * ay + 2 * u * (1 - u) * my + u * u * by, 2.6)
      g.fill()
    })
  }

  private drawTags(g: CanvasRenderingContext2D): void {
    const { sx, sy, sz, size, tag, tone, ink } = this
    for (let i = 0; i < this.n; i++) {
      if (!tag[i] || size[i] <= 12 || sz[i] <= -0.2) continue
      const q = size[i] / (1 - sz[i] * 0.24)
      const lit = tone[i] >= LIT
      g.globalAlpha = this.edge(sx[i])
      if (this.links) {
        // Over the lines that end on it.
        g.fillStyle = lit ? ink.dots[tone[i]] : `rgb(${ink.surface})`
        this.circle(sx[i], sy[i], q)
        g.fill()
      }
      this.font(g, Math.min(17, (q * 1.5) / Math.max(2.4, tag[i].length * 0.62)))
      g.fillStyle = lit ? ink.on : ink.text
      g.fillText(tag[i], sx[i], sy[i] + 0.5)
    }
  }

  // Named companies: a plain disc with the ticker, filled for the one pointed at, which goes last.
  private drawDiscs(g: CanvasRenderingContext2D): void {
    const { sx, sy, sz, ox, oy, disc, near, lens, ink, tone, few } = this
    const one = (i: number) => {
      const q = disc[i]
      if (q <= 5) return
      const hot = i === near && lens.goal > 0
      const [x, y] = [sx[i] + ox[i], sy[i] + oy[i]]
      // A short list's companies on the far side are named too, fainter.
      const a = clamp((q - 5) / 9, 0, 1) * (few.length && i !== near ? clamp(0.85 + sz[i], 0.55, 1) : 1)
      const { ticker } = this.layout.companies[i]
      const away = Math.hypot(ox[i], oy[i])
      if (away > q) {
        // Its ticker stands beside it: a thin line joins them.
        g.globalAlpha = a * 0.6
        g.strokeStyle = ink.dots[tone[i]]
        g.lineWidth = 1
        g.beginPath()
        g.moveTo(sx[i], sy[i])
        g.lineTo(x - (ox[i] / away) * q, y - (oy[i] / away) * q)
        g.stroke()
      }
      g.globalAlpha = a
      this.circle(x, y, q)
      g.fillStyle = hot ? ink.dots[LIT] : `rgb(${ink.surface})`
      g.fill()
      if (!hot) {
        const lit = tone[i] >= LIT
        g.globalAlpha = a * (lit ? 1 : 0.34)
        g.strokeStyle = ink.dots[tone[i]]
        g.lineWidth = lit ? 1.8 : 1
        g.stroke()
        g.globalAlpha = a
      }
      this.font(g, q * (ticker.length > 4 ? 0.52 : ticker.length > 3 ? 0.6 : 0.64))
      g.fillStyle = hot ? ink.on : ink.text
      g.fillText(ticker, x, y + 0.5)
    }
    if (few.length) for (const i of this.stacked()) if (i !== near) one(i)
    for (let i = 0; i < this.n; i++) if (i !== near && !few.includes(i)) one(i)
    if (near >= 0) one(near)
  }

  // The continents' names, on the side facing you; one gives way to the magnifier.
  private drawSectors(g: CanvasRenderingContext2D): void {
    const { scene, ink, lens } = this
    const picking = scene.kind === 'sectors'
    const on = scene.kind === 'sectors' ? scene.on : null
    this.font(g, 12.5, 500)
    for (const [sector, middle] of this.layout.core) {
      // The one picked is named in its row; its companies' tickers stand here instead.
      if (sector === on) continue
      const [x, y0, deep] = this.on(middle, 1.05)
      const y = y0 - this.r * 0.085
      const half = g.measureText(sector).width / 2
      const clear = Math.hypot(x - lens.x, y - lens.y) < this.reach() + half + 26 ? 1 - lens.on : 1
      const a = clamp((deep - (picking ? 0.12 : 0.42)) / 0.25, 0, 1) * clamp((x - half - this.left - 10) / 20, 0, 1) * clear * this.gauge.skin
      if (a < 0.05) continue
      g.globalAlpha = a
      g.beginPath()
      g.roundRect(x - half - 10, y - 13, half * 2 + 20, 26, 13)
      g.fillStyle = `rgb(${ink.surface} / .86)`
      g.fill()
      g.strokeStyle = `rgb(${ink.accent} / .4)`
      g.lineWidth = 1
      g.stroke()
      g.globalAlpha = a * (on ? 0.45 : 1)
      g.fillStyle = ink.text
      g.fillText(sector, x, y)
    }
  }
}

