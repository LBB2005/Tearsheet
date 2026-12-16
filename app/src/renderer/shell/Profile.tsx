// The profile row at the sidebar's foot, its menu, and the sheet that sets the name and the
// picture (shell/me.ts keeps them, on this Mac only). The menu opens above the row: Profile
// picture…, Settings, Keyboard shortcuts, Help and About Tearsheet, all pages the app already has.

import { useEffect, useRef, useState } from 'react'

import { leaveMs } from '../motion'
import { keepTabIn, useOpener } from '../overlays/sheetFocus'
import { Menu } from './Menu'
import { initials, PICTURES, PROFILE_NAME_MAX, setProfile, useProfile } from './me'
import './profile.css'

export function Avatar({ picture, name, size }: { picture: number; name: string; size: number }) {
  return (
    <span className={`av av-${picture}`} style={{ '--s': `${size}px` } as React.CSSProperties} aria-hidden="true">
      <b>{initials(name, picture === 10)}</b>
    </span>
  )
}

export interface ProfileRowProps {
  onPicture: () => void
  onSettings: () => void
  onShortcuts: () => void
  onHelp: () => void
}

export function ProfileRow({ onPicture, onSettings, onShortcuts, onHelp }: ProfileRowProps) {
  const { profile, shown, full } = useProfile()
  const [at, setAt] = useState<{ left: number; top: number; up: true } | null>(null)
  return (
    <div className="mewrap">
      <button
        className="me4"
        aria-haspopup="menu"
        aria-expanded={at !== null}
        onClick={(e) => {
          const r = e.currentTarget.getBoundingClientRect()
          setAt({ left: r.left, top: r.top - 6, up: true })
        }}
      >
        <Avatar picture={profile.picture} name={full} size={28} />
        <b>{shown}</b>
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <path d="M8 9l4-4 4 4M8 15l4 4 4-4" />
        </svg>
      </button>
      {at && (
        <Menu
          label="Profile"
          at={at}
          entries={[
            { kind: 'heading', label: full },
            { kind: 'item', label: 'Profile picture…', onSelect: onPicture },
            { kind: 'item', label: 'Settings', shortcut: '⌘,', onSelect: onSettings },
            { kind: 'item', label: 'Keyboard shortcuts', onSelect: onShortcuts },
            { kind: 'separator' },
            { kind: 'item', label: 'Help', onSelect: onHelp },
            { kind: 'item', label: 'About Tearsheet', onSelect: onHelp }
          ]}
          onClose={() => setAt(null)}
        />
      )}
    </div>
  )
}

// Ten pictures to pick from, each shown large and as the row will look, and the name. A pick shows
// in the sidebar at once; Done, Esc or a click outside closes the sheet.
export function ProfileSheet({ onClose }: { onClose: () => void }) {
  const { profile, macName, full, shown } = useProfile()
  const [leaving, setLeaving] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  const opener = useOpener()
  useEffect(() => box.current?.querySelector<HTMLButtonElement>('.card.on')?.focus(), [])

  const close = () => {
    if (leaving) return
    setLeaving(true)
    window.setTimeout(() => {
      onClose()
      opener.back()
    }, leaveMs())
  }
  const pick = (picture: number, focus = false) => {
    setProfile({ ...profile, picture })
    if (focus) box.current?.querySelectorAll<HTMLButtonElement>('.card')[picture - 1]?.focus()
  }

  return (
    <>
      <div className={leaving ? 'scrim leave' : 'scrim'} onMouseDown={close} />
      <div
        ref={box}
        className={leaving ? 'avp leave' : 'avp'}
        role="dialog"
        aria-modal="true"
        aria-labelledby="avp-title"
        onKeyDown={(e) => {
          if (e.key === 'Escape') {
            e.preventDefault()
            e.stopPropagation()
            close()
          } else keepTabIn(e, box.current)
        }}
      >
        <header>
          <h2 id="avp-title">Profile picture</h2>
          <label>
            Name
            <input className="textfield" type="text" value={profile.name} maxLength={PROFILE_NAME_MAX} placeholder={macName || 'Your name'} spellCheck={false} onChange={(e) => setProfile({ ...profile, name: e.target.value })} />
          </label>
        </header>
        <div
          className="grid"
          role="radiogroup"
          aria-label="Pick a profile picture"
          onKeyDown={(e) => {
            const step = { ArrowRight: 1, ArrowLeft: -1, ArrowDown: 5, ArrowUp: -5 }[e.key]
            const next = step === undefined ? 0 : profile.picture + step
            if (next < 1 || next > PICTURES.length) return
            e.preventDefault()
            pick(next, true)
          }}
        >
          {PICTURES.map((p, i) => {
            const on = profile.picture === i + 1
            return (
              <button key={p.name} className={on ? 'card on' : 'card'} role="radio" aria-checked={on} tabIndex={on ? 0 : -1} onClick={() => pick(i + 1)}>
                <span className="mono" aria-hidden="true">
                  {String(i + 1).padStart(2, '0')}
                </span>
                <span className="big">
                  <Avatar picture={i + 1} name={full} size={64} />
                </span>
                <span className="as" aria-hidden="true">
                  <Avatar picture={i + 1} name={full} size={22} />
                  <span>{shown}</span>
                </span>
                <b>{p.name}</b>
                <small>{p.note}</small>
              </button>
            )
          })}
        </div>
        <footer>
          <span>The name and picture stay on this Mac.</span>
          <button className="primary" onClick={close}>
            Done
          </button>
        </footer>
      </div>
    </>
  )
}
