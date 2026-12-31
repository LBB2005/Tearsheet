// The setup screen's one question at a time (first-run design item 33; design note of 16 Dec 2026):
// connect the AI, then the price key, then the email if it can't be filled in, and Start. Each one
// has the mark, a small line saying where the person is, the question in large type, and what to
// press. What is already done, and a sign-in still open in the browser, are at the foot (Foot.tsx).
//
// The Install guard: every button that starts an install or a sign-in (the three Install buttons,
// and CUJ 5's Update and Sign in buttons) ignores a click within half a second of the window's
// focus event, so a click meant only to bring the window back never starts one (§4, Focus).

import { useCallback, useEffect, useRef, useState, type ReactNode, type RefObject } from 'react'

import type { TerminalResult, ToolCommands, ToolKind } from '../../shared/tools'
import { tildePath, versionNumber } from '../../shared/tools'
import { Mark } from '../mark/Mark'
import { Keys } from './Foot'
import { KeyCard } from './KeyCard'
import { CodeLine } from './parts'
import type { EmailMachine } from './state/email'
import type { ConnectCard, ScreenView } from './view'
import { TOOL_TEXT, WORDS } from './words'

// A click this soon after the window comes to the front only brought it forward.
export const GUARD_MS = 500

// Wraps a handler so it ignores a click that arrives within GUARD_MS of the window's focus event.
export function useInstallGuard(): <A extends unknown[]>(fn: (...args: A) => void) => (...args: A) => void {
  const focusedAt = useRef(Number.NEGATIVE_INFINITY)
  useEffect(() => {
    const on = () => {
      focusedAt.current = Date.now()
    }
    window.addEventListener('focus', on)
    return () => window.removeEventListener('focus', on)
  }, [])
  return useCallback(
    <A extends unknown[]>(fn: (...args: A) => void) =>
      (...args: A) => {
        if (Date.now() - focusedAt.current < GUARD_MS) return
        fn(...args)
      },
    []
  )
}

// `tiles`: the letters drawn before each choice.
const CHOICES: { kinds: ToolKind[]; has: string; gets: string; tiles: string[] }[] = [
  { kinds: ['claude'], has: WORDS.hasClaude, gets: WORDS.getClaude, tiles: ['C'] },
  { kinds: ['codex'], has: WORDS.hasCodex, gets: WORDS.getCodex, tiles: ['G'] },
  { kinds: ['claude', 'codex'], has: WORDS.hasBoth, gets: WORDS.getBoth, tiles: ['C', 'G'] }
]

// The last copy to Terminal, for the card to say what happened.
export interface CopyState {
  kinds: ToolKind[]
  result: TerminalResult
  // The command to copy by hand, when the copy didn't work.
  command: string | null
}

export interface QuestionHandlers {
  install: (kinds: ToolKind[]) => void
  copy: (kinds: ToolKind[]) => void
  recheck: () => void
  showLog: () => void
  use: (kind: ToolKind) => void
  keyWorks: (proof: string) => void
  // The Keychain may have lost the key that was saved.
  keyLost: () => void
  toMassive: () => void
  typeEmail: (value: string) => void
  start: () => void
}

export interface QuestionProps {
  view: ScreenView
  // What commandsFor answered for these tools, once it has.
  commands: (kinds: ToolKind[]) => ToolCommands | null
  copy: CopyState | null
  email: EmailMachine
  keyRef: RefObject<HTMLInputElement>
  emailRef: RefObject<HTMLInputElement>
  startRef: RefObject<HTMLButtonElement>
  saving: boolean
  // Why Start's save failed.
  problem: string | null
  // Why Show log didn't open.
  note: string | null
  // This is the first question the person sees, so it says hello instead of its step.
  hello: boolean
  // A price key is saved already, and the person asked to use another.
  replacingKey: boolean
  on: QuestionHandlers
}

// The exact commands, in full, one click away (design note of 16 Dec 2026: they were always on
// screen before). `children` is the line in front of the link, which always shows.
function Commands({ groups, after, children }: { groups: { label?: string; lines: string[] }[]; after?: string; children?: ReactNode }) {
  const [open, setOpen] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  // In a short window the commands open below the fold.
  useEffect(() => {
    if (open) box.current?.scrollIntoView?.({ block: 'nearest' })
  }, [open])
  const known = groups.filter((g) => g.lines.length > 0)
  const one = known.length === 1 && known[0].lines.length === 1
  if (known.length === 0) return children ? <p className="fine">{children}</p> : null
  return (
    <>
      <p className="fine">
        {children}{' '}
        <button className="link" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
          {open ? (one ? WORDS.hideCommand : WORDS.hideCommands) : one ? WORDS.showOneCommand : WORDS.showCommands}
        </button>
      </p>
      {open && (
        <div ref={box} className="cmdbox">
          {known.map((g) => (
            <div key={g.label ?? ''}>
              {g.label && <b>{g.label}</b>}
              {g.lines.map((line) => (
                <code key={line}>{line}</code>
              ))}
            </div>
          ))}
          {after && <span>{after}</span>}
        </div>
      )}
    </>
  )
}

