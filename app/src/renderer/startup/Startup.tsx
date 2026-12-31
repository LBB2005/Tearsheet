// Plays while the engine starts: dots gather into a globe, become the icon's sheet, and fly past
// as the app opens (scene.ts). It is a clear sheet over the whole window, so the look's own
// background shows through it, clicks go to what is under it, and the app is there, fading in,
// from the first frame of the way out (startup.css). It never holds the app back.
//
// With Reduce motion, or Animations Off, it isn't there: the window shows the still mark instead
// (App.tsx, `.boot`). It is a picture only; the words are the window's.

import './startup.css'

import { useEffect, useLayoutEffect, useRef, useState } from 'react'

import { DOTS, OPEN_TAKES_S, place, type DotKind } from './scene'

// waiting: for the engine's first answer. open: the app is there. failed: the window says why not.
export type StartupState = 'waiting' | 'open' | 'failed'

// The clock runs at most this much per frame, so a busy moment (the first page drawing) slows the
// dots down rather than skipping what they were doing.
const FRAME_MAX_S = 0.034
// Gone by then even if the window drew no frames (it opened behind others).
const GONE_AFTER_MS = 2000

function colours(): Record<DotKind | 'globe', string> & { light: boolean } {
  const css = getComputedStyle(document.documentElement)
  const v = (name: string) => css.getPropertyValue(name).trim()
  return {
    paper: v('--text'),
    ring: v('--text'),
    line: v('--accent'),
    text: v('--dim'),
    globe: v('--accent'),
    light: document.documentElement.getAttribute('data-shade') === 'light'
  }
}

export function Startup({ state }: { state: StartupState }) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const open = useRef(false)
  const [gone, setGone] = useState(false)
  useLayoutEffect(() => {
    open.current = state === 'open'
  }, [state])

  // Try again plays it from the start.
  useEffect(() => {
    if (state === 'waiting') setGone(false)
    if (state !== 'open') return
    const timer = window.setTimeout(() => setGone(true), GONE_AFTER_MS)
    return () => window.clearTimeout(timer)
  }, [state])

  const shown = state !== 'failed' && !gone
  useEffect(() => {
    const el = canvas.current
    const g = el?.getContext('2d')
    if (!shown || !el || !g) return
    const ink = colours()
    let [t, opening, last, frame] = [0, 0, 0, 0]
    const draw = (now: number) => {
      const step = last ? Math.min(FRAME_MAX_S, (now - last) / 1000) : 0
      last = now
      t += step
      if (open.current) opening += step / OPEN_TAKES_S
      if (opening >= 1) return setGone(true)
      const dpr = window.devicePixelRatio || 1
      const [w, h] = [Math.round(el.clientWidth * dpr), Math.round(el.clientHeight * dpr)]
      if (el.width !== w || el.height !== h) [el.width, el.height] = [w, h]
      const k = Math.min(w / 1280, h / 840)
      g.setTransform(1, 0, 0, 1, 0, 0)
      g.clearRect(0, 0, w, h)
      g.setTransform(k, 0, 0, k, w / 2, h / 2)
      for (const dot of DOTS) {
        const p = place(dot, t, opening)
        if (!p) continue
        // The sheet's paper is white dots on a dark look, and faint ink on a light one. On the
        // globe (small dots) every dot is the look's accent.
        const paper = p.size >= 3.8 && dot.kind === 'paper'
        g.globalAlpha = paper && ink.light ? p.alpha * 0.3 : p.alpha
        g.fillStyle = dot.kind === 'paper' && !paper ? ink.globe : ink[dot.kind]
        g.fillRect(p.x - p.size / 2, p.y - p.size / 2, p.size, p.size)
      }
      frame = requestAnimationFrame(draw)
    }
    frame = requestAnimationFrame(draw)
    return () => cancelAnimationFrame(frame)
  }, [shown])

  return shown ? <canvas ref={canvas} className={state === 'open' ? 'startup out' : 'startup'} aria-hidden="true" /> : null
}
