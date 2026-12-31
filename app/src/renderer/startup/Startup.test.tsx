// The start-up globe on screen: that it draws while the engine starts, leaves when the app is
// there, and is never left over the window. Frames are run by hand; a test window draws none.

import { act, render } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, test, vi } from 'vitest'

import { OPEN_TAKES_S } from './scene'
import { Startup } from './Startup'

let frames = new Map<number, FrameRequestCallback>()
let clock = 0
let drawn: { fill: string; alpha: number; size: number }[] = []

const brush = {
  globalAlpha: 1,
  fillStyle: '',
  setTransform: vi.fn(),
  clearRect: vi.fn(),
  fillRect: vi.fn((_x: number, _y: number, size: number) => {
    drawn.push({ fill: brush.fillStyle, alpha: brush.globalAlpha, size })
  })
}

// Runs the frames asked for, a sixtieth of a second apart.
function play(seconds: number) {
  for (let i = 0; i < Math.ceil(seconds * 60) && frames.size; i++) {
    const due = [...frames.values()]
    frames = new Map()
    clock += 1000 / 60
    drawn = []
    act(() => due.forEach((frame) => frame(clock)))
  }
}

const canvas = (box: HTMLElement) => box.querySelector('canvas')

beforeEach(() => {
  let next = 0
  frames = new Map()
  clock = 0
  drawn = []
  vi.stubGlobal('requestAnimationFrame', (frame: FrameRequestCallback) => {
    frames.set(++next, frame)
    return next
  })
  vi.stubGlobal('cancelAnimationFrame', (id: number) => void frames.delete(id))
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(brush as unknown as CanvasRenderingContext2D)
  const root = document.documentElement
  root.style.setProperty('--text', '#111111')
  root.style.setProperty('--accent', '#2255ee')
  root.style.setProperty('--dim', '#888888')
})

afterEach(() => {
  vi.useRealTimers()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  document.documentElement.removeAttribute('data-shade')
  document.documentElement.removeAttribute('style')
})

describe('the start-up globe on screen', () => {
  test('is a picture only, and its globe is in the look’s accent while it waits', () => {
    const { container } = render(<Startup state="waiting" />)
    expect(canvas(container)).toHaveAttribute('aria-hidden', 'true')
    expect(canvas(container)).toHaveClass('startup')
    play(0.3)
    expect(drawn.length).toBeGreaterThan(1500)
    // All but the few dots that are the sheet's writing and the line's ring.
    const accent = drawn.filter((d) => d.fill === '#2255ee')
    expect(accent.length / drawn.length).toBeGreaterThan(0.9)
  })

  test.each([
    ['dark', 1],
    ['light', 0.3]
  ])('the sheet’s paper is white dots on a dark look and faint ink on a light one (%s)', (shade, alpha) => {
    document.documentElement.setAttribute('data-shade', shade)
    render(<Startup state="waiting" />)
    play(2)
    const inked = drawn.filter((d) => d.fill === '#111111' && d.size >= 3.8)
    const paper = inked.filter((d) => Math.abs(d.alpha - alpha) < 0.005)
    expect(paper.length).toBeGreaterThan(500)
    // Only the middle of the line's ring is drawn any other way.
    expect(inked.length - paper.length).toBeLessThan(20)
  })

  test('flies past when the app opens, then is gone and stops drawing', () => {
    const { container, rerender } = render(<Startup state="waiting" />)
    play(0.3)
    rerender(<Startup state="open" />)
    expect(canvas(container)).toHaveClass('startup', 'out')
    play(OPEN_TAKES_S + 0.2)
    expect(canvas(container)).toBeNull()
    expect(frames.size).toBe(0)
  })

  test('is gone after two seconds even if the window drew no frames', () => {
    vi.useFakeTimers()
    const { container, rerender } = render(<Startup state="waiting" />)
    rerender(<Startup state="open" />)
    expect(canvas(container)).not.toBeNull()
    act(() => void vi.advanceTimersByTime(2000))
    expect(canvas(container)).toBeNull()
  })

  test('is not there when the engine can’t start, and plays again on Try again', () => {
    const { container, rerender } = render(<Startup state="waiting" />)
    rerender(<Startup state="failed" />)
    expect(canvas(container)).toBeNull()
    expect(frames.size).toBe(0)
    rerender(<Startup state="waiting" />)
    expect(canvas(container)).not.toBeNull()
    expect(frames.size).toBe(1)
  })

  test('where nothing can be drawn it asks for no frames', () => {
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(null)
    render(<Startup state="waiting" />)
    expect(frames.size).toBe(0)
  })
})
