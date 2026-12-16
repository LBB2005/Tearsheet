// Dig deeper's AI take (engine dig/take.py): five answers to one investor checklist and a Next
// move box, written on a click from this page, the report and the news. Every figure in it was
// filled in by code, every sentence cites its sources (the numbered buttons), and the checks
// removed any sentence they couldn't back. Takes are saved with their date; older ones stay listed.
// The toolbar's Write a take button (dig/DigBar.tsx) is this card's too: `onTool` tells it what it
// can do. The card has a button of its own only while there is no take to show.

import { useCallback, useEffect, useRef, useState } from 'react'

import type { DigTake, TakeDone, TakeList, TakeSentence } from '../../shared/protocol'
import { ADVICE_SHORT, TAKE_LINE } from '../../shared/wording'
import { Spinner } from '../setup/parts'
import { dayOf } from './dig'
import { SPARK, type TakeTool } from './DigBar'
import { doneMessage, EMPTY_ANSWER, removedLine, STEP_LABELS, takenAt, writtenLine, type TakeStep } from './takeLines'

const why = (r: { error?: { message?: string } }) => r.error?.message ?? 'Tearsheet’s engine didn’t answer.'
const said = (e: unknown) => (e instanceof Error ? e.message : 'Tearsheet’s engine didn’t answer.')
const RESTARTED = 'The engine stopped and was restarted, so the take wasn’t saved. You can write it again.'

export function Take({ cik, onDone, onTool }: { cik: number; onDone: () => void; onTool: (take: TakeTool | null) => void }) {
  const [list, setList] = useState<TakeList | null>(null)
  const [failed, setFailed] = useState<string | null>(null)
  const [tries, setTries] = useState(0)
  // A take on this company under way: its step, or null between the click and the first note.
  const [running, setRunning] = useState(false)
  const [step, setStep] = useState<TakeStep | null>(null)
  const [ended, setEnded] = useState<string | null>(null)
  const [chosen, setChosen] = useState<string | null>(null)
  const card = useRef<HTMLElement>(null)
  const runningNow = useRef(false)
  useEffect(() => {
    runningNow.current = running
  }, [running])

  const load = useCallback(() => {
    window.tearsheet.listTakes(cik).then(
      (r) => {
        if (!r.ok || !r.result) return setFailed(why(r))
        setFailed(null)
        setList(r.result)
        const mine = r.result.running?.cik === cik ? r.result.running : null
        if (mine) {
          setRunning(true)
          setStep(mine.step)
        }
      },
      (e) => setFailed(said(e))
    )
  }, [cik])
  useEffect(load, [load, tries])

  useEffect(
    () =>
      window.tearsheet.onNotification((note) => {
        // A restarted engine ends any take with it, and sends no take_done; the takes are read
        // again once it is back (hello).
        if (note.method === 'engine_restarted') {
          if (runningNow.current) setEnded(RESTARTED)
          setRunning(false)
          setStep(null)
          return
        }
        if (note.method === 'hello') return load()
        const p = note.params as { cik?: unknown; step?: unknown }
        if (p.cik !== cik) return
        if (note.method === 'take_progress') {
          setRunning(true)
          setStep(p.step as TakeStep)
        } else if (note.method === 'take_done') {
          setRunning(false)
          setStep(null)
          setEnded(doneMessage(note.params as unknown as TakeDone))
          setChosen(null)
          load()
          onDone()
        }
      }),
    [cik, load, onDone]
  )

  const write = useCallback(() => {
    setEnded(null)
    setRunning(true)
    setStep(null)
    window.tearsheet.writeTake(cik).then(
      (r) => {
        if (r.ok) return
        setRunning(false)
        setEnded(`The take didn’t start: ${why(r)}`)
        load()
      },
      (e) => {
        setRunning(false)
        setEnded(`The take didn’t start: ${said(e)}`)
      }
    )
  }, [cik, load])
  const ready = list !== null && failed === null
  const blocked = list?.blocked ?? null
  useEffect(() => {
    // From the toolbar the card may be out of sight, and it shows how the take gets on.
    const fromTop = () => {
      card.current?.scrollIntoView({ block: 'start' })
      write()
    }
    onTool(ready ? { write: fromTop, running, blocked } : null)
  }, [onTool, ready, write, running, blocked])
  useEffect(() => () => onTool(null), [onTool])
  const cancel = () => void window.tearsheet.cancelTake(cik)

  const newest = list?.takes[0] ?? null
  const shown = (chosen && list?.takes.find((t) => t.take_id === chosen)) || newest
  return (
    <section ref={card} className="glass p dpart wide dtake" aria-label="AI take">
      <h3>
        <span>{SPARK}AI take</span>
        <small>{shown ? writtenLine(shown) : 'five questions an investor asks, with sources'}</small>
      </h3>
      {failed ? (
        <div className="notice error dfail">
          <span>The takes didn’t load: {failed}</span>
          <button className="btn2" onClick={() => setTries((n) => n + 1)}>
            Try again
          </button>
        </div>
      ) : !list ? (
        <p className="loading fine">
          <Spinner />
          Loading…
        </p>
      ) : (
        <>
          {ended && <p className="notice error">{ended}</p>}
          {!shown && !running && (
            <p className="fine dtintro">
              The AI answers five questions from this page, the report and the news, then gives a next move. Every figure comes from Tearsheet’s numbers, and the checks remove any sentence its sources don’t back. It takes a minute or two.
            </p>
          )}
          {running ? (
            <div className="dtbar">
              <p className="fine loading" role="status">
                <Spinner />
                {step ? STEP_LABELS[step] : 'Starting'}…
              </p>
              <button className="plain sm" onClick={cancel}>
                Cancel
              </button>
            </div>
          ) : (
            (!shown || blocked) && (
              <div className="dtbar">
                {!shown && (
                  <button className="primary" onClick={write} disabled={blocked !== null}>
                    {SPARK}
                    Write a take
                  </button>
                )}
                {blocked && <p className="fine">{blocked}</p>}
              </div>
            )
          )}
          {shown && <TakeBody key={shown.take_id} take={shown} />}
          {list.takes.length > 1 && (
            <nav className="dsaved" aria-label="Saved takes">
              <h4>Saved takes</h4>
              <ul>
                {list.takes.map((t, i) => (
                  <li key={t.take_id}>
                    <button aria-pressed={t === shown} onClick={() => setChosen(i === 0 ? null : t.take_id)}>
                      <span>{i === 0 ? `Newest, ${dayOf(t.created_at)}` : takenAt(t.created_at)}</span>
                      <small>{t.next_move.price_line}</small>
                    </button>
                  </li>
                ))}
              </ul>
            </nav>
          )}
        </>
      )}
    </section>
  )
}

