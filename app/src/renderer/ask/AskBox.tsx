// Where a question is typed: the words, Fast or In depth, the ready-made questions (Skills) with
// the companies they need, and Ask, which is Stop while this chat's answer is being written.
// Return asks and ⇧Return starts a new line.

import { useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent, type RefObject } from 'react'

import type { AskSkill, SearchHit } from '../../shared/protocol'
import type { Asked } from './turns'
import type { Draft } from './useAsk'

const HITS = 5
const TALLEST = 150

export interface AskBoxProps {
  draft: { current: Draft }
  skills: AskSkill[]
  // This chat's answer is being written: Ask becomes Stop.
  answering: boolean
  field: RefObject<HTMLTextAreaElement>
  onAsk: (asked: Asked, shown: string) => void
  onStop: () => void
  // Something the box needs first ("Choose a company first."), or null once it is put right.
  onSay: (text: string | null) => void
  onMode: (mode: Draft['mode']) => void
}

const SEND = 'M12 19V5M5 12l7-7 7 7'
const STOP = 'M7 7h10v10H7z'

export function AskBox({ draft, skills, answering, field, onAsk, onStop, onSay, onMode }: AskBoxProps) {
  const [box, setBox] = useState(draft.current)
  const change = (part: Partial<Draft>) => {
    draft.current = { ...draft.current, ...part }
    setBox(draft.current)
    onSay(null)
  }
  const [menu, setMenu] = useState(false)
  const skill = skills.find((s) => s.id === box.skill) ?? null

  // As tall as its words, up to a point.
  useLayoutEffect(() => {
    const el = field.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${Math.min(el.scrollHeight, TALLEST)}px`
  }, [box.text, field])

  const pickSkill = (id: string | null) => {
    setMenu(false)
    change({ skill: id, picked: [] })
    const next = skills.find((s) => s.id === id)
    // With companies to choose, their field takes the cursor (Companies).
    if (!next || next.most === 0) field.current?.focus()
  }

  const ask = () => {
    if (answering) return
    const text = box.text.trim()
    if (!skill && !text) return onSay('Type a question first.')
    if (skill && box.picked.length < skill.least) return onSay(skill.least === 1 ? 'Choose a company first.' : `Choose at least ${skill.least} companies.`)
    const shown = skill ? [skill.title, box.picked.map((c) => c.ticker).join(', '), text].filter(Boolean).join(': ') : text
    onAsk({ question: text, mode: box.mode, ...(skill ? { skill: skill.id, ciks: box.picked.map((c) => c.cik) } : {}) }, shown)
  }

  const placeholder = !skill ? 'Ask a question' : (skill.subject ?? (skill.most === 0 ? 'Press Return to ask' : 'Anything to add (optional)'))
  return (
    <form
      className="abox"
      onSubmit={(e) => {
        e.preventDefault()
        if (answering) onStop()
        else ask()
      }}
    >
      {skill && <Companies key={skill.id} skill={skill} picked={box.picked} field={field} onPicked={(picked) => change({ picked })} onCancel={() => pickSkill(null)} />}
      <textarea
        ref={field}
        rows={1}
        aria-label="Your question"
        placeholder={placeholder}
        maxLength={2000}
        value={box.text}
        onChange={(e) => change({ text: e.target.value })}
        onKeyDown={(e) => {
          if (e.key !== 'Enter' || e.shiftKey || e.nativeEvent.isComposing) return
          e.preventDefault()
          ask()
        }}
      />
      <div className="ctl">
        <div className="mode" role="group" aria-label="How far to look">
          {(['fast', 'depth'] as const).map((mode) => (
            <button
              key={mode}
              type="button"
              aria-pressed={box.mode === mode}
              title={mode === 'fast' ? 'From what is saved on this Mac' : 'Also checks SEC for new filings, and checks the answer a second time'}
              onClick={() => {
                change({ mode })
                onMode(mode)
              }}
            >
              {mode === 'fast' ? 'Fast' : 'In depth'}
            </button>
          ))}
        </div>
        <button type="button" className="skills" aria-haspopup="menu" aria-expanded={menu} disabled={skills.length === 0} onClick={() => setMenu((m) => !m)}>
          Skills
        </button>
        <button type="submit" className="go" aria-label={answering ? 'Stop' : 'Ask'} title={answering ? 'Stop' : 'Ask (↩)'}>
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <path d={answering ? STOP : SEND} fill={answering ? 'currentColor' : 'none'} />
          </svg>
        </button>
      </div>
      {menu && <Skills skills={skills} onPick={pickSkill} onClose={() => setMenu(false)} />}
    </form>
  )
}

function Skills({ skills, onPick, onClose }: { skills: AskSkill[]; onPick: (id: string) => void; onClose: () => void }) {
  const box = useRef<HTMLDivElement>(null)
  const close = useRef(onClose)
  close.current = onClose
  const opener = useRef(document.activeElement)
  useEffect(() => {
    box.current?.querySelector('button')?.focus()
    const onDown = (e: PointerEvent) => {
      const at = e.target
      if (at instanceof Element && !box.current?.contains(at) && !at.closest('.abox .skills')) close.current()
    }
    document.addEventListener('pointerdown', onDown, true)
    return () => document.removeEventListener('pointerdown', onDown, true)
  }, [])
  const onKey = (e: KeyboardEvent) => {
    const items = [...(box.current?.querySelectorAll('button') ?? [])]
    const i = items.indexOf(document.activeElement as HTMLButtonElement)
    const to = { ArrowDown: i + 1, ArrowUp: i - 1, Home: 0, End: items.length - 1 }[e.key]
    if (to !== undefined) {
      e.preventDefault()
      items[(to + items.length) % items.length]?.focus()
    } else if (e.key === 'Escape' || e.key === 'Tab') {
      e.preventDefault()
      e.stopPropagation()
      onClose()
      if (opener.current instanceof HTMLElement) opener.current.focus()
    }
  }
  return (
    <div ref={box} className="askills" role="menu" aria-label="Skills" onKeyDown={onKey}>
      {skills.map((s) => (
        <button key={s.id} type="button" role="menuitem" tabIndex={-1} onClick={() => onPick(s.id)}>
          <b>{s.title}</b>
          <span>{s.about}</span>
        </button>
      ))}
    </div>
  )
}

// The skill chosen, and the companies it is about: typed, then picked from the list (Return takes
// the first). A company's chip takes it out again.
function Companies({ skill, picked, field, onPicked, onCancel }: { skill: AskSkill; picked: Draft['picked']; field: RefObject<HTMLTextAreaElement>; onPicked: (picked: Draft['picked']) => void; onCancel: () => void }) {
  const [query, setQuery] = useState('')
  const [hits, setHits] = useState<SearchHit[]>([])
  const input = useRef<HTMLInputElement>(null)
  const room = picked.length < skill.most

  useEffect(() => {
    const q = query.trim()
    setHits([])
    if (!q) return
    let live = true
    window.tearsheet.searchCompanies(q, HITS).then(
      (r) => live && r.ok && r.result && setHits(r.result),
      () => undefined
    )
    return () => {
      live = false
    }
  }, [query])
  // The cursor stays where the next word goes: here while companies fit, then the question.
  useEffect(() => {
    if (room) input.current?.focus()
    else if (skill.most > 0) field.current?.focus()
  }, [room, skill.most, field])

  const free = hits.filter((h) => !picked.some((c) => c.cik === h.cik))
  const add = (h: SearchHit) => {
    onPicked([...picked, { cik: h.cik, ticker: h.ticker }])
    setQuery('')
    input.current?.focus()
  }
  return (
    <div className="apicked">
      <b>{skill.title}</b>
      {picked.map((c) => (
        <button key={c.cik} type="button" aria-label={`Take out ${c.ticker}`} title="Take out" onClick={() => onPicked(picked.filter((x) => x.cik !== c.cik))}>
          {c.ticker} ×
        </button>
      ))}
      {room && (
        <input
          ref={input}
          value={query}
          aria-label="Add a company"
          placeholder={skill.least > 0 ? 'Add a company' : 'Add a company (optional)'}
          spellCheck={false}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter') {
              e.preventDefault()
              if (free[0]) add(free[0])
              else if (!query.trim()) field.current?.focus()
            } else if (e.key === 'Backspace' && !query && picked.length > 0) onPicked(picked.slice(0, -1))
          }}
        />
      )}
      <button type="button" className="cancel" onClick={onCancel}>
        Cancel
      </button>
      {free.length > 0 && (
        <div className="askfound" role="group" aria-label="Companies found">
          {free.map((h) => (
            <button key={h.cik} type="button" onClick={() => add(h)}>
              <b>{h.ticker}</b> {h.name}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}
