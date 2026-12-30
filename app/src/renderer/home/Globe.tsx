// The globe beside the New report page and the run view: every company in the S&P 500 as a dot,
// the sectors as its continents (globeDraw.ts draws it, globeScene.ts says what it shows). Point
// at it to magnify the companies there, press one to pick it, drag to turn it. It is a picture of
// what the page's own field, lists and plan say, so a screen reader leaves it out and the keyboard
// needs nothing from it. In a narrow window it isn't there (home.css), and the page is as wide as
// it was.

import { useCallback, useEffect, useLayoutEffect, useRef, useState, type PointerEvent } from 'react'

import type { CompanyRow, GroupCompany, LineGroups } from '../../shared/protocol'
import { shortDate } from '../nav'
import { GlobeDrawing, type Spot } from './globeDraw'
import type { Scene } from './globeScene'
import { kept } from './kept'

// The quick adds and their companies: asked for as the page opens, and again when `again` changes
// (a report was written or deleted). null waits: the page doesn't know its reports yet. Until the
// answer is in, the last one stands (kept.ts).
export function useLineGroups(again: string | null = ''): LineGroups | null {
  const [groups, setGroups] = useState<LineGroups | null>(() => kept().groups ?? null)
  useEffect(() => {
    if (again === null) return
    let live = true
    void window.tearsheet.lineGroups().then((r) => {
      if (!r.ok || !r.result) return
      kept().groups = r.result
      if (live) setGroups(r.result)
    })
    return () => {
      live = false
    }
  }, [again])
  return groups
}

const NONE: GroupCompany[] = []

export interface GlobeProps {
  companies: GroupCompany[] | undefined
  // The companies with a report, for the dots' colours and the name under the pointer.
  reports: CompanyRow[]
  scene: Scene
  // The row pointed at: a line joins it to the gauge.
  lead?: HTMLElement | null
  // A company was pressed. Without it (a report is being written) the globe is only looked at.
  onPick?: (company: GroupCompany) => void
}

export function Globe({ companies = NONE, reports, scene, lead = null, onPick }: GlobeProps) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const tip = useRef<HTMLDivElement>(null)
  const drawing = useRef<GlobeDrawing | null>(null)
  const [near, setNear] = useState<GroupCompany | null>(null)

  const onNear = useCallback((spot: Spot | null) => {
    setNear(spot?.company ?? null)
    const el = tip.current
    const wide = canvas.current?.clientWidth ?? 0
    if (!el || !spot) return
    const half = el.offsetWidth / 2 + 10
    el.style.transform = `translate(${Math.max(half, Math.min(wide - half, spot.x))}px, ${spot.y}px) translate(-50%, -50%)`
  }, [])

  useLayoutEffect(() => {
    const el = canvas.current
    // The page's own column comes right after the globe. It is read here, not handed in as a ref:
    // refs of later elements aren't set yet when this runs.
    const side = el?.closest('.globe')?.nextElementSibling
    if (!el || !side) return
    const globe = new GlobeDrawing(el, onNear)
    drawing.current = globe
    const pane = el.closest<HTMLElement>('.pagebody') ?? el.parentElement!
    // The canvas is as tall as the page's window, however long the page is (home.css keeps it in
    // place as the page scrolls).
    const fit = () => {
      el.style.height = `${pane.clientHeight}px`
      const box = side.getBoundingClientRect()
      globe.resize(el.clientWidth, pane.clientHeight, box.right - el.getBoundingClientRect().left)
    }
    fit()
    const sizes = new ResizeObserver(fit)
    sizes.observe(pane)
    sizes.observe(side)
    // The look (Appearance) sets its colours on <html>.
    const look = new MutationObserver(() => globe.recolour())
    look.observe(document.documentElement, { attributes: true, attributeFilter: ['style', 'data-shade'] })
    const wake = () => globe.wake()
    window.addEventListener('focus', wake)
    document.addEventListener('visibilitychange', wake)
    // The names are drawn in the app's own font, which may still be loading as the app opens.
    void document.fonts?.ready.then(() => globe.recolour())
    return () => {
      globe.stop()
      drawing.current = null
      sizes.disconnect()
      look.disconnect()
      window.removeEventListener('focus', wake)
      document.removeEventListener('visibilitychange', wake)
    }
  }, [onNear])

  // Drawn again only when one of these really changes, not each time the page renders.
  const rated = JSON.stringify(reports.map((r) => [r.ticker, r.rating]))
  useLayoutEffect(() => drawing.current?.setCompanies(companies, new Map(JSON.parse(rated) as [string, string | null][])), [companies, rated])
  const said = JSON.stringify(scene)
  useLayoutEffect(() => drawing.current?.setScene(JSON.parse(said) as Scene), [said])
  useLayoutEffect(() => {
    const el = canvas.current
    if (!lead || !el) return drawing.current?.setLead(null)
    const [row, mine] = [lead.getBoundingClientRect(), el.getBoundingClientRect()]
    drawing.current?.setLead({ x: row.right - mine.left + 9, y: row.top - mine.top + row.height / 2 })
  }, [lead, said])

  const spot = (e: PointerEvent<HTMLCanvasElement>): [number, number] => {
    const box = e.currentTarget.getBoundingClientRect()
    return [e.clientX - box.left, e.clientY - box.top]
  }
  const report = near ? reports.find((r) => r.ticker === near.ticker) : undefined

  return (
    <div className="globe" aria-hidden="true">
      <canvas
        ref={canvas}
        className={near && onPick ? 'pick' : undefined}
        // A press on the globe keeps the cursor in the field.
        onMouseDown={(e) => e.preventDefault()}
        onPointerDown={(e) => {
          if (e.button !== 0) return
          e.currentTarget.setPointerCapture(e.pointerId)
          drawing.current?.down(...spot(e))
        }}
        onPointerMove={(e) => drawing.current?.move(...spot(e))}
        onPointerUp={() => {
          const company = drawing.current?.up()
          if (company) onPick?.(company)
        }}
        onPointerCancel={() => drawing.current?.cancel()}
        onPointerLeave={() => drawing.current?.leave()}
      />
      <div ref={tip} className="gtip" hidden={!near}>
        {near && (
          <>
            <b>{near.ticker}</b> {near.name}
            <small>{!report ? 'No report yet' : near.groups.includes('rest') ? 'Unfinished report' : (report.rating ?? `Report from ${shortDate(report.report_date)}`)}</small>
          </>
        )}
      </div>
    </div>
  )
}
