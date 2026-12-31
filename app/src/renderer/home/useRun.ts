// The report being written: starting it, following its notes (progress and the live tally),
// Resume, Cancel run, and the Done card the run view waits on until Open the report. App's one
// notification listener hands each note to `onNote`. The run is named by the company the
// engine resolved, not by the query typed.
//
// The line (home/line.ts) writes several reports side by side. The engine starts each one itself
// and says so in `line_changed`; the run view follows one of them, without leaving the page you're
// on, and the others are listed under it (`beside`), each a click away. When the one it follows is
// done it moves to the next, and a report that stops the whole line takes its place. A line's report that is ready doesn't open by itself: it shows in the sidebar, and
// the last one waits on the Done card with the whole line listed under it. While a report is
// written, starting another adds it to the line.
//
// The run is kept in a ref as well as in state, and both change together (`track`), so a note
// handled straight after another sees what the first one did: a stopped run's `run_failed`
// comes just before its report so far (`report_ready`). The line is kept the same way.
//
// The safety check (first-run design §5): a report asked for while a check runs joins the line,
// which waits for it, instead of being refused. On a brand-new install, where the writing tool
// has never been checked and no check has passed while the app has been open, starting a report
// starts the full check first, and the report waits in the line for it.

import { useCallback, useEffect, useRef, useState, type MutableRefObject } from 'react'

import type { EngineNotification } from '../../preload/api'
import type { LineState, LockdownState, RunStarted } from '../../shared/protocol'
import { pageLeaveMs } from '../motion'
import type { Page } from '../nav'
import type { Notice } from '../overlays/Toast'
import type { ToolKind } from '../../shared/tools'
import type { SafetyState } from '../setup/state/safety'
import { refreshNote, type RefreshAsk } from '../shell/refresh'
import type { Batch } from './compose'
import { lineGoing, newlyUnstarted, PAUSES, REOPENED, SCHEDULED, writingNow } from './line'
import { freshNotes, refusal, withNote, type Beside, type RunNotes, type RunState } from './run'

// A cancelled run stops at its next step, and the engine says nothing when it has, so for a
// while afterwards "already running" most likely means the cancelled run is still stopping.
const STOPPING_MS = 5 * 60_000
// How often the toolbar's and the sidebar's time left are worked out again during a run.
const TICK_MS = 5000

export interface RunDeps {
  page: Page
  // The page being shown, or the one on its way in.
  target: MutableRefObject<Page>
  go: (page: Page) => void
  notify: (title: string, text?: string, tone?: Notice['tone']) => void
  loadCompanies: () => void
  loadTools: (force?: boolean) => void
  openReport: (reportId: string) => void
  // The AI tool's safety check failed during the run (the engine's gate).
  onLockdownFailed: (message: string) => void
  // The writing tool (primary_tool, or Claude Code): the one whose check a new install waits for.
  writer: ToolKind
  // App's safety state: this session's check, from the engine's notes.
  safety: SafetyState | null
  // The settings' stored checks, by tool (get_settings' lockdown).
  lockdown: Record<string, LockdownState>
  // Starts the full safety check for a tool; gives what went wrong, or null once it has started.
  startSafetyCheck: (tool: ToolKind) => Promise<string | null>
}

