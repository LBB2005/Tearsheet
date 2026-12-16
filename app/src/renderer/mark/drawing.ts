// The Tearsheet app icon ("Midnight"): a navy tile holding a white torn sheet, two pale lines of
// text and a rising blue line with a ring at its end. markSvg() builds the SVG as a string from
// the same shapes as app/build/icon/icon.svg, so the in-app mark and the Dock icon match. With
// `fill`, the line draws in over a dim track, which is how a report's 14 steps show their progress.

import { REPORT_STEPS, stepsBehind, type StepStates } from '../../shared/steps'

// Apple's continuous-corner icon square on the 1024 grid: a superellipse, exponent 5, 824 wide.
function squircle(cx = 512, cy = 512, size = 824, n = 5, steps = 200): string {
  const a = size / 2
  const points: string[] = []
  for (let i = 0; i < steps; i++) {
    const t = (i / steps) * Math.PI * 2
    const c = Math.cos(t)
    const s = Math.sin(t)
    const x = cx + a * Math.sign(c) * Math.pow(Math.abs(c), 2 / n)
    const y = cy + a * Math.sign(s) * Math.pow(Math.abs(s), 2 / n)
    points.push(`${x.toFixed(1)} ${y.toFixed(1)}`)
  }
  return `M${points.join('L')}Z`
}

const SQ = squircle()

// The sheet: eight torn teeth along the top, rounded at the bottom.
const SHEET = (() => {
  const teeth: string[] = []
  for (let i = 0; i <= 16; i++) teeth.push(`${300 + i * 26.5} ${i % 2 === 0 ? 268 : 232}`)
  return `M${teeth.join('L')}V752Q724 796 680 796H344Q300 796 300 752Z`
})()

const LINE = 'M352 692L440 620L512 652L600 540L672 470'

export interface MarkOptions {
  // 32 px and under: thicker strokes and no text lines, so the sheet still reads.
  small?: boolean
  // 0–1: how much of the line is drawn. Left out, the line is drawn in full.
  fill?: number
  // Prefix for the gradient and clip ids, so several marks on one page do not collide.
  id?: string
}

// The share of a report's 14 steps that are behind it (the same count the Dock progress bar uses).
export function fillForSteps(steps: StepStates): number {
  return stepsBehind(steps) / REPORT_STEPS.length
}

function chart(w: number, color: string, p: number | undefined, track: string): string {
  const base = `d="${LINE}" fill="none" stroke-width="${w}" stroke-linecap="round" stroke-linejoin="round"`
  if (p === undefined) return `<path ${base} stroke="${color}"/>`
  const offset = (1 - p).toFixed(3)
  return (
    `<path ${base} stroke="${track}"/>` +
    `<path class="mark-fill" ${base} pathLength="1" stroke="${color}" stroke-dasharray="1 1" stroke-dashoffset="${offset}"/>`
  )
}

// Keeps fill inside 0–1; anything that is not a number counts as 0.
const clamp01 = (p: number) => (Number.isFinite(p) ? Math.min(1, Math.max(0, p)) : 0)

export function markSvg(opts: MarkOptions): string {
  const { small = false } = opts
  const fill = opts.fill === undefined ? undefined : clamp01(opts.fill)
  const id = opts.id ?? 'mk'
  const w = small ? 60 : 36
  // The ring at the line's end is on once the line has reached it.
  const ring = fill === undefined || fill >= 1 ? `<circle cx="672" cy="470" r="${small ? 38 : 27}" fill="#FFFFFF" stroke="#1FA9E0" stroke-width="${small ? 26 : 15}"/>` : ''
  return (
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="100 100 824 824" width="824" height="824" aria-hidden="true">` +
    `<defs><clipPath id="${id}-c"><path d="${SQ}"/></clipPath>` +
    `<linearGradient id="${id}-b" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#24365F"/><stop offset="1" stop-color="#101B36"/></linearGradient>` +
    `<linearGradient id="${id}-l" gradientUnits="userSpaceOnUse" x1="352" y1="692" x2="672" y2="470"><stop offset="0" stop-color="#2350D2"/><stop offset="1" stop-color="#1FA9E0"/></linearGradient>` +
    `<filter id="${id}-s" x="-30%" y="-30%" width="160%" height="160%"><feDropShadow dx="0" dy="24" stdDeviation="26" flood-color="#000814" flood-opacity=".45"/></filter>` +
    `<linearGradient id="${id}-r" gradientUnits="userSpaceOnUse" x1="0" y1="100" x2="0" y2="924"><stop offset="0" stop-color="#FFFFFF" stop-opacity=".35"/><stop offset=".3" stop-color="#FFFFFF" stop-opacity="0"/><stop offset=".85" stop-color="#000000" stop-opacity="0"/><stop offset="1" stop-color="#000000" stop-opacity=".3"/></linearGradient></defs>` +
    `<g clip-path="url(#${id}-c)"><rect width="1024" height="1024" fill="url(#${id}-b)"/>` +
    `<path filter="url(#${id}-s)" d="${SHEET}" fill="#FFFFFF" stroke-linejoin="round"/>` +
    (small ? '' : `<rect x="352" y="326" width="184" height="28" rx="14" fill="#C7D2E8"/><rect x="352" y="376" width="122" height="28" rx="14" fill="#DEE5F2"/>`) +
    chart(w, `url(#${id}-l)`, fill, 'rgba(35,80,210,.16)') +
    ring +
    `<path d="${SQ}" fill="none" stroke="url(#${id}-r)" stroke-width="10"/></g></svg>`
  )
}
