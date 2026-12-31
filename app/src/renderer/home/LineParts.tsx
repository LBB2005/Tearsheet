// The line's parts on screen (home/line.ts has the logic; home/Composer.tsx puts companies in it):
// - LineStrip, under the run view's card: "Up next" while the line goes, with "37 of 212 done,
//   about 12 hours left", each company with a × to take it out (folded past a dozen), Add a
//   company and Cancel all; when the line is paused, what it waits for and how to go on; and once
//   the line is done, how each report went, each one opening from the list. Each company there
//   has the stock menu on a right-click (stock/menu.ts); a waiting one's adds Take out of the line.
// - LinePaused, at the top of the New report page: reports waiting in a line that isn't going (set
//   for tonight or for when usage resets, left from when Tearsheet closed, behind a problem such as
//   a sign-out, or waiting for the plan's usage to reset), each with its ×, to start now or clear.
//   Behind a safety check that didn't pass, only the check again or Cancel all.
// - LineWaiting, in the same place: reports waiting for the safety check under way, before any
//   report has been written (first-run design §5).

import { useState } from 'react'

import type { LineItem, LineState } from '../../shared/protocol'
import { at } from '../setup/parts'
import { leftText, pace } from '../../shared/pace'
import { useStockMenu } from '../stock/StockMenu'
import { ConfirmButton } from './Confirm'
import type { Beside } from './run'
import { runStep, STAGES, stageOf } from './run'
import { HOME_ICONS as I } from './icons'
import {
  clockTime,
  doneCount,
  isUpdate,
  lineProgress,
  linePlace,
  outcomeText,
  plural,
  REOPENED,
  SAFETY_PAUSES,
  safetyPause,
  safetyPauseText,
  SCHEDULED,
  USAGE_WEEK,
  waitsByItself,
  waitText,
  writesAgain,
  writingNow
} from './line'

// Companies and finished reports shown before the rest are folded.
const FOLD_CHIPS = 14
const FOLD_DONE = 8

const count = (n: number) => n.toLocaleString('en-US')

// The companies waiting, each with × to take it out of the line; a long line folds.
function Waiting({ items, onRemove }: { items: LineItem[]; onRemove: (ticker: string) => void }) {
  const stockMenu = useStockMenu()
  const [all, setAll] = useState(false)
  return (
    <ul className="chips" aria-label="Waiting">
      {(all ? items : items.slice(0, FOLD_CHIPS)).map((item) => (
        <li key={item.ticker} title={item.name} {...stockMenu.bind({ ticker: item.ticker, name: item.name }, { more: [{ kind: 'item', label: 'Take out of the line', onSelect: () => onRemove(item.ticker) }] })}>
          <b>{item.ticker}</b>
          {isUpdate(item) && <small>update</small>}
          <button className="x4" aria-label={`Take ${item.ticker} out of the line`} onClick={() => onRemove(item.ticker)}>
            {I.x}
          </button>
        </li>
      ))}
      {items.length > FOLD_CHIPS && (
        <li className="more">
          <button aria-expanded={all} onClick={() => setAll((on) => !on)}>
            {all ? 'Show fewer' : `and ${count(items.length - FOLD_CHIPS)} more`}
          </button>
        </li>
      )}
    </ul>
  )
}

// The line's other reports being written at the same time as the one in the card above, each with
// its stage, bar and time left. A click shows that one in the card instead.
export function LineBeside({ runs, onShow }: { runs: Beside[]; onShow: (runId: string) => void }) {
  if (runs.length === 0) return null
  const now = Date.now()
  return (
    <section className="card linestrip mv" style={at(2)} aria-label="Also being written">
      <div className="lh">
        <h3>Also being written</h3>
      </div>
      <ul className="beside">
        {runs.map(({ item, run }) => {
          const { progress, left } = pace(run.steps, run.times, run.tally, now, run.seen)
          return (
            <li key={run.runId}>
              <button aria-label={`Show the ${item.ticker} report`} title={item.name} onClick={() => onShow(run.runId)}>
                <b>{item.ticker}</b>
                <span>{STAGES[stageOf(runStep(run, false))].name}</span>
                <i role="progressbar" aria-label={`${item.ticker} progress`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(progress * 100)}>
                  <em style={{ width: `${(progress * 100).toFixed(1)}%` }} />
                </i>
                <small>{leftText(left)}</small>
              </button>
            </li>
          )
        })}
      </ul>
    </section>
  )
}

export interface LineStripProps {
  line: LineState
  // The run the view shows, so a finished line's list shows only under one of its own reports.
  runId: string
  // One report's usual time, in seconds, for the time the rest will take.
  perReport: number
  onRemove: (ticker: string) => void
  onAdd: () => void
  onCancelAll: () => void
  onCarryOn: () => void
  onOpen: (reportId: string) => void
  // Behind a stopped or unfinished safety check: run it again.
  onRecheck?: () => void
}

