// Where a line of an answer comes from: a small chip after it, which opens a pop-over with each
// source's own words, a link to the filing at SEC, or a way to the saved report.

import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'

import type { AskSource } from '../../shared/protocol'
import { sourceDate, sourceName } from './reading'

const EDGE = 12
const GAP = 6
// The window's top strip drags the window, so the pop-over never covers it.
const TOP_MIN = 56
const LINKS = 6

const secure = (url: string | null): url is string => /^https:\/\//.test(url ?? '')
// Sources carry marks for the report's own figures, which mean nothing here.
const plain = (text: string) => text.replace(/\{\{[^}]*\}\}/g, '').trim()

export function Chips({ ids, sources, onOpenReport }: { ids: string[]; sources: Record<string, AskSource>; onOpenReport: (reportId: string) => void }) {
  const [open, setOpen] = useState(false)
  const chip = useRef<HTMLButtonElement>(null)
  const list = ids.map((id) => sources[id]).filter(Boolean)
  if (list.length === 0) return null
  return (
    <>
      <button ref={chip} type="button" className={open ? 'achip on' : 'achip'} aria-haspopup="dialog" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        {list.length === 1 ? sourceName(list[0]) : `${list.length} sources`}
      </button>
      {open && <SourcePop at={chip.current!} list={list} onClose={() => setOpen(false)} onOpenReport={onOpenReport} />}
    </>
  )
}

function SourcePop({ at, list, onClose, onOpenReport }: { at: HTMLElement; list: AskSource[]; onClose: () => void; onOpenReport: (reportId: string) => void }) {
  const box = useRef<HTMLDivElement>(null)
  const close = useRef(onClose)
  close.current = onClose

  // Under its chip, or over it when there is no room below; again when a source opens or closes.
  const place = () => {
    const el = box.current
    if (!el) return
    const chip = at.getBoundingClientRect()
    const under = chip.bottom + GAP + el.offsetHeight < window.innerHeight - EDGE
    el.style.left = `${Math.max(EDGE, Math.min(chip.left, window.innerWidth - el.offsetWidth - EDGE))}px`
    el.style.top = `${under ? chip.bottom + GAP : Math.max(TOP_MIN, chip.top - el.offsetHeight - GAP)}px`
  }
  useLayoutEffect(() => {
    place()
    box.current?.focus({ preventScroll: true })
  }, [])

  useEffect(() => {
    const onDown = (e: PointerEvent) => {
      if (e.target instanceof Node && !box.current?.contains(e.target) && !at.contains(e.target)) close.current()
    }
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return
      e.preventDefault()
      e.stopPropagation()
      close.current()
      at.focus()
    }
    // The page moving under it would leave it pointing at nothing. Only a real move counts: the
    // last scroll from before the click can arrive after it.
    const from = at.getBoundingClientRect().top
    const onScroll = () => {
      if (Math.abs(at.getBoundingClientRect().top - from) > 2) close.current()
    }
    const onSize = () => close.current()
    document.addEventListener('pointerdown', onDown, true)
    document.addEventListener('keydown', onKey, true)
    document.addEventListener('scroll', onScroll, true)
    window.addEventListener('resize', onSize)
    return () => {
      document.removeEventListener('pointerdown', onDown, true)
      document.removeEventListener('keydown', onKey, true)
      document.removeEventListener('scroll', onScroll, true)
      window.removeEventListener('resize', onSize)
    }
  }, [at])

  const link = (url: string, text: string) => (
    <button type="button" className="link4" onClick={() => void window.tearsheet.openExternal(url)}>
      {text}
    </button>
  )
  return createPortal(
    <div ref={box} className="askpop" role="dialog" aria-label="Sources" tabIndex={-1}>
      {list.map((s) => (
        <details key={s.id} open={list.length === 1} onToggle={place}>
          <summary>
            <b>{s.title}</b> <small>{sourceDate(s.date)}</small>
          </summary>
          <p>{plain(s.text)}</p>
          {secure(s.url) && link(s.url, 'Open the filing at SEC')}
          {s.report_id && (
            <button type="button" className="link4" onClick={() => onOpenReport(s.report_id!)}>
              Open the report
            </button>
          )}
          {s.links
            .filter((l) => secure(l.url))
            .slice(0, LINKS)
            .map((l) => (
              <div key={l.id}>{link(l.url, l.text.slice(0, 80) || 'Filing')}</div>
            ))}
        </details>
      ))}
    </div>,
    document.body
  )
}
