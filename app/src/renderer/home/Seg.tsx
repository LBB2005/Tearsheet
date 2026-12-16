// The tray switch (styles.css .segt) with a key that slides to the choice picked, for the New report
// page: when to run, and what becomes of companies that already have a report. The choices are as
// wide as each other, so the key only moves. One Tab stop; the arrow keys pick, as in a Mac switch.
// `disabled` (a pick is being checked) only stops a new pick: the cursor stays where it is.

import { useRef, type KeyboardEvent, type ReactNode } from 'react'

export interface SegChoice<K extends string> {
  key: K
  label: string
  icon?: ReactNode
  disabled?: boolean
  // What the pointer's tip says.
  title?: string
  // The keys that pick it (aria-keyshortcuts).
  keys?: string
}

export function Seg<K extends string>({ labelledBy, choices, value, disabled = false, onPick }: { labelledBy: string; choices: SegChoice<K>[]; value: K; disabled?: boolean; onPick: (key: K) => void }) {
  const box = useRef<HTMLDivElement>(null)
  const at = Math.max(0, choices.findIndex((c) => c.key === value))
  const onKey = (e: KeyboardEvent) => {
    const step = e.key === 'ArrowRight' || e.key === 'ArrowDown' ? 1 : e.key === 'ArrowLeft' || e.key === 'ArrowUp' ? -1 : 0
    if (!step || e.altKey || e.metaKey || e.ctrlKey) return
    e.preventDefault()
    if (disabled) return
    for (let i = 1; i < choices.length; i++) {
      const next = (at + step * i + choices.length * i) % choices.length
      if (choices[next].disabled) continue
      onPick(choices[next].key)
      box.current?.querySelectorAll<HTMLButtonElement>('button')[next]?.focus()
      return
    }
  }
  return (
    <div ref={box} className="segt slide" role="radiogroup" aria-labelledby={labelledBy} style={{ ['--n' as string]: choices.length, ['--at' as string]: at }} onKeyDown={onKey}>
      <i aria-hidden="true" />
      {choices.map((c, i) => (
        <button
          key={c.key}
          role="radio"
          aria-checked={i === at}
          aria-keyshortcuts={c.keys}
          tabIndex={i === at ? 0 : -1}
          className={i === at ? 'on' : undefined}
          disabled={c.disabled}
          aria-disabled={disabled || undefined}
          title={c.title}
          onClick={() => !disabled && onPick(c.key)}
        >
          {c.icon}
          {c.label}
        </button>
      ))}
    </div>
  )
}
