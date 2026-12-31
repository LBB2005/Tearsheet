// The run view: the New report page's place while a report is written (the design kit's "Unfold",
// Running). Under the heading, one card: the company, the time so far and about how long is left
// (paced by time, shared/pace.ts), the five stages with what each has done in plain words as it
// happens and how long it took, the AI calls made of those the report takes, and what the stage
// under way is doing now, each with its bar. When the report is ready a green box in the card has
// its rating and Open the report. If the run stops (the plan's usage limit, a sign-out, the engine
// restarting), a box there shows the engine's message and the reset time, with Resume (or, when the
// safety check stopped it, the check). A run that failed (no network, SEC blocking, any engine
// error) can't resume, so it offers Start again: the company written again after the same confirm
// as Refresh, an update of its last finished report or a full report (UI sweep, 15 Nov 2026).
// Cancel run sits in the toolbar (App.tsx). Under the card, the line's strip says what is up next,
// and a dashed row adds more companies. The card's only motion is the working stage's small spinner
// and the bars sliding, none of it under Reduce motion (styles.css). Beside it the globe's dots act
// out the stage (home/globeScene.ts): the company among its peers, the sources, the sections and
// the checks as each is done, then the rating spelled out. The logic is in run.ts.

import './home.css'

import { useEffect, useRef, useState, type ReactNode } from 'react'

import { about, clock, leftText, pace, usualTimes } from '../../shared/pace'
import type { CompanyRow } from '../../shared/protocol'
import { REPORT_STEPS } from '../../shared/steps'
import { at } from '../setup/parts'
import { money } from '../shell/Sidebar'
import type { ToolKind } from '../../shared/tools'
import { SignInAgain } from './fix'
import { Globe, useLineGroups } from './Globe'
import { runScene } from './globeScene'
import { aiCalls, doneFacts, lastNote, liveRows, runStep, runSub, stageLine, stageMark, stageTime, STAGES, TOTAL, type RunState } from './run'

export type { RunFailure, RunState } from './run'

function resetTime(iso: string): string {
  const when = new Date(iso)
  return Number.isNaN(when.getTime()) ? iso : when.toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' })
}

const timeOfDay = (ms: number) => new Date(ms).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })
const pct = (f: number) => `${(Math.min(1, Math.max(0, f)) * 100).toFixed(1)}%`

// The clock, once a second while the run goes.
function useNow(on: boolean): number {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (!on) return
    setNow(Date.now())
    const timer = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [on])
  return on ? now : Date.now()
}

// The finished report's base price, for the Done box; null until it is known, or if it can't be read.
function useBase(reportId: string | null): string | null {
  const [base, setBase] = useState<{ reportId: string; price: string } | null>(null)
  useEffect(() => {
    if (!reportId) return
    let live = true
    void window.tearsheet.getReportNumbers(reportId).then((r) => live && r.ok && r.result?.range && setBase({ reportId, price: money.format(r.result.range.base) }))
    return () => {
      live = false
    }
  }, [reportId])
  return base && base.reportId === reportId ? base.price : null
}

export interface RunViewProps {
  run: RunState
  ready: boolean
  resuming: boolean
  // The AI tool's safety check now, for a run the check stopped: Resume only once it passes.
  safety: 'failed' | 'running' | 'ok'
  // The writing tool, for a run a sign-out stopped: Sign in again, as on the home page.
  tool: ToolKind
  // "The button is on": Sign in again runs inside Tearsheet; off, it copies the paste command.
  buttonOn: boolean
  onResume: () => void
  // A new report on the company, for a run that can't resume. Without it (the company isn't
  // known, as in a test copy), the box has no button: the engine's message says why.
  onStartAgain?: () => void
  onRecheck: () => void
  onOpen: () => void
  // How many reports wait in the line after this one, and this one's place in it ("38 of 238"),
  // when the line has more than the one.
  more?: number
  // How many of the line's other reports are being written at the same time.
  beside?: number
  place?: string
  // About how many AI calls this report takes, until the engine has counted them.
  typicalCalls: number
  // Whether the report is an official prediction, once it is ready (the sidebar's list says).
  official?: boolean | null
  // The line's strip (home/LineParts.tsx): what is up next, or how each of its reports went.
  strip?: ReactNode
  // The dashed row that adds more companies to the line (home/Composer.tsx's AddMore), or, once
  // the report is ready, goes back to the empty page.
  adder?: ReactNode
  // The line waits for the plan's usage limit to reset and then resumes this report by itself:
  // what it waits for, in a sentence (home/line.ts's waitText), and when ("2:00 am").
  waiting?: string
  until?: string | null
  // The companies with a report, for the dots' colours on the globe.
  reports?: CompanyRow[]
}

const NONE: CompanyRow[] = []

