// A number that counts to its new value in about a quarter of a second, easing out, for the plan's
// tiles. Under Reduce motion or Animations Off it just changes (motion.ts).

import { useEffect, useRef, useState } from 'react'

import { reduced } from '../motion'

const MS = 260
const easeOut = (t: number) => 1 - (1 - t) ** 3

export function Count({ value }: { value: number }) {
  const [shown, setShown] = useState(() => (reduced() ? value : 0))
  const now = useRef(shown)
  useEffect(() => {
    const from = now.current
    const show = (n: number) => {
      now.current = n
      setShown(n)
    }
    if (from === value) return
    if (reduced()) return show(value)
    let frame = 0
    let start: number | null = null
    const step = (t: number) => {
      start ??= t
      const k = Math.min(1, (t - start) / MS)
      show(Math.round(from + (value - from) * easeOut(k)))
      if (k < 1) frame = requestAnimationFrame(step)
    }
    frame = requestAnimationFrame(step)
    // A window that isn't drawn gets no frames, so the number is set outright after the time is up,
    // and a frame that comes late doesn't start the count again.
    const timer = window.setTimeout(() => {
      cancelAnimationFrame(frame)
      show(value)
    }, MS + 100)
    return () => {
      cancelAnimationFrame(frame)
      window.clearTimeout(timer)
    }
  }, [value])
  return <>{shown.toLocaleString('en-US')}</>
}
