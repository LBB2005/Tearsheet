// Ask (⌘E): questions about the companies Tearsheet has saved, answered from the reports, prices
// and SEC filings on this Mac (engine chat/). A new chat opens with the question box in the middle
// and a few starters; from the first question the box sits at the foot and the answers scroll above
// it. The chats and the answer under way are App's (ask/useAsk.ts), so leaving the page loses
// nothing; what is typed stays too.

import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'

import '../ask/ask.css'

import type { AskState } from '../../shared/protocol'
import { Answer } from '../ask/Answer'
import { AskBox } from '../ask/AskBox'
import type { Asked } from '../ask/turns'
import type { AskApi } from '../ask/useAsk'
import { reduced } from '../motion'

const STARTERS = ['What are the best tech stocks today?', 'Should I buy Nvidia, Tesla, Meta or Apple?', 'How do Visa and Mastercard compare on margins?', 'What does Apple say about tariffs?']
// How often to look whether the filings can be searched yet, the first time.
const READY_MS = 1500
// Room left under a question brought to the top, so the page never needs a second scrollbar.
const TOP_ROOM = 40

export function Ask({ ask, onOpenReport }: { ask: AskApi; onOpenReport: (reportId: string) => void }) {
  const { openId, turns, live, view, landed, lifted, draft } = ask
  const [engine, setEngine] = useState<AskState | null>(null)
  const [said, setSaid] = useState<string | null>(null)
  // The box clears when its question is asked: it is made again from the emptied draft.
  const [asks, setAsks] = useState(0)
  // The height the last question is given, so it can sit at the top of the page.
  const [tall, setTall] = useState<{ key: string; height: number } | null>(null)
  // The question the page opened on: coming back to it is not a new question, so nothing glides.
  const first = useRef(lifted)
  const scroll = useRef<HTMLDivElement>(null)
  const field = useRef<HTMLTextAreaElement>(null)

  const answering = live !== null && turns.some((t) => t.key === live.key)
  const elsewhere = live !== null && !answering
  const fresh = openId === null && turns.length === 0

  // What Ask can do now: the ready-made questions, the plan's use, and whether the filings can be
  // searched yet. Asked again after each answer, and while the filings are being got ready.
  const busy = live !== null
  useEffect(() => {
    let on = true
    let timer = 0
    const load = () =>
      void window.tearsheet.getAsk().then(
        (r) => {
          if (!on || !r.ok || !r.result) return
          setEngine(r.result)
          if (!r.result.search_ready) timer = window.setTimeout(load, READY_MS)
        },
        () => undefined
      )
    load()
    return () => {
      on = false
      window.clearTimeout(timer)
    }
  }, [busy])

  // Another chat, or a new one: the cursor goes to the question.
  useEffect(() => {
    setSaid(null)
    field.current?.focus({ preventScroll: true })
  }, [view])

  // A saved chat opens at its end.
  useLayoutEffect(() => {
    const el = scroll.current
    if (el && landed > 0) el.scrollTop = el.scrollHeight
  }, [landed])

  // A new question goes to the top of the page and its answer fills in below, without the page
  // moving under what is being read.
  useLayoutEffect(() => {
    const el = scroll.current
    if (el) setTall(lifted ? { key: lifted, height: Math.max(0, el.clientHeight - TOP_ROOM) } : null)
  }, [lifted])
  useLayoutEffect(() => {
    const el = scroll.current
    const turn = tall && el?.querySelector(`[data-turn="${tall.key}"]`)
    if (!el || !turn) return
    const top = el.scrollTop + turn.getBoundingClientRect().top - el.getBoundingClientRect().top - 8
    el.scrollTo?.({ top, behavior: reduced() || tall?.key === first.current ? 'auto' : 'smooth' })
  }, [tall])

  const send = useCallback(
    (asked: Asked, shown: string) => {
      setSaid(null)
      ask.send(asked, shown)
    },
    [ask]
  )

  const note =
    said ??
    (elsewhere ? 'Tearsheet is answering in another chat. You can ask when it’s done.' : engine && !engine.search_ready ? 'Getting your filings ready to search. This happens once.' : null)

  return (
    <div className={fresh ? 'ask fresh' : 'ask'} data-wait={ask.opening !== null || undefined}>
      <div className="ascroll" ref={scroll}>
        <div className="acol">
          {fresh && (
            <div className="ahello">
              <h1>Ask about your companies</h1>
              <p>Answers come from your saved reports, prices and SEC filings.</p>
            </div>
          )}
          {turns.map((t, i) => (
            <Answer
              key={t.key}
              turn={live?.key === t.key ? live : t}
              last={i === turns.length - 1}
              tall={tall?.key === t.key ? tall.height : undefined}
              blocked={busy}
              onAsk={send}
              onOpenReport={onOpenReport}
            />
          ))}
        </div>
      </div>
      <div className="adock">
        <AskBox
          key={asks}
          draft={draft}
          skills={engine?.skills ?? []}
          answering={answering}
          field={field}
          onAsk={(asked, shown) => {
            if (elsewhere) return
            draft.current = { ...draft.current, text: '', skill: null, picked: [] }
            setAsks((n) => n + 1)
            send(asked, shown)
          }}
          onStop={ask.stop}
          onSay={setSaid}
          onMode={(mode) => setSaid(mode === 'depth' ? (engine?.usage ?? null) : null)}
        />
        <p className="asknote" role="status">
          {note}
        </p>
        {fresh && (
          <div className="astarts" role="group" aria-label="Questions to start with">
            {STARTERS.map((q) => (
              <button key={q} type="button" disabled={busy} onClick={() => send({ question: q, mode: draft.current.mode }, q)}>
                {q}
              </button>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