// What a copy to Terminal did, when it didn't simply work.
export function CopyNote({ copy }: { copy: CopyState | null }) {
  if (!copy || (copy.result.copied && copy.result.opened)) return null
  if (copy.result.copied) return <p className="st">{WORDS.copiedNoTerminal}</p>
  return (
    <div className="copyfail">
      <p className="st bad">{WORDS.copyFailed}</p>
      {copy.command && <CodeLine text={copy.command} />}
    </div>
  )
}

// The top of every question: the mark, where the person is, and the question itself.
function Head({ step, title }: { step: string; title: string }) {
  return (
    <>
      <Mark size={56} />
      <p className="step">{step}</p>
      <h1>{title}</h1>
    </>
  )
}

const titleOf = (card: ConnectCard): string =>
  card.kind === 'pick' ? WORDS.connectTitle : card.kind === 'checking' ? (card.long ? WORDS.longTitle : WORDS.checkingTitle) : card.kind === 'failed' ? WORDS.failedTitle : card.title

function Connect({ card, step, commands, copy, guard, on, note }: { card: ConnectCard; step: string; commands: QuestionProps['commands']; copy: CopyState | null; guard: ReturnType<typeof useInstallGuard>; on: QuestionHandlers; note: string | null }) {
  const stepsOf = (kinds: ToolKind[]) => commands(kinds)?.steps.map((s) => s.command) ?? []
  const pasteOf = (kinds: ToolKind[]) => commands(kinds)?.paste ?? null
  let body: ReactNode = null
  if (card.kind === 'pick' && card.mode === 'button') {
    body = (
      <>
        <p className="lead">{WORDS.connectLead}</p>
        <div className="pick">
          {CHOICES.map((c) => (
            <button key={c.has} className="pbtn" onClick={guard(() => on.install(c.kinds))}>
              <span className={c.tiles.length > 1 ? 'tiles two' : 'tiles'} aria-hidden="true">
                {c.tiles.map((t) => (
                  <i key={t}>{t}</i>
                ))}
              </span>
              <span className="pt">
                <b>{c.has}</b>
                <small>{c.gets}</small>
              </span>
              <svg className="go" viewBox="0 0 24 24" aria-hidden="true">
                <path d="M9 5l7 7-7 7" />
              </svg>
            </button>
          ))}
        </div>
        <Commands
          groups={[
            { label: 'Claude plan', lines: stepsOf(['claude']) },
            { label: 'ChatGPT plan', lines: stepsOf(['codex']) }
          ]}
          after={WORDS.bothCommands}
        >
          {WORDS.connectFine}
        </Commands>
      </>
    )
  } else if (card.kind === 'pick') {
    body = (
      <>
        <p className="lead">{WORDS.connectLead}</p>
        <div className="inst">
          {CHOICES.map((c) => (
            <div key={c.has} className="opt">
              <span className="ot">{c.has}</span>
              <div className="code">
                <span>{pasteOf(c.kinds) ?? '…'}</span>
              </div>
              <button className="btn2" aria-label={`${WORDS.copyOpen}: ${c.has}`} onClick={() => on.copy(c.kinds)}>
                {WORDS.copyOpen}
              </button>
            </div>
          ))}
        </div>
        <p className="fine">
          {WORDS.pasteFine} <Keys />, {WORDS.pasteFineAfter}
        </p>
        <CopyNote copy={copy} />
      </>
    )
  } else if (card.kind === 'progress') {
    body = (
      <div className="prog" aria-live="polite">
        <span className="sp" aria-hidden="true" />
        {card.lines.map((line, k) => (
          <div key={`${k}:${line}`} className={k === card.lines.length - 1 && /installed$/.test(line) ? 'pline ok' : 'pline'}>
            {line}
          </div>
        ))}
      </div>
    )
  } else if (card.kind === 'fix') {
    const kinds = [card.tool]
    body = (
      <>
        <p className="lead" role="status">
          {card.sentence}
        </p>
        {card.button && (
          <div className="row">
            {card.mode === 'button' ? (
              <button className="primary" onClick={guard(() => on.install(kinds))}>
                {card.button}
              </button>
            ) : (
              <>
                <div className="code grow">
                  <span>{pasteOf(kinds) ?? '…'}</span>
                </div>
                <button className="btn2" onClick={() => on.copy(kinds)}>
                  {card.button}
                </button>
              </>
            )}
          </div>
        )}
        {card.button && card.mode === 'paste' && (
          <p className="fine">
            {WORDS.pasteFine} <Keys />, {WORDS.pasteFineAfter}
          </p>
        )}
        {card.button && card.mode === 'button' && <Commands groups={[{ lines: stepsOf(kinds) }]}>{card.state === 'too_old' && WORDS.connectFine}</Commands>}
        <CopyNote copy={copy} />
      </>
    )
  } else if (card.kind === 'checking') {
    const T = TOOL_TEXT[card.tool]
    body = card.long ? (
      <>
        <p className="lead">Tearsheet can’t tell whether {T.name} is signed in.</p>
        {card.found?.path && (
          <p className="fine">
            Found {T.name} {versionNumber(card.found.version) ?? ''} in {tildePath(card.found.path.replace(/\/[^/]+$/, ''))}.
          </p>
        )}
        <div className="row">
          <button className="btn2" onClick={on.recheck}>
            {WORDS.tryAgain}
          </button>
          <button className="btn2" onClick={on.showLog}>
            {WORDS.showLog}
          </button>
          {card.other && (
            <button className="btn3" onClick={() => on.use(card.other as ToolKind)}>
              Use {TOOL_TEXT[card.other].name} instead
            </button>
          )}
        </div>
        {note && <p className="st">{note}</p>}
      </>
    ) : (
      <p className="lead wait" role="status">
        <span className="sp" aria-hidden="true" />
        {card.sentence}
      </p>
    )
  } else {
    body = (
      <>
        <p className="lead bad" role="alert">
          {card.reason}
        </p>
        <div className="row">
          {card.mode === 'button' && (
            <button className="primary" onClick={guard(() => on.install(card.kinds))}>
              {WORDS.tryAgain}
            </button>
          )}
          <button className="btn2" onClick={() => on.copy(card.kinds)}>
            {WORDS.copyOpen}
          </button>
        </div>
        {pasteOf(card.kinds) && (
          <div className="code">
            <span>{pasteOf(card.kinds)}</span>
          </div>
        )}
        <CopyNote copy={copy} />
      </>
    )
  }
  return (
    <section className="ask" aria-label="Connect your AI" key={`connect:${card.kind}`}>
      <Head step={step} title={titleOf(card)} />
      {body}
    </section>
  )
}

