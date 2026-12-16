// The setup card's three steps (first-run design item 33, drawn as the floating design's list):
// Your AI, Price key and SEC email, each with the circle, words and actions screenView gives
// (setup/view.ts). The step the person is on holds its question (Question.tsx) in place of its
// name and words. The AI step is always on screen and always first, so a sign-in that seems stuck
// offers its way out here, while the question has moved on to the price key, without changing what
// is under the pointer.

import type { ReactNode } from 'react'

import type { AiAction, AiRow, EmailRow, KeyRow, RowIcon, RowTone } from './view'
import { WORDS } from './words'

export function Tick() {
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

// The step's circle: its number, a check once it is done, or a spinner while it works.
function Icon({ icon, n }: { icon: RowIcon; n: number }) {
  if (icon === 'busy') return <span className="sp" aria-hidden="true" />
  return <span className={icon === 'done' ? 'sti done' : 'sti'}>{icon === 'done' ? <Tick /> : n}</span>
}

function Row({ tone, icon, n, label, question, below, children }: { tone: RowTone; icon: RowIcon; n: number; label: string; question: ReactNode; below?: ReactNode; children: ReactNode }) {
  return (
    <li className={tone ? `sr ${tone}` : 'sr'}>
      <Icon icon={icon} n={n} />
      <div className="sb" role="group" aria-label={label}>
        {tone === 'cur' ? (
          question
        ) : (
          <>
            <b className="sl">{label}</b>
            <span className="sv">{children}</span>
            {below}
          </>
        )}
      </div>
    </li>
  )
}

export interface ListProps {
  ai: AiRow
  keyRow: KeyRow
  email: EmailRow
  // The AI row's actions, and what "Show the command again" shows.
  onAi: (action: AiAction) => void
  // Under the AI row: the command shown again, or the stuck sign-in's paste command.
  aiBelow?: ReactNode
  onOtherKey: () => void
  onChangeEmail: () => void
  // "Show the command again" is open.
  commandShown: boolean
  // The question of the step the person is on.
  question: ReactNode
}

export function List({ ai, keyRow, email, onAi, aiBelow, onOtherKey, onChangeEmail, commandShown, question }: ListProps) {
  return (
    <ol className="steps">
      <Row tone={ai.tone} icon={ai.icon} n={1} label="Your AI" question={question} below={aiBelow}>
        {ai.connected.length > 0 ? (
          <span className="duo">
            {ai.connected.map((c) => (
              <span key={c.kind} className="duo1">
                <b className="chg">{c.name}</b>
                <span className="pill">
                  <i />
                  Connected
                </span>
                <span className="muted chg">{c.account}</span>
                {c.role && <span className="role">{c.role}</span>}
              </span>
            ))}
          </span>
        ) : (
          <span className="chg" key={ai.words ?? ''} aria-live="polite">
            {ai.words}
          </span>
        )}
        {ai.actions.includes('show_command') && (
          <button className="link" aria-expanded={commandShown} onClick={() => onAi('show_command')}>
            {commandShown ? WORDS.hideCommand : WORDS.showCommand}
          </button>
        )}
        {ai.actions.includes('stop_sign_in') && (
          <button className="link" onClick={() => onAi('stop_sign_in')}>
            {WORDS.stopSignIn}
          </button>
        )}
        {ai.actions.includes('open_sign_in') && (
          <button className="link" onClick={() => onAi('open_sign_in')}>
            {WORDS.openSignIn}
          </button>
        )}
      </Row>
      <Row tone={keyRow.tone} icon={keyRow.icon} n={2} label="Price key" question={question}>
        <span className="chg" key={keyRow.words}>
          {keyRow.words}
        </span>
        {keyRow.actions.includes('other_key') && (
          <button className="link" onClick={onOtherKey}>
            {WORDS.otherKey}
          </button>
        )}
      </Row>
      <Row tone={email.tone} icon={email.icon} n={3} label="SEC email" question={question}>
        <span>{email.words}</span>
        {email.actions.includes('change') && (
          <button className="link" aria-label="Change the SEC email" onClick={onChangeEmail}>
            {WORDS.change}
          </button>
        )}
      </Row>
    </ol>
  )
}
