// The Refresh confirm (shell/refresh.ts): it drops from the toolbar, as the flag sheet does, when
// Refresh is picked in the sidebar or on the report page. It asks the engine's check first
// (plan_line, for an updated version: nothing changes), then says how old each latest report is,
// what the new one costs, and whether it will be an official prediction. For one company with a
// finished report it lists the sections, each with the day it was written, why, and a tick box,
// the out-of-date ones ticked: Start rewrites exactly the ticked ones (none: the numbers only),
// and "Write a full report instead" writes the whole report. Several companies are updated, each
// with what is out of date at its turn, or written as full reports. Start adds them to the line;
// Esc or Cancel closes it. Tab stays inside the sheet, and the focus goes back where it was once
// it closes. The sheet takes the focus as it opens, so Return alone starts nothing: AI calls are
// spent only once a button is clicked, or pressed from the keyboard after tabbing to it. One
// company is checked with no section ticked yet (`sections: []`), so it always comes back with
// its sections, even with nothing out of date and no official slot open (which the line's queue,
// asked for several companies, leaves out as up to date).

import { useEffect, useId, useRef, useState } from 'react'

import type { SectionName } from '../../preload/api'
import type { LinePlan } from '../../shared/protocol'
import { leaveMs } from '../motion'
import { refreshText, type RefreshAsk, type Refreshing } from '../shell/refresh'
import { keepTabIn, useOpener } from './sheetFocus'

export interface RefreshSheetProps {
  asked: Refreshing[]
  // A report is being written, or the line has more: these wait their turn.
  busy: boolean
  // Adds them to the line as asked; answers with what went wrong, or null once they are in it.
  onStart: (ask: RefreshAsk) => Promise<string | null>
  onClose: () => void
}

export function RefreshSheet({ asked, busy, onStart, onClose }: RefreshSheetProps) {
  const [plan, setPlan] = useState<LinePlan | null>(null)
  const [problem, setProblem] = useState<string | null>(null)
  // One company's update: the sections ticked by hand (null: the out-of-date ones, as planned).
  const [ticked, setTicked] = useState<SectionName[] | null>(null)
  const [starting, setStarting] = useState(false)
  const [leaving, setLeaving] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  const opener = useOpener()
  const id = useId()

  useEffect(() => {
    box.current?.focus()
    let live = true
    // A company with a finished report comes back as an update, with its sections; one without, a full report.
    const tickers = asked.map((a) => a.ticker)
    const opts = asked.length === 1 ? { existing: 'update' as const, sections: [] } : { existing: 'update' as const }
    void window.tearsheet.planLine(tickers, opts).then((reply) => {
      if (!live) return
      if (reply.ok && reply.result) setPlan(reply.result)
      else setProblem(reply.error?.message || 'The companies couldn’t be checked.')
    })
    return () => {
      live = false
    }
    // Checked once, as the sheet opens.
  }, [])

  const close = () => {
    if (leaving) return
    setLeaving(true)
    window.setTimeout(() => {
      onClose()
      opener.back()
    }, leaveMs())
  }
  const start = async (ask: RefreshAsk | null) => {
    if (!ask || starting || leaving) return
    setStarting(true)
    setProblem(null)
    // When they couldn't be added, the sheet stays open and says why.
    const why = await onStart(ask)
    setStarting(false)
    if (why) setProblem(why)
    else close()
  }

  const one = asked.length === 1
  const text = plan ? refreshText(asked, plan, { busy, ticked: ticked ?? undefined }) : null
  const title = text?.title ?? (one ? (asked[0].created_at ? `Refresh ${asked[0].ticker}?` : `Write a ${asked[0].ticker} report?`) : `Refresh ${asked.length} reports?`)
  // "Write a full report instead": the same companies (and any found up to date), written whole.
  const full: RefreshAsk | null = text?.full ? text.fullAsk : null
  // A tick on or off; the rest stay as they are, in report order.
  const flip = (key: SectionName) => setTicked((text?.sections ?? []).filter((row) => (row.key === key ? !row.ticked : row.ticked)).map((row) => row.key))

  return (
    <>
      <div className={leaving ? 'scrim thin leave' : 'scrim thin'} onMouseDown={close} />
      <div
        ref={box}
        tabIndex={-1}
        className={leaving ? 'sheet refresh leave' : 'sheet refresh'}
        role="dialog"
        aria-modal="true"
        aria-labelledby="refresh-title"
        onKeyDown={(e) => {
          if (e.key === 'Escape') {
            e.preventDefault()
            e.stopPropagation()
            close()
          } else keepTabIn(e, box.current)
        }}
      >
        <h2 id="refresh-title">{title}</h2>
        {!text && !problem && (
          <p className="checking" role="status">
            <span className="sp" aria-hidden="true" />
            Checking…
          </p>
        )}
        {text && text.ages.length > 0 && (
          <ul className="ages" aria-label="Latest reports">
            {text.ages.map((a) => (
              <li key={a.ticker}>
                <b>{a.ticker}</b> {a.text}
              </li>
            ))}
          </ul>
        )}
        {text?.lines.map((line) => <p key={line}>{line}</p>)}
        {text && text.sections.length > 0 && (
          <table className="t compact small secs" aria-label="Sections">
            <thead>
              <tr>
                <th>Section</th>
                <th>Written</th>
                <th>Why</th>
                <th className="r">Rewrite</th>
              </tr>
            </thead>
            <tbody>
              {text.sections.map((row) => (
                <tr key={row.key}>
                  <td>
                    <label htmlFor={`${id}-${row.key}`}>{row.title}</label>
                  </td>
                  <td>{row.written}</td>
                  <td>{row.why}</td>
                  <td className="r">
                    <input id={`${id}-${row.key}`} type="checkbox" checked={row.ticked} disabled={starting} onChange={() => flip(row.key)} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {/* The cost follows the ticks: kept as one element, so its change is announced. */}
        {text?.after.map((line) =>
          line === text.cost ? (
            <p key="cost" aria-live="polite">
              {line}
            </p>
          ) : (
            <p key={line}>{line}</p>
          )
        )}
        {text && text.skipped.length > 0 && (
          <ul className="left" aria-label="Left out">
            {text.skipped.map((s) => (
              <li key={s.query}>{s.reason}</li>
            ))}
          </ul>
        )}
        {problem && (
          <p className="why" role="alert">
            {problem}
          </p>
        )}
        <div className="row">
          <button className="plain" onClick={close}>
            {text?.start || (!text && !problem) ? 'Cancel' : 'Close'}
          </button>
          {text?.start && (
            <button className="primary" disabled={starting} onClick={() => void start(text.ask)}>
              {starting ? 'Starting…' : text.start}
            </button>
          )}
          {/* At the row's left, but last for the keyboard: it spends the most AI calls. */}
          {full && (
            <button className="link4 full" disabled={starting} onClick={() => void start(full)}>
              {text?.full}
            </button>
          )}
        </div>
      </div>
    </>
  )
}