export function LineStrip({ line, runId, perReport, onRemove, onAdd, onCancelAll, onCarryOn, onOpen, onRecheck }: LineStripProps) {
  const [allDone, setAllDone] = useState(false)
  const writing = writingNow(line).length
  const ours = writingNow(line).some((item) => item.run_id === runId) || line.finished.some((item) => item.run_id === runId)
  const pause = line.paused !== null && line.paused.code !== REOPENED ? line.paused : null
  const paused = pause !== null
  // A safety pause: carrying on would skip the full check. A stopped or unfinished check paused
  // no report of its own, so it says why and offers the check; a failed one's run has its box.
  const safe = paused && safetyPause(pause?.code)
  const checkPause = paused && SAFETY_PAUSES.has(pause?.code ?? '')
  const going = line.writing !== null || line.waiting.length > 0
  if (going || paused) {
    const n = line.waiting.length
    // Nothing waiting: the stop box's Resume, or the card above, says it all.
    if ((!ours || paused) && n === 0) return null
    const byItself = waitsByItself(pause)
    const week = pause?.code === USAGE_WEEK
    // The card above says what its own run waits for.
    const said = byItself && pause?.run_id === runId
    return (
      <section className="card linestrip mv" style={at(2)} aria-label="Up next">
        <div className="lh">
          <h3>Up next</h3>
          {linePlace(line).total > 1 && <span>{lineProgress(line, perReport)}</span>}
          <div>
            {!paused && (
              <button className="btn2 quiet" onClick={onAdd}>
                {I.plus}
                Add a company
              </button>
            )}
            <ConfirmButton
              quiet
              label="Cancel all"
              question={writing > 0 ? `Stop ${writing === 1 ? 'this report' : `these ${writing} reports`}${n > 0 ? ` and drop the ${count(n)} waiting` : ''}?` : `Drop the ${count(n)} waiting?`}
              yes="Cancel all"
              no="Keep going"
              onConfirm={onCancelAll}
            />
          </div>
        </div>
        {pause && !said && (
          <p className={byItself || week ? 'wait' : 'why'} role={byItself || week ? 'status' : undefined}>
            {byItself || week ? waitText(pause) : checkPause ? safetyPauseText(pause.code, pause.message) : pausedWhy(line, n)}
          </p>
        )}
        {n > 0 ? <Waiting items={line.waiting} onRemove={onRemove} /> : <p className="wait">{writing > 1 ? 'These are the last ones.' : 'This is the last one.'}</p>}
        {pause && ((checkPause && onRecheck) || (!safe && n > 0)) && (
          <div className="row">
            {checkPause && onRecheck && (
              <button className="btn2" onClick={onRecheck}>
                Run it again
              </button>
            )}
            {!safe && n > 0 && (
              <button className={week ? 'btn2 primary2' : 'btn2'} onClick={onCarryOn}>
                {week ? 'Carry on' : carryOnLabel(line, true)}
              </button>
            )}
          </div>
        )}
      </section>
    )
  }
  if (!ours || line.finished.length < 2) return null
  const done = allDone ? line.finished : line.finished.slice(-FOLD_DONE)
  return (
    <section className="card linestrip mv" style={at(2)} aria-label="This line">
      <div className="lh">
        <h3>{plural(line.finished.length, 'report', 'reports')} in this line</h3>
        <span>{doneCount(line.finished)}</span>
      </div>
      <ul className="done hair" aria-label="How each went">
        {done.map((item) => (
          <DoneRow key={`${item.run_id ?? ''}-${item.ticker}`} item={item} onOpen={onOpen} />
        ))}
      </ul>
      {line.finished.length > FOLD_DONE && (
        <button className="link4" aria-expanded={allDone} onClick={() => setAllDone((on) => !on)}>
          {allDone ? 'Show fewer' : `Show all ${count(line.finished.length)}`}
        </button>
      )}
    </section>
  )
}

// What going on does: a line set for later, or waiting for the plan's usage, starts now, past the
// stopped report it waits to resume, if there is one. `above`: that report is on screen.
function carryOnLabel(line: LineState, above: boolean): string {
  const pause = line.paused
  if (pause?.code === SCHEDULED) return 'Start now'
  if (pause?.run_id && (above || waitsByItself(pause))) return 'Skip it and carry on'
  return waitsByItself(pause) ? 'Carry on now' : 'Carry on'
}

// Why the line waits, and what going on does: Resume carries on with the stopped report; a
// report that can't resume (it failed, or never started) is written again by Carry on.
function pausedWhy(line: LineState, n: number): string {
  const rest = `the ${n === 1 ? 'one' : n.toLocaleString('en-US')} waiting`
  if (line.paused?.run_id) return `The line is paused. Resume carries on with this report, then ${rest}.`
  const again = writesAgain(line)
  if (again) return `The line is paused. Carry on starts ${again.ticker} again, then ${rest}.`
  return `The line is paused. Carry on goes on with ${rest}.`
}