// ---------- one take ----------

type Open = { sentence: string; index: number } | null

function TakeBody({ take }: { take: DigTake }) {
  const [open, setOpen] = useState<Open>(null)
  const toggle = (sentence: string, index: number) => setOpen((o) => (o && o.sentence === sentence && o.index === index ? null : { sentence, index }))
  const lines = (sentences: TakeSentence[]) => <Sentences sentences={sentences} open={open} onChip={toggle} />
  return (
    <div className="dtbody">
      <ol className="danswers">
        {take.answers.map((a) => (
          <li key={a.key}>
            <h4>{a.question}</h4>
            {a.sentences.length ? lines(a.sentences) : <p className="fine">{EMPTY_ANSWER}</p>}
          </li>
        ))}
      </ol>
      <div className="dnext" role="group" aria-label="Next move">
        <h4>Next move</h4>
        {/* A Buy price comes with today's close; a sentence (a cap, no reachable price) is set smaller. */}
        <p className={take.next_move.close_line ? 'dprice' : 'dprice said'}>{take.next_move.price_line}</p>
        {take.next_move.close_line && <p className="fine">{take.next_move.close_line}</p>}
        <div className="dlists">
          <div>
            <h5>Check first</h5>
            {take.next_move.check_first.length ? lines(take.next_move.check_first) : <p className="fine">{EMPTY_ANSWER}</p>}
          </div>
          <div>
            <h5>What would prove it wrong</h5>
            {take.next_move.proven_wrong.length ? lines(take.next_move.proven_wrong) : <p className="fine">{EMPTY_ANSWER}</p>}
          </div>
        </div>
        <p className="fine">{TAKE_LINE}</p>
        <p className="fine">{ADVICE_SHORT}</p>
      </div>
      {take.removed.length > 0 && (
        <details className="dremoved">
          <summary className="fine">{removedLine(take.removed.length)}</summary>
          <ul>
            {take.removed.map((r) => (
              <li key={r.id}>
                {r.text} <small>({r.reasons.join('; ')})</small>
              </li>
            ))}
          </ul>
        </details>
      )}
      {take.notes.map((n) => (
        <p key={n} className="fine">
          {n}
        </p>
      ))}
    </div>
  )
}

function Sentences({ sentences, open, onChip }: { sentences: TakeSentence[]; open: Open; onChip: (sentence: string, index: number) => void }) {
  const cited = open ? sentences.find((s) => s.id === open.sentence)?.citations[open.index] : undefined
  return (
    <>
      <p className="dsents">
        {sentences.map((s) => (
          <span key={s.id} className={`dsent ${s.stance}`}>
            {s.text}
            <span className="dchips">
              {s.citations.map((c, i) => (
                <button key={c.id} className="dchip" aria-label={`Source ${i + 1}: ${c.label}`} aria-expanded={open?.sentence === s.id && open.index === i} onClick={() => onChip(s.id, i)}>
                  {i + 1}
                </button>
              ))}
            </span>
            {s.note && <small className="dnote">Checker’s note: {s.note}</small>}{' '}
          </span>
        ))}
      </p>
      {cited && (
        <div className="dcite" role="note" aria-label={cited.label}>
          <b>{cited.label}</b>
          <p>{cited.text}</p>
          {cited.url && (
            <button className="plain sm" onClick={() => void window.tearsheet.openExternal(cited.url!)}>
              Open
            </button>
          )}
        </div>
      )}
    </>
  )
}