export function RunView({ run, ready, resuming, safety, tool, buttonOn, onResume, onStartAgain, onRecheck, onOpen, more = 0, beside = 0, place, typicalCalls, official = null, strip, adder, waiting, until = null, reports = NONE }: RunViewProps) {
  const done = runStep(run, ready) === TOTAL
  const failure = run.failure
  const now = useNow(!done && !failure)
  const open = useRef<HTMLButtonElement>(null)
  const groups = useLineGroups()
  // The Done box's button takes the keyboard, so Return opens the report.
  useEffect(() => {
    if (done) open.current?.focus()
  }, [done])

  const base = useBase(done ? run.reportId : null)

  const lockedOut = failure?.code === 'LOCKDOWN_FAILED'
  const limit = failure?.code === 'USAGE_LIMIT'
  const resumable = failure?.resumable !== false
  let fix: ReactNode = resumable ? (
    <button className="btn2" disabled={resuming} onClick={onResume}>
      {resuming ? 'Resuming…' : limit ? 'Resume now' : 'Resume'}
    </button>
  ) : onStartAgain ? (
    <button className="btn2" onClick={onStartAgain}>
      Start again
    </button>
  ) : null
  if (lockedOut && safety === 'failed')
    fix = (
      <button className="btn2" onClick={onRecheck}>
        Run the check again
      </button>
    )
  else if (lockedOut && safety === 'running')
    fix = (
      <button className="btn2" disabled>
        Checking…
      </button>
    )
  const title = limit ? 'Paused at your plan’s usage limit' : lockedOut ? 'The safety check stopped the report' : 'The report stopped'

  const { left } = pace(run.steps, run.times, run.tally, now, run.seen)
  const rows = liveRows(run, ready, now)
  const ai = aiCalls(run, ready, typicalCalls)
  const facts = doneFacts(run, base, official)
  const usualTable = usualTimes(run.tally)
  const usual = REPORT_STEPS.reduce((sum, step) => sum + usualTable[step], 0)
  const rating = run.tally?.rating?.toLowerCase()
  const name = run.name && run.name !== run.ticker ? run.name : null
  // A stopped run's clock stands at its last note, so it doesn't count the time it waits.
  const end = done ? (run.readyAt ?? now) : failure ? lastNote(run) : now
  return (
    <div className="runv">
      <Globe companies={groups?.companies} reports={reports} scene={runScene(run, ready)} />
      <div className="hcol">
        <header className="pghead mv" style={at(0)}>
          <h2>New report</h2>
          <p>{runSub(run, ready, more, until, beside)}</p>
        </header>
        <section className="card rcpt mv" style={at(1)} aria-label="Report progress">
          <header className="rh">
            <div>
              <span>
                {done ? 'Written' : place ? `Writing report ${place}` : 'Writing'}, {done && run.readyAt ? `finished at ${timeOfDay(run.readyAt)}` : `started ${timeOfDay(run.startedAt)}`}
              </span>
              <h3>
                {run.ticker ?? run.name ?? 'New report'} {run.ticker && name && <span>{name}</span>}
              </h3>
            </div>
            <div className="rt">
              <span>
                {clock(end - run.startedAt)} <small>{done ? 'in all' : 'so far'}</small>
              </span>
              {!done && !failure && <span>{leftText(left)}</span>}
            </div>
          </header>
          <ol>
            {STAGES.map((stage, k) => {
              const mark = stageMark(run, ready, k)
              return (
                <li key={stage.name} className={mark === 'x' && limit ? 'x wait' : mark} aria-current={mark === 'now' ? 'step' : undefined}>
                  <i className="ck" aria-hidden="true" />
                  <b>{stage.name}</b>
                  <span className="dt">{stageLine(run, ready, k)}</span>
                  <span className="tm">{mark === 'x' ? (limit ? 'Paused' : 'Stopped') : stageTime(run, ready, k, now)}</span>
                </li>
              )
            })}
          </ol>
          {ai.total > 0 && (
            <div className="aic">
              <div className="fr">
                <span>AI calls</span>
                <span>
                  {ai.done} of {ai.exact ? '' : 'about '}
                  {ai.total}
                </span>
              </div>
              <div className="bar" role="progressbar" aria-label="AI calls" aria-valuemin={0} aria-valuemax={ai.total} aria-valuenow={Math.min(ai.done, ai.total)}>
                <i style={{ width: pct(ai.done / ai.total) }} />
              </div>
            </div>
          )}
          {rows.length > 0 && (
            <ul className="live" aria-label="Under way">
              {rows.map((row) => (
                <li key={row.name}>
                  <span>{row.name}</span>
                  {row.frac !== null && <i style={{ ['--w' as string]: pct(row.frac) }} />}
                </li>
              ))}
            </ul>
          )}
          {done && (
            <div className="rbox good">
              {facts.rating && <em className={rating ? `big ${rating}` : 'big'}>{facts.rating}</em>}
              <div>
                <p>
                  <b>{facts.title} in {facts.took}.</b> {facts.result}
                </p>
                {facts.claims && <p className="sm">{facts.claims}</p>}
              </div>
              <button ref={open} className="btn2 primary2" onClick={onOpen}>
                Open the report
              </button>
            </div>
          )}
          {failure && (
            <div className={limit ? 'rbox hold' : 'rbox bad'} role="alert">
              <div>
                <p>
                  <b>{title}.</b> {failure.message}
                </p>
                {failure.resetAt && !waiting && <p>Your usage resets at {resetTime(failure.resetAt)}.</p>}
                {waiting && <p>{waiting} Or resume it now.</p>}
                {!resumable && onStartAgain && <p>It can’t carry on from where it stopped. Start again asks first, then writes it again.</p>}
                {failure.fix && <SignInAgain kind={tool} buttonOn={buttonOn} />}
                {lockedOut && safety !== 'ok' && <p>{resumable ? 'Resume' : 'Start again'} comes back once the safety check passes.</p>}
                {run.reportId && <p>The report so far is saved, and opens from the sidebar.</p>}
              </div>
              {fix}
            </div>
          )}
        </section>
        {strip}
        {adder}
        {!failure && !done && (
          <p className="fine mv" style={at(3)}>
            Usually {about(usual)}. Keep using your Mac; Tearsheet tells you when it’s ready.
          </p>
        )}
      </div>
    </div>
  )
}
