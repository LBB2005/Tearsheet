// A question and its answer. The answer is drawn as it comes: words, charts and tables in the
// order the engine sent them, then what to ask next. Above it, how it was made: Fast or In depth,
// how long it took, whether the second check ran, and (opened) what was looked through.

import { useMemo, useState, type ReactNode } from 'react'

import type { AskLine } from '../../shared/protocol'
import { colourOf, labelText, partsOf, richParts, say } from './reading'
import { Block } from './Blocks'
import { Chips } from './Sources'
import type { Asked, Turn } from './turns'
import { Working } from './Working'

export interface AnswerProps {
  turn: Turn
  // The last question in the chat, whose follow-ups can be asked.
  last: boolean
  // Fills the page below it, so its question can sit at the top.
  tall?: number
  // Why nothing can be asked now (another answer is being written), or null.
  blocked: boolean
  onAsk: (asked: Asked, shown: string) => void
  onOpenReport: (reportId: string) => void
}

export function Answer({ turn, last, tall, blocked, onAsk, onOpenReport }: AnswerProps) {
  const a = turn.answer
  const again = !turn.running && last && (turn.error !== null || a === null) && (turn.asked.question !== '' || turn.asked.skill !== undefined)
  return (
    <section className="aturn" data-turn={turn.key} style={tall ? { minHeight: tall } : undefined}>
      <h2 className="ayou">{turn.shown}</h2>
      {turn.running ? <Working turn={turn} /> : a ? <How turn={turn} /> : null}
      <Lines turn={turn} onOpenReport={onOpenReport} />
      {!turn.running && (
        <div className="askfoot">
          {turn.error ? (
            <p className="aerr" role="alert">
              {turn.error}
            </p>
          ) : (
            !a && <p className="fine">No answer was kept.</p>
          )}
          {again && (
            <button type="button" className="link4" disabled={blocked} onClick={() => onAsk(turn.asked, turn.shown)}>
              Try again
            </button>
          )}
          {last && a && a.next.length > 0 && (
            <div className="anext" role="group" aria-label="Ask next">
              {a.next.map((q) => (
                <button key={q} type="button" disabled={blocked} onClick={() => onAsk({ question: q, mode: turn.asked.mode }, q)}>
                  {q}
                </button>
              ))}
            </div>
          )}
          {last && a?.offer_depth && turn.asked.mode === 'fast' && (
            <button type="button" className="link4" disabled={blocked} onClick={() => onAsk({ ...turn.asked, mode: 'depth' }, turn.shown)}>
              Try this In depth
            </button>
          )}
        </div>
      )}
    </section>
  )
}

function How({ turn }: { turn: Turn }) {
  const a = turn.answer!
  const said = [
    turn.asked.mode === 'depth' ? 'In depth' : 'Fast',
    turn.secs ? `${turn.secs} ${turn.secs === 1 ? 'second' : 'seconds'}` : null,
    a.check === 'done' ? 'second check done' : a.check === 'failed' ? 'not checked a second time' : null,
    a.by_ai ? null : 'written by code, no AI',
    // Said here, once, rather than on every line of an ordinary chat.
    a.kind === 'chat' && a.by_ai ? 'general chat, not from your data' : null,
    a.left_out ? `${a.left_out} ${a.left_out === 1 ? 'line' : 'lines'} left out by the checks` : null
  ]
    .filter(Boolean)
    .join(' · ')
  if (a.searched.length === 0) return <p className="fine ahow">{said}</p>
  return (
    <details className="ahow">
      <summary>{said}</summary>
      <ul>
        {a.searched.map((s, i) => (
          <li key={i}>{say(s)}</li>
        ))}
      </ul>
    </details>
  )
}

function Lines({ turn, onOpenReport }: { turn: Turn; onOpenReport: (reportId: string) => void }) {
  const { lines, blocks, sources } = turn
  const parts = useMemo(() => partsOf(lines, blocks), [lines, blocks])
  const colour = useMemo(() => colourOf(parts.flatMap((p) => (p.kind === 'block' ? [p.block] : []))), [parts])
  // Whether it was still being written when it came on show.
  const [arrived] = useState(turn.running)
  if (parts.length === 0) return null
  const words = (l: AskLine): ReactNode => (
    <>
      {l.label && <b>{labelText(l.label)} </b>}
      {richParts(l.text).map((p, i) => (p.bold ? <b key={i}>{p.text}</b> : p.text))} <Chips ids={l.sources} sources={sources} onOpenReport={onOpenReport} />
    </>
  )
  const waiting = (l: AskLine) => (
    <>
      {l.label && <b>{labelText(l.label)}</b>}
      <i />
      <i />
    </>
  )
  return (
    <div className={arrived ? 'aans arrived' : 'aans'}>
      {parts.map((p, i) => {
        if (p.kind === 'head') return <h3 key={i}>{p.line.text}</h3>
        if (p.kind === 'block') return <Block key={i} block={p.block} colour={colour} />
        if (p.kind === 'gap')
          return (
            <p key={i} className="await">
              {waiting(p.line)}
            </p>
          )
        if (p.kind === 'list')
          return (
            <ul key={i}>
              {p.lines.map((l) => (
                <li key={l.n} className={l.kind === 'gap' ? 'await' : undefined}>
                  {l.kind === 'gap' ? waiting(l) : words(l)}
                </li>
              ))}
            </ul>
          )
        if (p.kind === 'general')
          return (
            <div key={i} className="ageneral">
              <small>General explanation, not from your data</small>
              {p.lines.map((l) => (
                <p key={l.n}>{words(l)}</p>
              ))}
            </div>
          )
        const { style, kind } = p.line
        return (
          <p key={i} className={style === 'lead' ? 'lead' : kind === 'say' ? 'say' : style === 'small' || kind !== 'fact' ? 'fine' : undefined}>
            {words(p.line)}
          </p>
        )
      })}
    </div>
  )
}