function DoneRow({ item, onOpen }: { item: LineItem; onOpen: (reportId: string) => void }) {
  const tone = item.outcome === 'ready' ? 'ok' : item.outcome === 'cancelled' ? 'muted' : 'bad'
  const stockMenu = useStockMenu()
  return (
    <li {...stockMenu.bind({ ticker: item.ticker, name: item.name, ...(item.report_id ? { reportId: item.report_id } : {}) })}>
      <i className={tone} aria-hidden="true" />
      <b>{item.ticker}</b>
      {isUpdate(item) && <small>update</small>}
      <span title={item.message ?? undefined}>{outcomeText(item)}</span>
      {item.report_id && (
        <button className="btn2" aria-label={`Open the ${item.ticker} report`} onClick={() => onOpen(item.report_id as string)}>
          Open
        </button>
      )}
    </li>
  )
}

export interface LinePausedProps {
  line: LineState
  onCarryOn: () => void
  // Cancel all: nothing here is being written, so it only empties the line.
  onClear: () => void
  onRemove: (ticker: string) => void
  // Behind a safety check that didn't pass (line.ts safetyPause): the full check again. Carry on
  // is hidden, since it would skip the check.
  onRecheck: () => void
  onCancelAll: () => void
  // A check runs now, so Run it again waits for it.
  checking?: boolean
  // This session's reason for a failed check, said in place of the engine's message.
  checkReason?: string | null
  // The writing tool's check has passed since a LOCKDOWN_FAILED pause: going on is safe again,
  // as it was before (the paused report's Resume, or Carry on).
  checkPassed?: boolean
}

export function LinePaused({ line, onCarryOn, onClear, onRemove, onRecheck, onCancelAll, checking = false, checkReason = null, checkPassed = false }: LinePausedProps) {
  const pause = line.paused
  const n = line.waiting.length
  const check = pause !== null && safetyPause(pause.code) && !(pause.code === 'LOCKDOWN_FAILED' && checkPassed)
  const week = pause?.code === USAGE_WEEK
  const [title, text] = pausedWords(line, check, checkReason)
  return (
    <section className={pause?.code === 'LOCKDOWN_FAILED' && check ? 'card linestrip bad mv' : 'card linestrip mv'} style={at(1)} aria-label="The line">
      <div className="lh">
        <h3 role="status">{title}</h3>
        <div>
          {check ? (
            <button className="btn2 sm" disabled={checking} onClick={onRecheck}>
              {checking ? 'Checking…' : 'Run it again'}
            </button>
          ) : (
            <button className={week ? 'btn2 primary2 sm' : 'btn2 sm'} onClick={onCarryOn}>
              {week ? 'Carry on' : carryOnLabel(line, false)}
            </button>
          )}
          <ConfirmButton quiet label="Cancel all" question={`Drop the ${count(n)} waiting?`} yes="Cancel all" no="Keep them" onConfirm={check ? onCancelAll : onClear} />
        </div>
      </div>
      {text && <p className="wait">{text}</p>}
      <Waiting items={line.waiting} onRemove={onRemove} />
    </section>
  )
}

// A waiting line's heading, and what it waits for.
function pausedWords(line: LineState, check: boolean, checkReason: string | null): [string, string | null] {
  const pause = line.paused
  const waiting = `${plural(line.waiting.length, 'report is', 'reports are')} waiting.`
  if (!pause) return ['The line is paused', waiting]
  if (check) return ['The line is paused', `${safetyPauseText(pause.code, pause.message, checkReason)} ${waiting}`]
  // The engine says which: waiting when Tearsheet closed, or set to start while it was closed.
  if (pause.code === REOPENED) return [pause.message.replace(/\.$/, ''), null]
  if (pause.code === SCHEDULED && pause.wait_until) return [`The line starts at ${clockTime(pause.wait_until)}`, 'It starts by itself. Keep Tearsheet open; it keeps your Mac awake until then.']
  if (pause.code === USAGE_WEEK) return ['Your weekly usage is past 80%', waitText(pause)]
  if (waitsByItself(pause)) return ['The line is waiting', waitText(pause)]
  return ['The line is paused', `${pause.message} ${waiting}`]
}

// Reports waiting for the safety check under way, before any report runs: they start once it
// passes (first-run design §5, CUJ 6).
export function LineWaiting({ line, n, total, onRemove }: { line: LineState; n: number; total: number; onRemove: (ticker: string) => void }) {
  return (
    <section className="card linestrip mv" style={at(1)} aria-label="Waiting for the safety check">
      <div className="lh">
        <h3 role="status">
          {plural(line.waiting.length, 'report starts', 'reports start')} when the safety check finishes ({n} of {total})
        </h3>
      </div>
      <Waiting items={line.waiting} onRemove={onRemove} />
    </section>
  )
}