export function useRun({ page, target, go, notify, loadCompanies, loadTools, openReport, onLockdownFailed, writer, safety, lockdown, startSafetyCheck }: RunDeps) {
  const [run, setRun] = useState<RunState | null>(null)
  // Holds the run view on screen with its Done card until Open the report (or another page).
  const [readyHold, setReadyHold] = useState(false)
  const [resuming, setResuming] = useState(false)
  const current = useRef<RunState | null>(null)
  // The line as the engine last said (line_changed), or null until it has.
  const [line, setLineState] = useState<LineState | null>(null)
  const lineNow = useRef<LineState | null>(null)
  // Notes for every run the view doesn't show, by run: the line's others; a run not known yet
  // (run_report answers once step 1 is done, after its first notes); and a resume, which replays
  // from step 1 while its call is answered.
  const others = useRef(new Map<string, RunNotes>())
  const [, setOthers] = useState(0)
  const takeNotes = (runId: string): RunNotes => {
    const notes = others.current.get(runId) ?? freshNotes(Date.now())
    others.current.delete(runId)
    return notes
  }
  const resumingId = useRef<string | null>(null)
  const cancelled = useRef(new Set<string>())
  const cancelledAt = useRef(0)
  // The tools whose full check has passed while the app has been open (a test copy's check is
  // never stored, so the settings alone can't say).
  const passedNow = useRef(new Set<ToolKind>())
  if (safety?.done && safety.passed) passedNow.current.add(safety.tool)
  const checking = safety !== null && !safety.done

  const track = useCallback((next: RunState | null) => {
    current.current = next
    setRun(next)
  }, [])

  useEffect(() => {
    if (page !== 'home') setReadyHold(false)
  }, [page])

  // Follow a run that has started: the run view shows it. `show` goes to the home page as well,
  // for a report you started; the line's later reports leave you where you are.
  const begin = useCallback(
    (started: RunStarted, show = true) => {
      const notes = takeNotes(started.run_id)
      track({ runId: started.run_id, ticker: started.ticker, name: started.name, ...notes, reportId: null, readyAt: null, failure: null })
      setReadyHold(false)
      if (show) go('home')
    },
    [go, track]
  )

  // Show another of the line's reports in the run view; the one it showed goes on beside it.
  const show = useCallback(
    (runId: string) => {
      const item = writingNow(lineNow.current).find((i) => i.run_id === runId)
      const r = current.current
      if (!item || r?.runId === runId) return
      if (r && !r.reportId && !r.failure) others.current.set(r.runId, { steps: r.steps, times: r.times, tally: r.tally, seen: r.seen, startedAt: r.startedAt })
      begin({ run_id: runId, ticker: item.ticker, name: item.name }, false)
    },
    [begin]
  )

  // A new line from the engine. When the report the run view follows is done, it follows the next.
  const takeLine = useCallback(
    (next: LineState) => {
      const before = lineNow.current
      lineNow.current = next
      setLineState(next)
      for (const item of newlyUnstarted(before, next)) notify(`${item.ticker} didn’t start`, item.message ?? undefined, 'stop')
      for (const item of next.finished) if (item.run_id) others.current.delete(item.run_id)
      const r = current.current
      const going = writingNow(next).filter((item) => item.run_id && !cancelled.current.has(item.run_id))
      const writing = going.find((item) => item.run_id === r?.runId) ?? going[0]
      if (!writing?.run_id) {
        // One that failed at once: its note came before the line named it, so the line says it.
        const over = next.finished.find((item) => item.run_id === r?.runId && item.outcome === 'failed')
        if (over && r && !r.reportId && !r.failure)
          track({ ...r, failure: { message: over.message ?? '', code: over.code ?? 'ENGINE_ERROR', resetAt: null, fix: null, step: null, resumable: false } })
        return
      }
      // The report that paused the line stays, with its box, while the ones beside it finish.
      if (next.paused && r?.failure && r.runId !== writing.run_id) return
      if (r?.runId === writing.run_id) {
        // The engine resumed the stopped report itself, once the plan's usage limit had reset
        // (batch.py): the run view follows the replay, as after Resume.
        if (r.failure && before?.paused && !next.paused && resumingId.current !== r.runId) {
          track({ ...r, ...takeNotes(r.runId), reportId: null, readyAt: null, failure: null })
          setReadyHold(false)
        }
        return
      }
      begin({ run_id: writing.run_id, ticker: writing.ticker, name: writing.name }, false)
    },
    [begin, notify, track]
  )

  // The line as the engine has it when the window opens: it may come back paused from last
  // time, or be part-way through after the window reloaded.
  useEffect(() => {
    let live = true
    void window.tearsheet.getLine().then((r) => live && r.ok && r.result && takeLine(r.result))
    return () => {
      live = false
    }
  }, [takeLine])

  const onNote = useCallback(
    (note: EngineNotification) => {
      const p = note.params as Record<string, never>
      const r = current.current
      const mine = r !== null && r.runId === p.run_id
      // One of the line's own reports, being written now, and whether others are beside it.
      const item = writingNow(lineNow.current).find((i) => i.run_id === p.run_id)
      const lined = item !== undefined
      const more = writingNow(lineNow.current).length > 1
      if (note.method === 'progress' || note.method === 'run_tally') {
        const at = Date.now()
        if (mine && resumingId.current !== r.runId) track(withNote(r, note.method, p, at))
        else {
          others.current.set(p.run_id, withNote(others.current.get(p.run_id) ?? freshNotes(at), note.method, p, at))
          if (lined) setOthers((n) => n + 1)
        }
      } else if (note.method === 'line_changed') {
        takeLine(note.params as unknown as LineState)
      } else if (note.method === 'hello') {
        // The engine (re)started: after a restart it has the line back paused and says nothing
        // else, so the line is read again.
        void window.tearsheet.getLine().then((reply) => reply.ok && reply.result && takeLine(reply.result))
      } else if (note.method === 'report_ready') {
        loadCompanies()
        // A cancelled run that saved its report anyway: it shows in the sidebar, and nothing
        // opens by itself.
        if (cancelled.current.has(p.run_id)) return
        if (lined) return lineReady(p.run_id, p.report_id)
        openReport(p.report_id)
        if (!mine) return go('report')
        track({ ...r, reportId: p.report_id, readyAt: Date.now() })
        // A stopped run's report so far: the run view stays, with its red box and Resume.
        if (r.failure) return
        if (target.current !== 'home') return go('report')
        // On the run view, the Done card waits for Open the report. Going to the report, the
        // hold ends once the page has changed (above), so the run view stays while it leaves.
        setReadyHold(true)
      } else if (note.method === 'run_failed') {
        // Of the reports beside the one on show, only the first to stop the whole line takes the
        // view; a problem with just that company is said, and the line goes on.
        const next = (lineNow.current?.waiting.length ?? 0) > 0 ? ' The next one is starting.' : ''
        if (!mine && (!lined || cancelled.current.has(p.run_id))) return
        if (!mine && !PAUSES.has(p.code)) return notify(`${item?.ticker ?? 'A report'} stopped`, `${p.message}${next}`, 'stop')
        if (!mine && r?.failure) return void others.current.delete(p.run_id)
        const at: RunState = mine ? r : { runId: p.run_id, ticker: item?.ticker ?? null, name: item?.name ?? null, ...takeNotes(p.run_id), reportId: null, readyAt: null, failure: null }
        if (!mine && r && !r.reportId) others.current.set(r.runId, { steps: r.steps, times: r.times, tally: r.tally, seen: r.seen, startedAt: r.startedAt })
        track({ ...at, failure: { message: p.message, code: p.code, resetAt: p.reset_at, fix: p.fix_command, step: p.step, resumable: p.resumable === true } })
        setReadyHold(false)
        if (p.code === 'AUTH_EXPIRED') loadTools(true)
        if (p.code === 'LOCKDOWN_FAILED') onLockdownFailed(p.message)
        // A problem with just this company: the line moves on to the next one.
        if (lined && !PAUSES.has(p.code) && (next || more)) {
          notify(`${at.ticker ?? at.name ?? 'The report'} stopped`, `${p.message}${next}`, 'stop')
          return
        }
        go('home')
      } else if (note.method === 'engine_restarted') {
        // A restart ends the run with it, if it was still going: the engine marks it interrupted,
        // which Resume takes.
        if (r && !r.reportId && !r.failure) track({ ...r, failure: { message: 'The engine stopped and was restarted. You can resume the run.', code: 'ENGINE_ERROR', resumable: true } })
      } else if (note.method === 'engine_fatal') {
        // Stopped for good (its restart cap): nothing more comes, and nothing resumes until the
        // app opens again, when the run is interrupted and Resume takes it.
        if (r && !r.reportId && !r.failure) track({ ...r, failure: { message: 'Tearsheet’s engine stopped, so the report stopped too. Open Tearsheet again to resume it.', code: 'ENGINE_ERROR', resumable: false } })
      }

      // A report in the line is ready. It doesn't open by itself unless it is the last one and
      // the run view is on show, where the Done card waits with the whole line under it.
      function lineReady(runId: string, reportId: string) {
        const now = lineNow.current as LineState
        const ours = r !== null && r.runId === runId
        if (ours) track({ ...r, reportId, readyAt: Date.now() })
        // A stopped report so far: the red box stays, with Resume.
        if (ours && r.failure) return
        const label = (ours ? (r.ticker ?? r.name) : null) ?? item?.ticker ?? 'The report'
        if (now.waiting.length > 0 && now.paused === null) return notify(`${label} is ready`, 'It’s in the sidebar. The next one is starting.')
        if (more) return notify(`${label} is ready`, 'It’s in the sidebar.')
        if (!ours || target.current !== 'home') return notify('The line is done', 'Its reports are in the sidebar.')
        openReport(reportId)
        setReadyHold(true)
      }
    },
    [go, loadCompanies, loadTools, notify, onLockdownFailed, openReport, takeLine, target, track]
  )

  // Whether a new company would wait its turn: a report is being written, or the line has more.
  const isBusy = () => {
    const r = current.current
    return (r !== null && !r.reportId && !r.failure) || lineGoing(lineNow.current)
  }

  // A brand-new install: the writing tool has never been checked, so its full check starts before
  // the first report, which waits in the line for it.
  const unchecked = () => !checking && !lockdown[writer] && !passedNow.current.has(writer)

  // Start a report for a ticker or name. Gives what went wrong, or null once it has started.
  // While a report is being written (or the line has more to come), or a safety check runs, it
  // joins the line instead. On a brand-new install the full check starts first, and the report
  // waits in the line for it.
  const start = async (query: string): Promise<string | null> => {
    if (isBusy() || checking) return addOne(query, checking)
    if (unchecked()) {
      const problem = await startSafetyCheck(writer)
      return problem ?? addOne(query, true)
    }
    const reply = await window.tearsheet.runReport(query)
    if (reply.ok && reply.result) {
      begin(reply.result)
      return null
    }
    // A check the window hadn't heard of yet: the line waits for it.
    if (reply.error?.code === 'SAFETY_CHECK_RUNNING') return addOne(query, true)
    return refusal(reply.error?.code, reply.error?.message, Date.now() - cancelledAt.current < STOPPING_MS)
  }

  // `check`: a safety check runs, so the line waits for it first.
  const addOne = async (query: string, check = false): Promise<string | null> => {
    const reply = await window.tearsheet.addToLine([query])
    if (!reply.ok || !reply.result) return reply.error?.message || 'It couldn’t join the line.'
    const added = reply.result.items[0]
    if (!added) return reply.result.skipped[0]?.reason ?? 'It couldn’t join the line.'
    const waiting = reply.result.line.waiting.length
    let text = waiting > 1 ? `${waiting} waiting. It starts when the ones before it are done.` : 'It starts when this report is done.'
    if (check) text = waiting > 1 ? `${waiting} waiting. It starts when the safety check finishes and the ones before it are done.` : 'It starts when the safety check finishes.'
    notify(`${added.ticker} is in the line`, text)
    return null
  }

  // Start the line with the companies put together on the New report page (checked first), or add
  // them to it. They come in batches, by what becomes of those with a report. `startAt` holds the
  // line until then. The engine says when its first report has started, and the run view follows it.
  const startLine = async (batches: Batch[], startAt: string | null = null): Promise<string | null> => {
    if (unchecked()) {
      const problem = await startSafetyCheck(writer)
      if (problem) return problem
    }
    let line: LineState | null = null
    let why: string | null = null
    for (const { tickers, existing } of batches) {
      const reply = await window.tearsheet.addToLine(tickers, { existing, ...(startAt ? { startAt } : {}) })
      if (!reply.ok || !reply.result) why ??= reply.error?.message || 'The reports didn’t start.'
      else if (reply.result.items.length === 0) why ??= reply.result.skipped[0]?.reason ?? 'None of these could be added.'
      else line = reply.result.line
    }
    if (!line) return why ?? 'None of these could be added.'
    // The run view may have this page's place by now, so what didn't join is said on its own.
    if (why) notify('Some companies didn’t join the line', why, 'stop')
    // A stopped run waiting for Resume is put away, as New report does, unless the line is paused
    // on it: the companies then wait behind it.
    if (current.current?.failure && (line.paused === null || line.paused.code === SCHEDULED)) track(null)
    setReadyHold(false)
    return null
  }

  // Refresh (shell/refresh.ts): companies written again through the line, after the confirm, as
  // full reports or updated versions (with one company's ticked sections). You stay on the page
  // you're on; a note says they started, or are waiting their turn. `fresh`: none had a report yet
  // (a stock's right-click menu, Write a report…).
  const refresh = async (ask: RefreshAsk, fresh = false): Promise<string | null> => {
    const busy = isBusy()
    const reply = await window.tearsheet.addToLine(ask.tickers, { existing: ask.existing, ...(ask.sections ? { sections: ask.sections } : {}) })
    if (!reply.ok || !reply.result) return reply.error?.message || 'The reports didn’t start.'
    const added = reply.result.items
    if (added.length === 0) return reply.result.skipped[0]?.reason ?? 'None of these could be added.'
    const paused = reply.result.line.paused
    const note = refreshNote(added, { busy, paused: paused?.code === REOPENED ? null : paused, fresh })
    notify(note.title, note.text)
    return null
  }

  // × on a company waiting in the line.
  const removeFromLine = async (ticker: string) => {
    const reply = await window.tearsheet.removeFromLine(ticker)
    if (!reply.ok) notify(`${ticker} is still in the line`, reply.error?.message, 'stop')
  }

  // Cancel all: the report being written stops, and nothing else starts.
  const cancelAll = async () => {
    const r = current.current
    const writing = writingNow(lineNow.current)
    const reply = await window.tearsheet.clearLine()
    if (!reply.ok) return notify('The line didn’t cancel', reply.error?.message, 'stop')
    for (const item of writing) if (item.run_id) cancelled.current.add(item.run_id)
    if (r && !r.reportId) cancelled.current.add(r.runId)
    if (writing.length > 0 || (r && !r.reportId)) cancelledAt.current = Date.now()
    others.current.clear()
    track(null)
    setReadyHold(false)
    notify('Cancelled the line', `${writing.length > 1 ? 'The reports being written were' : 'The report being written was'} stopped, and nothing else will start. Finished reports stay in the sidebar.`)
  }

  // Carry on with the companies waiting: after Tearsheet opened again, or past a stopped report
  // without resuming it (it stays in the sidebar).
  const carryOn = async () => {
    const reply = await window.tearsheet.carryOnLine()
    if (!reply.ok) return notify('The line didn’t carry on', reply.error?.message, 'stop')
    if (current.current?.failure) track(null)
  }

  // Clear a line that came back from last time, without writing it.
  const clearLine = async () => {
    const reply = await window.tearsheet.clearLine()
    if (!reply.ok) notify('The line didn’t clear', reply.error?.message, 'stop')
  }

  // Resume a stopped run. The engine replays it from step 1 with its stored inputs, so its steps
  // start again; it keeps its company and its id. Resuming the report that paused the line
  // carries on with the line after it.
  const resume = async () => {
    const r = current.current
    if (!r || resuming) return
    setResuming(true)
    resumingId.current = r.runId
    others.current.delete(r.runId)
    const reply = await window.tearsheet.resume(r.runId)
    resumingId.current = null
    setResuming(false)
    const now = current.current
    if (reply.ok && reply.result && now && now.runId === r.runId) {
      // The replay's notes that came in while the call was answered (read afresh: they
      // arrived during the await).
      const notes = takeNotes(r.runId)
      const { ticker, name } = reply.result
      track({ ...now, ...notes, ticker: ticker ?? now.ticker, name: name ?? now.name, reportId: null, readyAt: null, failure: null })
      setReadyHold(false)
      go('home')
      return
    }
    others.current.delete(r.runId)
    if (!reply.ok) {
      const why = reply.error?.code === 'SAFETY_CHECK_RUNNING' ? 'The safety check is running. Resume the report once it finishes.' : refusal(reply.error?.code, reply.error?.message, false)
      notify('The report didn’t resume', why, 'stop')
    }
  }

  // Cancel run: the engine stops it at the next step. Nothing more is heard of it. In the line,
  // the next report then starts.
  const cancel = async () => {
    const r = current.current
    if (!r) return
    const reply = await window.tearsheet.cancel(r.runId)
    if (!reply.ok) return notify('The report didn’t cancel', reply.error?.message, 'stop')
    // The engine had no such run going: it has just ended, and its own note says how.
    if (reply.result?.ok === false) return notify('The report had already finished')
    cancelled.current.add(r.runId)
    cancelledAt.current = Date.now()
    if (current.current?.runId === r.runId) track(null)
    const label = r.ticker ?? r.name
    const next = (lineNow.current?.waiting.length ?? 0) > 0 && writingNow(lineNow.current).some((i) => i.run_id === r.runId)
    notify(label ? `Cancelled the ${label} report` : 'Cancelled the report', next ? 'No report was saved. The next one in the line is starting.' : 'No report was saved. Start it again any time.')
  }

  // New report on the home page puts a stopped run away, so a new one can start, and closes a
  // Done card.
  const putAway = () => {
    if (current.current?.failure) track(null)
    setReadyHold(false)
  }

  // The Done card's Open the report.
  const openReady = () => go('report')

  const running = run !== null && !run.reportId && !run.failure
  // While a run goes, a tick every few seconds keeps the time left in the toolbar and the
  // sidebar current between the engine's notes.
  const [, setTick] = useState(0)
  useEffect(() => {
    if (!running) return
    const timer = window.setInterval(() => setTick((n) => n + 1), TICK_MS)
    return () => window.clearInterval(timer)
  }, [running])
  // The run the view shows, kept while it leaves after Cancel run, and between the line's reports.
  const last = useRef(run)
  if (run) last.current = run
  // The home page shows the run view while a run goes, while a stopped one waits for Resume,
  // for the "report ready" moment, and while the line has more to come.
  const showsRun = (run !== null && (!run.reportId || run.failure !== null)) || readyHold || (lineGoing(line) && last.current !== null)

  // Between the home page and the run view, the other one takes its place at once, as pages do
  // (motion.ts); under Animations Full, the one on screen first fades and lifts away. Away from
  // home, the choice just follows.
  const [shownRun, setShownRun] = useState(showsRun)
  const [swapping, setSwapping] = useState(false)
  useEffect(() => {
    const away = pageLeaveMs()
    if (showsRun === shownRun || page !== 'home' || away === 0) {
      setShownRun(showsRun)
      setSwapping(false)
      return
    }
    setSwapping(true)
    const timer = window.setTimeout(() => {
      setShownRun(showsRun)
      setSwapping(false)
    }, away)
    return () => window.clearTimeout(timer)
  }, [showsRun, shownRun, page])

  const view = shownRun ? (run ?? last.current) : null

  // The line's other reports being written, for the list under the run view.
  const beside: Beside[] = writingNow(line).flatMap((item) => {
    const id = item.run_id
    if (!id || id === view?.runId || cancelled.current.has(id)) return []
    return [{ item, run: { runId: id, ticker: item.ticker, name: item.name, ...(others.current.get(id) ?? freshNotes(Date.now())), reportId: null, failure: null } }]
  })

  return {
    run,
    running,
    readyHold,
    view,
    swapping,
    resuming,
    line,
    beside,
    show,
    onNote,
    start,
    startLine,
    // Whether a company added now would wait its turn.
    busy: running || lineGoing(line),
    refresh,
    removeFromLine,
    cancelAll,
    carryOn,
    clearLine,
    resume,
    cancel,
    putAway,
    openReady
  }
}
