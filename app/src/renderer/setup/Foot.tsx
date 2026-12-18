// The foot of the setup screen (one question at a time, design note of 16 Dec 2026): what is done,
// as small ticked labels, and under them a bar for a sign-in that is still open while the question
// has moved on to the price key. The bar is the last thing on the screen and what it opens goes
// above it, so its button never moves under the pointer (first-run design item 33).

import type { ReactNode } from 'react'

import type { AiAction, FootView } from './view'
import { WORDS } from './words'

function Tick() {
  return (
    <svg className="tick" viewBox="0 0 16 16" aria-hidden="true">
      <path d="M3 8.5l3 3 7-7" />
    </svg>
  )
}

// The key-cap picture of ⌘V, then Return, beside the paste command.
export function Keys() {
  return (
    <span className="keys" aria-label="Command V, then Return">
      <span className="kc">⌘</span>
      <span className="kc k2">V</span>
      <span className="then">then</span>
      <span className="kc k3">Return</span>
    </span>
  )
}

function Done({ title, children }: { title?: string; children: ReactNode }) {
  return (
    <span className="did" title={title}>
      <i>
        <Tick />
      </i>
      {children}
    </span>
  )
}

export interface FootProps {
  foot: FootView
  onAi: (action: AiAction) => void
  // Above the bar: the command shown again, or the stuck sign-in's paste command.
  above?: ReactNode
  // "Show the command again" is open.
  commandShown: boolean
  onOtherKey: () => void
  onChangeEmail: () => void
}

export function Foot({ foot, onAi, above, commandShown, onOtherKey, onChangeEmail }: FootProps) {
  const { ai, key, email } = foot
  if (!ai && !key && !email) return null
  return (
    <footer className="foot">
      {(ai?.state === 'done' || key || email) && (
        <div className="dids">
          {ai?.state === 'done' && (
            <span className="pair" role="group" aria-label="Your AI">
              {ai.connected.map((c) => (
                <Done key={c.kind} title={c.account}>
                  <b>{c.role ? `${c.name} ${c.role}` : c.name}</b>
                  <span>{c.plan}</span>
                </Done>
              ))}
            </span>
          )}
          {key && (
            <span className="pair" role="group" aria-label="Price key">
              <Done>
                <span>{key.words}</span>
                {key.change && (
                  <button className="link" onClick={onOtherKey}>
                    {WORDS.otherKey}
                  </button>
                )}
              </Done>
            </span>
          )}
          {email && (
            <span className="pair" role="group" aria-label="SEC email">
              <Done>
                <span>{email.value} for SEC</span>
                {email.change && (
                  <button className="link" aria-label="Change the SEC email" onClick={onChangeEmail}>
                    {WORDS.change}
                  </button>
                )}
              </Done>
            </span>
          )}
        </div>
      )}
      {ai?.state === 'busy' && (
        <div className="open" role="group" aria-label="Your AI">
          {above}
          <div className="bar">
            <span className="sp" aria-hidden="true" />
            <div className="say">
              <span aria-live="polite">{ai.words}</span>
              {ai.actions.includes('open_sign_in') && (
                <button className="link" onClick={() => onAi('open_sign_in')}>
                  {WORDS.openSignIn}
                </button>
              )}
            </div>
            {ai.actions.includes('stop_sign_in') && (
              <button className="link" onClick={() => onAi('stop_sign_in')}>
                {WORDS.stopSignIn}
              </button>
            )}
            {ai.actions.includes('show_command') && (
              <button className="link" aria-expanded={commandShown} onClick={() => onAi('show_command')}>
                {commandShown ? WORDS.hideCommand : WORDS.showCommand}
              </button>
            )}
          </div>
        </div>
      )}
    </footer>
  )
}
