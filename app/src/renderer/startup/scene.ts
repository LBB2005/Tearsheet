// The start-up picture as numbers: some 2,000 dots that gather into a turning globe, then lay
// themselves out as the torn sheet of the icon (mark/drawing.ts), and fly past when the app opens.
// Startup.tsx draws them. Nothing here touches the page, so where each dot is can be tested.
//
// The app never waits for this: `opening` can start at any moment, from whatever shape the dots
// are in. A long wait goes back and forth between the globe and the sheet.

// What a dot is on the sheet: paper, the middle of the line's ring, the line, or a line of text.
export type DotKind = 'paper' | 'ring' | 'line' | 'text'

export interface Dot {
  kind: DotKind
  // On the sheet, in the icon's own 1024 grid, from its middle.
  sheet: [number, number]
  // On the globe, one from its middle.
  globe: [number, number, number]
  // Where it comes in from.
  from: [number, number, number]
  // 0-1: how late it moves, so the sheet fills in from the left.
  late: number
}

export interface Placed {
  // From the middle of the window, in a window 1280 x 840.
  x: number
  y: number
  size: number
  alpha: number
}

// When the globe starts to become the sheet, how long that takes, and one round of a long wait.
export const SHEET_FROM_S = 0.7
export const SHEET_TAKES_S = 0.75
const ROUND_S = 5.2
const BACK_FROM_S = 3.6
const BACK_TAKES_S = 0.8
// How long the dots take to fly past once the app is there.
export const OPEN_TAKES_S = 0.65

const GLOBE_R = 215
const SHEET_SCALE = 0.62
const TURN = 0.9
const EYE = 900

const LINE: [number, number][] = [[352, 692], [440, 620], [512, 652], [600, 540], [672, 470]]

const clamp = (x: number) => Math.min(1, Math.max(0, x))
const mix = (a: number, b: number, k: number) => a + (b - a) * k
const span = (t: number, from: number, to: number) => clamp((t - from) / (to - from))
const settle = (x: number) => 1 - (1 - x) ** 4
const glide = (x: number) => (x < 0.5 ? 8 * x ** 4 : 1 - (-2 * x + 2) ** 4 / 2)

function toLine(x: number, y: number): number {
  let best = Infinity
  for (let i = 1; i < LINE.length; i++) {
    const [ax, ay] = LINE[i - 1]
    const [bx, by] = LINE[i]
    const k = clamp(((x - ax) * (bx - ax) + (y - ay) * (by - ay)) / ((bx - ax) ** 2 + (by - ay) ** 2))
    best = Math.min(best, Math.hypot(x - mix(ax, bx, k), y - mix(ay, by, k)))
  }
  return best
}

function kindAt(x: number, y: number): DotKind {
  const end = Math.hypot(x - 672, y - 470)
  if (end < 17) return 'ring'
  if (end < 36 || toLine(x, y) < 18) return 'line'
  if ((x > 352 && x < 536 && y > 326 && y < 354) || (x > 352 && x < 474 && y > 376 && y < 404)) return 'text'
  return 'paper'
}

// The same scatter every time the app opens.
function scatter(seed: number): () => number {
  let s = seed
  return () => {
    s = (s * 16807) % 2147483647
    return s / 2147483647
  }
}

export const DOTS: Dot[] = (() => {
  const at: [number, number][] = []
  for (let y = 238; y < 794; y += 10.4) {
    for (let x = 306; x < 722; x += 10.4) {
      // Eight torn teeth along the top.
      if (y >= 232 + 36 * Math.abs(((x - 300) % 53) / 26.5 - 1)) at.push([x, y])
    }
  }
  const random = scatter(77)
  return at.map(([x, y], i) => {
    // Neighbours on the sheet come from all over the globe.
    const j = (i * 797) % at.length
    const up = 1 - (2 * (j + 0.5)) / at.length
    const r = Math.sqrt(1 - up * up)
    const a = j * 2.39996
    return {
      kind: kindAt(x, y),
      sheet: [x - 512, y - 514],
      globe: [r * Math.cos(a), up, r * Math.sin(a)],
      from: [(random() - 0.5) * 3.6, (random() - 0.5) * 3, (random() - 0.5) * 3],
      late: ((x - 300) / 424) * 0.6 + random() * 0.4
    }
  })
})()

// 0 is the globe, 1 the sheet.
export function sheetness(t: number): number {
  if (t < SHEET_FROM_S) return 0
  const round = (t - SHEET_FROM_S) % ROUND_S
  if (round < SHEET_TAKES_S) return round / SHEET_TAKES_S
  return 1 - span(round, BACK_FROM_S, BACK_FROM_S + BACK_TAKES_S)
}

// Where a dot is `t` seconds in, `opening` (0-1) of the way out. null: it is behind the eye.
export function place(dot: Dot, t: number, opening: number): Placed | null {
  const come = settle(span(t, -0.25 + dot.late * 0.2, 0.5 + dot.late * 0.25))
  const flat = glide(clamp(sheetness(t) * 1.6 - dot.late * 0.6))
  const [c, s] = [Math.cos(t * TURN), Math.sin(t * TURN)]
  const gx = mix(dot.from[0], dot.globe[0], come)
  const gy = mix(dot.from[1], dot.globe[1], come)
  const gz = mix(dot.from[2], dot.globe[2], come)
  const out = 1 + 2.6 * opening ** 3
  const x = mix((gx * c - gz * s) * GLOBE_R, dot.sheet[0] * SHEET_SCALE, flat) * out
  const y = mix(gy * GLOBE_R, dot.sheet[1] * SHEET_SCALE, flat) * out
  const z = mix((gx * s + gz * c) * GLOBE_R, 0, flat) + opening ** 2 * 420 * (dot.late + 0.3)
  if (z >= EYE) return null
  const near = EYE / (EYE - z)
  return {
    x: x * near,
    y: y * near,
    size: mix(2.5, 5.1, flat) * near,
    alpha: mix(Math.min(1, Math.max(0.1, 0.5 + z / 330)) * come, 1, flat) * (1 - opening)
  }
}