export function Question({ view, commands, copy, email, keyRef, emailRef, startRef, saving, problem, note, hello, replacingKey, on }: QuestionProps) {
  const guard = useInstallGuard()
  const step = hello ? WORDS.hello : view.stepWords
  if (view.card === 'connect' && view.connect) return <Connect card={view.connect} step={step} commands={commands} copy={copy} guard={guard} on={on} note={note} />
  if (view.card === 'key') {
    return (
      <section className="ask" aria-label="Your price key" key="key">
        <Head step={step} title={WORDS.keyTitle} />
        <p className="lead">{WORDS.keyLead}</p>
        <KeyCard service="massive" i={0} checkOnPaste getKey={{ onOpen: on.toMassive }} placeholder="Then paste it here" inputRef={keyRef} replacing={replacingKey} onLost={on.keyLost} onWorks={on.keyWorks} />
      </section>
    )
  }
  const { finish, start } = view
  return (
    <section className="ask" aria-label="Your email, then Start" key="finish">
      <Head step={step} title={finish.title} />
      <p className="lead">
        {finish.lead}
        {finish.asksEmail && view.writer === 'codex' && email.state !== 'editing' && <span> {WORDS.emailCodex}</span>}
      </p>
      {finish.asksEmail && (
        <>
          <input
            ref={emailRef}
            className="ein"
            type="email"
            placeholder="you@example.com"
            aria-label={WORDS.emailLabel}
            autoComplete="off"
            spellCheck={false}
            value={email.value}
            onChange={(e) => on.typeEmail(e.target.value)}
            onKeyDown={(e) => {
              // Return in the email field presses Start.
              if (e.key === 'Enter') {
                e.preventDefault()
                if (start.enabled && !saving) on.start()
              }
            }}
          />
          {email.problem && (
            <p className="st bad" role="alert">
              {email.problem}
            </p>
          )}
        </>
      )}
      <button ref={startRef} className={start.enabled ? 'primary startb ready' : 'primary startb'} disabled={!start.enabled || saving} onClick={on.start}>
        {WORDS.start}
      </button>
      {problem ? (
        <p className="st bad" role="alert">
          {problem}
        </p>
      ) : (
        <p className="why">{saving ? 'Saving…' : start.reason}</p>
      )}
      <p className="fine data">{finish.data}</p>
    </section>
  )
}
