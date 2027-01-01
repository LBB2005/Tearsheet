// The app shell: the sidebar, the toolbar and the page frame, routed by page. It opens on the
// first-time setup until setup is finished (setup_done), and on the home page after that. Home is
// New report, and shows the run view while a report is written (home/useRun.ts). The report page
// keeps its state in report/useReport.ts, so the toolbar, the menus and the flag sheet share it.
// The prediction log grades through the same gradeDue as the launch, so the sidebar's status line
// follows it; Settings shares the AI tools and this session's safety check with the sidebar.
// The AI tools arrive from the main process as tools_changed notes, so nothing here polls. After
// setup, a safety check under way shows its chip in the toolbar, with Stop the check (CUJ 6).

import { useCallback, useEffect, useLayoutEffect, useRef, useState, type Dispatch, type SetStateAction } from 'react'

import type { MenuCommand } from '../main/menu'
import type { CallResult, EngineNotification, ToolStatus } from '../preload/api'
import { leftText, pace, usualTimes } from '../shared/pace'
import type { ToolKind } from '../shared/tools'
import type { CompanyRow, GradeResult, SearchHit, SettingsResult } from '../shared/protocol'
import { bootView, GIVE_UP_AFTER_MS, STARTING_AFTER_MS } from './boot'
import { forgetOldChartPrefs, setSidebarHidden, sidebarHidden } from './chart/prefs'
import { HOME_ICONS } from './home/icons'
import { callsPerReportOf, clockTime, isUpdate, linePlace, writingNow, pausedText, perReportOf, usualReport, waitsForCheck, waitText, writesAgain } from './home/line'
import { ConfirmButton } from './home/Confirm'
import { AddMore } from './home/Composer'
import { LinePaused, LineBeside, LineStrip, LineWaiting } from './home/LineParts'
import { runTitle } from './home/run'
import { RunView } from './home/RunView'
import { useRun } from './home/useRun'
import { Mark } from './mark/Mark'
import { leaveMs, pageEntrance, pageLeaveMs, reduced } from './motion'
import { nextCompany, safetyFailed, safetyUnfinished, shortDate, statusLine, type Page } from './nav'
import { FlagSheet } from './overlays/FlagSheet'
import { LookUp } from './overlays/LookUp'
import { RefreshSheet } from './overlays/RefreshSheet'
import { Toast, type Notice } from './overlays/Toast'
import { downloadToast } from './report/downloads'
import { Ask } from './pages/Ask'
import { Home } from './pages/Home'
import { Log } from './pages/Log'
import { Watch } from './pages/Watch'
import { useAsk } from './ask/useAsk'
import { DigLead, TakeButton, type DigTop, type TakeTool } from './dig/DigBar'
import { Dig } from './pages/Dig'
import { Report, ReportSubtitle, ReportTools } from './pages/Report'
import { Settings } from './pages/Settings'
import { Setup } from './pages/Setup'
import { listBar } from './report/bar'
import { ReportBar, reportDateLabel } from './report/ReportBar'
import { useReport } from './report/useReport'
import { topicName, type Topic } from './settings/topics'
import { nextView, reportSubtitle } from './report/view'
import { SafetyChip, SafetyPopover } from './setup/SafetyChip'
import { applySafetyNote, SAFETY_CALLS, safetyFromRunning, safetyStarted, safetyView, type SafetyState } from './setup/state/safety'
import { TOOL_TEXT } from './setup/words'
import type { Refreshing } from './shell/refresh'
import type { SideList } from './shell/Chats'
import { draws, swap, whenSettled } from './shell/hold'
import { ProfileSheet } from './shell/Profile'
import { Sidebar, SidebarButton } from './shell/Sidebar'
import { SidebarSizer } from './shell/SidebarSizer'
import { Toolbar } from './shell/Toolbar'
import { UpdateBanner } from './shell/UpdateBanner'
import { useMarks } from './shell/useMarks'
import { useWide } from './shell/useWide'
import { Startup, type StartupState } from './startup/Startup'
import { StockMenuProvider } from './stock/StockMenu'

// The soft lights behind the window's panes (styles.css .lights).
const Lights = () => (
  <div className="lights" aria-hidden="true">
    <i />
    <i />
    <i />
  </div>
)

// The window, under the start-up globe while the engine starts (startup/Startup.tsx). With Reduce
// motion, or Animations Off, there is no globe.
export function App() {
  const [start, setStart] = useState<StartupState>('waiting')
  const [globe] = useState(() => !reduced())
  return (
    <>
      {globe && <Startup state={start} />}
      <AppWindow globe={globe} onStart={setStart} />
    </>
  )
}

// A setter for one company's entry, the same function each time it is asked for.
function useKeyed<T>(set: Dispatch<SetStateAction<Record<number, T>>>) {
  const made = useRef(new Map<number, (value: T) => void>())
  return (cik: number) => {
    const had = made.current.get(cik)
    if (had) return had
    const one = (value: T) => set((all) => ({ ...all, [cik]: value }))
    made.current.set(cik, one)
    return one
  }
}

type DigStock = { cik: number; ticker: string }
interface Coming {
  page: Page
  dig: DigStock | null
}

function AppWindow({ globe, onStart }: { globe: boolean; onStart: (state: StartupState) => void }) {
  const wide = useWide()
  const [page, setPage] = useState<Page>('home')
  // A page being put together out of sight, until it can take the place of the one on show
  // (shell/hold.ts).
  const [coming, setComing] = useState<Coming | null>(null)
  // False until the settings say whether to open on setup or on home. Until then the window
  // shows the start-up globe, then "Starting Tearsheet…", or why the engine can't start (boot.ts).
  const [booted, setBooted] = useState(false)
  const [bootSettings, setBootSettings] = useState<SettingsResult | null>(null)
  const [bootError, setBootError] = useState<string | null>(null)
  const [waited, setWaited] = useState(0)
  const [bootTry, setBootTry] = useState(0)
  // Into the app from setup: the sidebar opens by width while the home page fades up.
  const [opening, setOpening] = useState(false)
  const [leaving, setLeaving] = useState(false)
  const [openReport, setOpenReport] = useState<string | null>(null)
  const [fatal, setFatal] = useState<string | null>(null)
  const [companies, setCompanies] = useState<CompanyRow[]>([])
  // False until the first list arrives, so the home page knows a new user from a returning one.
  const [listed, setListed] = useState(false)
  // Past predictions being graded (grade_due); no report starts until it is done. `graded`
  // counts the gradings finished, so the home page asks for the predictions again.
  const [grading, setGrading] = useState(false)
  const [graded, setGraded] = useState(0)
  const [tools, setTools] = useState<ToolStatus[]>([])
  const [primaryTool, setPrimaryTool] = useState<string | null>(null)
  // This session's safety check; setup's chip and the sidebar's status line both read it.
  const [safety, setSafety] = useState<SafetyState | null>(null)
  // Kept between launches (chart/prefs.ts, sidebar.hidden).
  const [sideHidden, setSideHidden] = useState(sidebarHidden)
  // An earlier version kept the chart's last width; it opens at Half now.
  useEffect(() => forgetOldChartPrefs(), [])
  const [sideOver, setSideOver] = useState(false)
  // True while a drag on the sidebar's edge would close it (shell/SidebarSizer.tsx).
  const [sideClosing, setSideClosing] = useState(false)
  const [lookUp, setLookUp] = useState(false)
  // The profile picture's sheet (shell/Profile.tsx).
  const [picking, setPicking] = useState(false)
  // The Refresh confirm's companies, while it shows (shell/refresh.ts).
  const [refreshing, setRefreshing] = useState<Refreshing[] | null>(null)
  // The look-up box opened from the line's Add a company: a pick joins the line.
  const lookUpAdds = useRef(false)
  const [finding, setFinding] = useState(false)
  const [findFocus, setFindFocus] = useState(0)
  const [notice, setNotice] = useState<Notice | null>(null)
  // The prediction log's line in the toolbar ("2 logged, 0 graded"), once it has loaded.
  const [logLine, setLogLine] = useState<string | undefined>(undefined)
  // The watchlist (pages/Watch.tsx): its toolbar line, a counter that makes it load again (an
  // alert check, a finished report, the line), the company a Mac notification opened, and the
  // sidebar's count of companies with alerts not yet seen.
  const [watchLine, setWatchLine] = useState<string | undefined>(undefined)
  const [watchRefresh, setWatchRefresh] = useState(0)
  const [watchFocus, setWatchFocus] = useState<{ cik: number; n: number } | null>(null)
  const [watchCount, setWatchCount] = useState(0)
  // Dig deeper (pages/Dig.tsx): the company on show, and what its toolbar needs from the page.
  const [digOf, setDigOf] = useState<DigStock | null>(null)
  // By company: another company's page can be on its way in while one is on show.
  const [digTops, setDigTops] = useState<Record<number, DigTop>>({})
  const [digTakes, setDigTakes] = useState<Record<number, TakeTool | null>>({})
  // The sidebar's list: Reports, or Ask's chats (shell/Chats.tsx).
  const [sideList, setSideList] = useState<SideList>('reports')
  // The Settings topic shown. It stays put between visits, and the toolbar names it.
  const [settingsTopic, setSettingsTopic] = useState<Topic>('general')
  // The profile menu's "Keyboard shortcuts" lands on that part of About and help, once.
  const [settingsSpot, setSettingsSpot] = useState<'shortcuts' | null>(null)
  // The safety chip's popover in the toolbar, after setup.
  const [chipOpen, setChipOpen] = useState(false)
  // "The button is on" (first-run design item 29): asked of the main process once at start, so
  // setup, the home page, the run view and Settings show the Install button or the paste command.
  // No window file reads the build switch itself.
  const [buttonOn, setButtonOn] = useState<boolean | null>(null)

  // The page being shown, or the one on its way in while the old one leaves.
  const target = useRef<Page>('home')
  // The page Settings was opened from: Esc and ⌘, go back to it.
  const beforeSettings = useRef<Page>('home')
  const switchTimer = useRef<number | undefined>(undefined)
  const noticeId = useRef(0)
  // The home page's field, for ⌘K.
  const homeField = useRef<HTMLInputElement>(null)

  const pageNow = useRef<{ page: Page; dig: DigStock | null }>({ page, dig: digOf })
  pageNow.current = { page, dig: digOf }
  const digTarget = useRef<DigStock | null>(null)
  const show = useCallback((next: Page) => {
    setPage(next)
    if (next === 'dig') setDigOf(digTarget.current)
    setComing(null)
  }, [])
  const comingNow = useRef(coming)
  comingNow.current = coming
  const comingBox = useRef<HTMLElement>(null)
  useLayoutEffect(() => {
    if (!coming || !comingBox.current) return
    return whenSettled(comingBox.current, coming.page === 'report', () => swap(() => void (comingNow.current === coming && show(coming.page))))
  }, [coming, show])

  // Change pages: the new page is put together behind the one on show, then takes its place whole,
  // with its toolbar, in one quick fade (shell/hold.ts).
  // Under Animations Full the new page then plays its entrance (motion.ts). Leaving setup, its last
  // step first fades and lifts away.
  const go = useCallback((next: Page, dig?: DigStock) => {
    // The sidebar's list follows what was opened, whichever way, even on the page already showing:
    // a report (or Dig deeper on one) picks Reports, and Ask picks Chats.
    if (next === 'report' || next === 'dig') setSideList('reports')
    else if (next === 'ask') setSideList('chats')
    if (next === target.current && (!dig || dig.cik === digTarget.current?.cik)) return
    if (dig) digTarget.current = dig
    if (next === 'settings') beforeSettings.current = target.current === 'setup' ? 'home' : target.current
    const fromSetup = target.current === 'setup'
    target.current = next
    window.clearTimeout(switchTimer.current)
    const away = pageLeaveMs()
    if (away === 0 || (draws() && !fromSetup)) {
      setLeaving(false)
      // Back to the page still on show: what was on its way in is dropped.
      const on = pageNow.current
      if (next === on.page && (next !== 'dig' || on.dig?.cik === digTarget.current?.cik)) setComing(null)
      else if (draws() && !fromSetup) setComing({ page: next, dig: next === 'dig' ? digTarget.current : null })
      else show(next)
      return
    }
    setLeaving(true)
    switchTimer.current = window.setTimeout(() => {
      show(next)
      setLeaving(false)
    }, away)
  }, [])
  // Dig deeper on a company, from any surface: its page, freshly loaded.
  const openDig = useCallback(
    (stock: DigStock) => {
      setSideOver(false)
      go('dig', stock)
    },
    [go]
  )
  // How the page frame comes in, asked once each time it does (its key changes): built up part
  // by part (`enter`), or with one quick fade (`quiet`).
  const frameKey = useRef<string | null>(null)
  const builds = useRef(false)

  const notify = useCallback((title: string, text?: string, tone?: Notice['tone'], extra?: Pick<Notice, 'action' | 'ms'>) => {
    noticeId.current += 1
    setNotice({ id: noticeId.current, title, text, tone, ...extra })
  }, [])

  const loadCompanies = useCallback(() => {
    void window.tearsheet.listCompanies().then((r) => {
      if (!r.ok || !r.result) return
      setCompanies(r.result)
      setListed(true)
    })
  }, [])
  const loadTools = useCallback((force = false) => {
    void window.tearsheet.getTools(force).then(setTools)
  }, [])

  // Grade whatever has come due each time the app opens (design item 48). The engine answers it
  // off its request loop, so look-ups go on meanwhile; it waits behind any run, and no report
  // starts until it is done. Grading may update prices. During setup it waits until setup is
  // finished, so it can't hold up the key checks. The prediction log's Grade what is due comes
  // here too, and gets the engine's answer (null if it never came).
  const gradeDue = useCallback((): Promise<CallResult<GradeResult> | null> => {
    setGrading(true)
    const done = () => {
      setGrading(false)
      setGraded((n) => n + 1)
      loadCompanies()
    }
    const asked = window.tearsheet.gradeDue()
    asked.then(done, done)
    return asked.catch(() => null)
  }, [loadCompanies])

  useEffect(() => {
    loadCompanies()
    loadTools()
    let live = true
    window.tearsheet.getInstallButton().then(
      (on) => live && setButtonOn(on === true),
      () => live && setButtonOn(false)
    )
    return () => {
      live = false
    }
  }, [loadCompanies, loadTools])

  // Ask the engine for the settings: setup until it is finished (Ruling 3), else home. Try
  // again asks again; an answer that comes after the window gave up waiting still opens the app.
  useEffect(() => {
    if (booted) return
    let live = true
    setBootError(null)
    setWaited(0)
    const slow = window.setTimeout(() => setWaited(STARTING_AFTER_MS), STARTING_AFTER_MS)
    const late = window.setTimeout(() => setWaited(GIVE_UP_AFTER_MS), GIVE_UP_AFTER_MS)
    window.tearsheet.getSettings().then(
      (r) => {
        if (!live) return
        if (!r.ok || !r.result) {
          setBootError(r.error?.message || 'Tearsheet’s engine didn’t answer.')
          return
        }
        setPrimaryTool(r.result.primary_tool)
        // A check under way (a window that reloaded mid-check) shows its real count.
        const running = r.result.safety_running
        setSafety((s) => safetyFromRunning(s, running))
        const first: Page = r.result.setup_done ? 'home' : 'setup'
        target.current = first
        setPage(first)
        setBootSettings(r.result)
        setBooted(true)
        if (first === 'home') gradeDue()
      },
      (error: unknown) => {
        if (live) setBootError(error instanceof Error ? error.message : 'Tearsheet’s engine didn’t answer.')
      }
    )
    return () => {
      live = false
      window.clearTimeout(slow)
      window.clearTimeout(late)
    }
  }, [booted, bootTry, gradeDue])

  // The globe leaves in the same frame the app, or the reason it can't start, comes in.
  const boot = bootView({ waitedMs: waited, answered: booted, error: bootError, fatal })
  const start: StartupState = booted ? 'open' : boot.kind === 'failed' ? 'failed' : 'waiting'
  useLayoutEffect(() => onStart(start), [onStart, start])

  // The AI tool reports are written with: the main one (primary_tool), else the first found.
  const tool = tools.find((t) => t.kind === (primaryTool ?? 'claude')) ?? tools.find((t) => t.available) ?? tools[0]
  const toolKind: ToolKind = tool?.kind ?? 'claude'

  // The engine's gate found the tool failing its safety check during a run: the red status line
  // and the home page's red box show at once, as for a check that failed here.
  const kindNow = useRef<ToolKind>('claude')
  kindNow.current = toolKind
  const lockdownFailed = useCallback((message: string) => {
    setSafety({ tool: kindNow.current, n: 0, total: SAFETY_CALLS, done: true, passed: false, stopped: false, reason: message, stopping: false, startedAt: null })
  }, [])

  // A safety check started (setup, Settings, the home page, or a first report on a brand-new
  // install); it counts from 0 until the engine's first note.
  const safetyBegan = useCallback((tool: ToolKind) => {
    setSafety((s) => (s && s.tool === tool && !s.done ? s : safetyStarted(tool)))
  }, [])
  // Starts the full check; gives what went wrong, or null once it has started (or already runs).
  const startSafetyCheck = useCallback(
    async (kind: ToolKind): Promise<string | null> => {
      const reply = await window.tearsheet.runSafetyCheck(kind).catch(() => null)
      if (reply?.ok || reply?.error?.code === 'SAFETY_CHECK_RUNNING') {
        safetyBegan(kind)
        return null
      }
      return reply?.error?.message || 'The safety check didn’t start.'
    },
    [safetyBegan]
  )
  // Stop the check, from the chip: the call in progress ends, then the check stops.
  const stopSafety = useCallback(async () => {
    const reply = await window.tearsheet.cancelSafetyCheck().catch(() => null)
    if (!reply?.ok) return notify('The safety check didn’t stop', reply?.error?.message || 'Tearsheet’s engine didn’t answer.', 'stop')
    if (reply.result?.stopping) setSafety((s) => (s && !s.done ? { ...s, stopping: true } : s))
  }, [notify])

  const report = useRun({
    page,
    target,
    go,
    notify,
    loadCompanies,
    loadTools,
    openReport: setOpenReport,
    onLockdownFailed: lockdownFailed,
    writer: toolKind,
    safety,
    lockdown: bootSettings?.lockdown ?? {},
    startSafetyCheck
  })
  const { run, onNote } = report
  // Ask's chats and the answer under way (pages/Ask.tsx), kept while other pages show.
  const ask = useAsk({ notify, ready: booted, onShow: page === 'ask' })
  const onAskNote = ask.onNote
  const reportPage = useReport({ reportId: openReport, onShow: page === 'report', wide, active: page === 'report' || coming?.page === 'report', notify, refresh: companies, analysts: bootSettings?.analyst_source })
  // The sidebar's row for the report on show, which may be one of the company's older reports.
  const shownCik = reportPage.report?.cik ?? reportPage.listed?.cik ?? null
  const openRow = companies.find((c) => c.report_id === reportPage.reportId) ?? (shownCik === null ? undefined : companies.find((c) => c.cik === shownCik))
  // Refresh on the report page: the company on show, with the date of its latest report.
  const shownTicker = reportPage.report?.ticker || reportPage.listed?.ticker || openRow?.ticker || null
  const shownDate = openRow?.created_at ?? reportPage.report?.created_at ?? reportPage.listed?.created_at ?? null
  const refreshShown: Refreshing | null = shownTicker && shownDate ? { ticker: shownTicker, created_at: shownDate } : null

  // The sidebar's own order (its sort, filters and search), for ⌘[ and ⌘].
  const shownOrder = useRef<CompanyRow[] | null>(null)
  // Deleting the report on show opens `afterDelete` (the company's next report, when it was
  // deleted from the toolbar's menu), or else the home page.
  const openNow = useRef(openReport)
  openNow.current = openReport
  const afterDelete = useRef<string | null>(null)
  const marks = useMarks({
    notify,
    loadCompanies,
    onGone: (ids) => {
      const next = afterDelete.current
      afterDelete.current = null
      if (target.current !== 'report' || !openNow.current || !ids.includes(openNow.current)) return
      if (next) setOpenReport(next)
      else go('home')
    }
  })
  const deleteShown = (reportId: string, ticker: string) => {
    afterDelete.current = reportPage.others[0]?.report_id ?? null
    marks.removeOne(reportId, ticker)
  }

  // The sidebar's watchlist count, once the engine is up, and again whenever the watchlist changes
  // (seeing a company's alerts there marks them seen).
  useEffect(() => {
    if (!booted) return
    let live = true
    window.tearsheet.watchCounts().then(
      (r) => live && r.ok && r.result && setWatchCount(r.result.needs_look),
      () => undefined
    )
    return () => {
      live = false
    }
  }, [booted, watchRefresh])
  // A watchlist alert's Mac notification was clicked (main/watchAlerts.ts).
  const goRef = useRef(go)
  goRef.current = go
  useEffect(
    () =>
      window.tearsheet.onOpenWatch(({ cik }) => {
        if (target.current === 'setup') return
        setWatchFocus((f) => ({ cik, n: (f?.n ?? 0) + 1 }))
        goRef.current('watch')
      }),
    []
  )

  // The one listener for the engine's notes. The run's notes go to useRun.
  useEffect(() => {
    return window.tearsheet.onNotification((note: EngineNotification) => {
      if (note.method === 'progress' || note.method === 'run_tally' || note.method === 'hello') onNote(note)
      else if (note.method === 'line_changed') {
        onNote(note)
        // The watchlist shows which companies are queued or being written.
        setWatchRefresh((n) => n + 1)
      } else if (note.method === 'watch_changed') {
        // An alert check found something (engine watchlist.py); Mac notifications are main's.
        const counts = note.params.counts as { needs_look?: unknown } | undefined
        if (typeof counts?.needs_look === 'number') setWatchCount(counts.needs_look)
        setWatchRefresh((n) => n + 1)
      } else if (note.method === 'report_ready' || note.method === 'run_failed') {
        onNote(note)
        setWatchRefresh((n) => n + 1)
        // A run may have found a key that stopped working, or one that works again.
        void window.tearsheet.getSettings().then((r) => r.ok && r.result && setBootSettings(r.result))
      } else if (note.method === 'safety_progress' || note.method === 'safety_done') {
        setSafety((s) => applySafetyNote(s, note.method, note.params))
        // A finished check may be stored now: the first report's rule reads the stored checks.
        if (note.method === 'safety_done') void window.tearsheet.getSettings().then((r) => r.ok && r.result && setBootSettings(r.result))
      } else if (note.method === 'tools_changed') {
        // The main process read the tools again and something changed (main/toolWatch.ts).
        if (Array.isArray(note.params.tools)) setTools(note.params.tools as ToolStatus[])
      } else if (note.method.startsWith('ask_')) {
        onAskNote(note)
      } else if (note.method === 'engine_restarted') {
        onNote(note)
        onAskNote(note)
        setSafety((s) => applySafetyNote(s, note.method, note.params))
        notify('The engine stopped and was restarted', 'Your saved reports are safe.', 'stop')
      } else if (note.method === 'engine_fatal') {
        setFatal(String(note.params.message))
        // The run, the answer and the safety check end with it (no engine_restarted comes).
        onNote(note)
        onAskNote(note)
        setSafety((s) => applySafetyNote(s, note.method, note.params))
      } else if (note.method === 'reread_done') {
        // A Re-read this filing link in the report (tearsheet://reread/…).
        notify(`Saved evidence for ${String(note.params.accession)} was cleared`, 'The next report re-reads the filing.')
      }
    })
  }, [notify, onNote, onAskNote])

  // Open Tearsheet, at the end of setup: the tool may be new, so look again, then grade and go
  // home with the sidebar.
  const openingTimer = useRef<number | undefined>(undefined)
  const setupFinished = useCallback(() => {
    loadTools(true)
    void window.tearsheet.getSettings().then((r) => {
      if (r.ok && r.result) setPrimaryTool(r.result.primary_tool)
    })
    gradeDue()
    setOpening(true)
    window.clearTimeout(openingTimer.current)
    openingTimer.current = window.setTimeout(() => setOpening(false), leaveMs() + 900)
    go('home')
  }, [go, gradeDue, loadTools])

  const openCompany = (row: CompanyRow) => {
    setOpenReport(row.report_id)
    setSideOver(false)
    go('report')
  }

  const newReport = () => {
    setSideOver(false)
    // On the home page, New report puts a stopped run away so a new one can start.
    if (target.current === 'home') report.putAway()
    go('home')
  }

  // Ask, from the sidebar or ⌘E: a new chat.
  const newChat = () => {
    setSideOver(false)
    ask.fresh()
    go('ask')
  }

  // ⌘K: on the home page, its own field takes the cursor; elsewhere (and on the run view, which
  // has no field) the look-up box opens.
  const openLookUp = () => {
    setSideOver(false)
    const field = homeField.current
    if (target.current === 'home' && !leaving && field) {
      field.focus()
      field.select()
    } else setLookUp(true)
  }

  // The look-up box (⌘K, and the sidebar's Type a ticker) opens a company's report, or writes one
  // for a company that has none yet.
  const pick = async (hit: SearchHit) => {
    if (hit.report_id && !lookUpAdds.current) {
      setOpenReport(hit.report_id)
      go('report')
      return
    }
    const problem = await report.start(hit.ticker)
    if (problem) notify('The report didn’t start', problem, 'stop')
  }

  // "Run the check again", from the home page's red box, the run view and the paused line.
  const recheck = (): Promise<string | null> => startSafetyCheck(tool?.kind ?? 'claude')
  const recheckOrSay = () => void recheck().then((problem) => problem && notify('The safety check didn’t start', problem, 'stop'))

  const currentTicker = () => (target.current === 'report' ? openRow?.ticker ?? null : null)
  const step = (dir: 1 | -1) => {
    const list = shownOrder.current ?? companies
    const ticker = nextCompany(list, currentTicker(), dir)
    const row = list.find((c) => c.ticker === ticker)
    if (row) openCompany(row)
  }

  // Wide windows hide and show the sidebar in place; narrow ones open it over the page.
  const toggleSidebar = () => (wide ? setSideHidden((h) => !h) : setSideOver((o) => !o))
  // A drag on its edge let go well past the narrowest closes it, as its button does.
  const closeSidebar = () => {
    setSideClosing(false)
    if (wide) setSideHidden(true)
    else setSideOver(false)
  }
  useEffect(() => {
    if (wide) setSideOver(false)
  }, [wide])
  useEffect(() => setSidebarHidden(sideHidden), [sideHidden])
  // A sidebar opened over the page closes once the page changes.
  useEffect(() => setSideOver(false), [page])
  useEffect(() => {
    if (!sideOver) return
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && setSideOver(false)
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [sideOver])

  const openFind = () => {
    setFinding(true)
    setFindFocus((n) => n + 1)
  }
  // Finding belongs to the page it started on.
  const findingNow = useRef(finding)
  findingNow.current = finding
  useEffect(() => {
    if (!findingNow.current) return
    void window.tearsheet.stopFind()
    setFinding(false)
  }, [page])

  // Leaving Settings (⌘, again, or Esc): back to the page it was opened from, or the home page
  // when that page has nothing left to show.
  const leaveSettings = () => {
    const back = beforeSettings.current
    go((back === 'report' && !openReport) || (back === 'dig' && !digOf) ? 'home' : back)
  }

  const onMenu = (command: MenuCommand) => {
    // Send Feedback opens the person's own Mail at any time, even during setup.
    if (command === 'feedback') {
      void window.tearsheet.sendFeedback()
      return
    }
    // Setup comes first: the menus' pages open once it is finished.
    if (target.current === 'setup') return
    if (command === 'new') newReport()
    else if (command === 'lookup') openLookUp()
    else if (command === 'ask') newChat()
    else if (command === 'prev') step(-1)
    else if (command === 'next') step(1)
    else if (command === 'sidebar') toggleSidebar()
    else if (command === 'find') openFind()
    else if (command === 'settings') {
      if (target.current === 'settings') leaveSettings()
      else go('settings')
    }
    else if (command === 'log') go('log')
    else if (command === 'watch') go('watch')
    else if (command === 'exportAll') void window.tearsheet.exportAll()
    else if (command === 'help') {
      setSettingsTopic('about')
      go('settings')
    }
    else if (target.current === 'report') {
      // ⌘1 and ⌘2 go to the report's Summary or Full report; ⌘3 opens or closes the chart.
      const view = nextView(command)
      if (view) reportPage.show(view)
      else if (command === 'chart') reportPage.toggleChart()
    }
  }
  const menu = useRef(onMenu)
  menu.current = onMenu
  useEffect(() => window.tearsheet.onMenu((c) => menu.current(c)), [])

  // Esc on Settings goes back too, unless something else on screen takes it: a field, a menu,
  // a sheet, or a pop-up that closes on Esc (the sidebar over the page, the safety chip's
  // popover, Look up, find).
  const leave = useRef(leaveSettings)
  leave.current = leaveSettings
  const popUpOpen = useRef(false)
  popUpOpen.current = sideOver || chipOpen || lookUp || finding || picking
  useEffect(() => {
    if (page !== 'settings') return
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== 'Escape' || e.defaultPrevented || e.metaKey || e.ctrlKey || e.altKey || e.shiftKey) return
      if (popUpOpen.current) return
      const at = e.target
      if (at instanceof Element && at.closest('input, textarea, [contenteditable="true"], [role="dialog"], [role="menu"], [role="listbox"]')) return
      leave.current()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [page])
  // A download from the end of the report (main/downloads.ts): its progress as a toast.
  useEffect(
    () =>
      window.tearsheet.onDownload((note) => {
        const { title, text, tone, action, ms } = downloadToast(note, (path) => void window.tearsheet.showDownload(path))
        notify(title, text, tone, { action, ms })
      }),
    [notify]
  )

  const toolName = tool?.name ?? 'Claude Code'
  const signedOut = tool?.state === 'signed_out'
  const checkFailed = safetyFailed(safety, toolKind, bootSettings?.lockdown?.[toolKind])
  const checkUnfinished = safetyUnfinished(safety, toolKind)
  // A check under way, whichever tool it is for: its chip shows in the toolbar after setup.
  const checking = safety !== null && !safety.done
  useEffect(() => {
    if (!checking) setChipOpen(false)
  }, [checking])
  const chipView = safety && checking ? safetyView(safety, safety.tool, false, null) : null
  // This session's check of the writing tool, for the paused line.
  const writerCheck = safety && safety.tool === toolKind && safety.done ? safety : null
  const runLabel = run ? (run.ticker ?? run.name ?? 'New report') : ''
  // How far the run has got, paced by time (shared/pace.ts), for the sidebar and the toolbar.
  const paced = run ? pace(run.steps, run.times, run.tally, Date.now(), run.seen) : null
  const status = statusLine({
    run: report.running && run && paced ? { ticker: runLabel, progress: paced.progress, left: leftText(paced.left) } : null,
    safety: safety && !safety.done ? { n: safety.n, total: safety.total } : null,
    tools: toolName,
    signedOut,
    safetyFailed: checkFailed,
    grading,
    keyRefused: bootSettings?.keys.massive === 'set' && Boolean(bootSettings.rejected_keys?.includes('massive')),
    paused: !report.running && report.line?.paused && report.line.waiting.length > 0 ? pausedText(report.line.paused) : null
  })

  // The run view, on the home page while a report is written (or waits for Resume).
  const runView = page === 'home' ? report.view : null
  // While a report loads, the toolbar names it from the lists.
  const shown = reportPage.report
  const entry = reportPage.listed
  // The report page's top bar: the report's own numbers once it has loaded. Until then, or for a
  // report whose numbers can't be read, the sidebar's last close and the list's rating.
  const barTicker = shown?.ticker || entry?.ticker || openRow?.ticker || null
  const barDate = shown?.created_at ?? entry?.created_at ?? (openRow?.report_id === reportPage.reportId ? openRow.report_date : null)
  // Dig deeper's way back: the report it was dug from, or until that is known the company's newest.
  const digRow = digOf ? companies.find((c) => c.cik === digOf.cik) : undefined
  const digTop = digOf ? (digTops[digOf.cik] ?? null) : null
  const digTake = digOf ? (digTakes[digOf.cik] ?? null) : null
  const digReport = digTop?.reportId ?? digRow?.report_id ?? null
  const digTopOf = useKeyed(setDigTops)
  const digTakeOf = useKeyed(setDigTakes)
  const openReportPage = (reportId: string) => {
    setOpenReport(reportId)
    setSideOver(false)
    go('report')
  }
  const lead =
    page === 'report' && barTicker ? (
      <ReportBar ticker={barTicker} name={shown?.name ?? entry?.name ?? openRow?.name ?? null} bar={shown?.bar ?? listBar(openRow, entry?.rating)} />
    ) : page === 'dig' && digOf ? (
      <DigLead ticker={digTop?.ticker ?? digOf.ticker} name={digTop?.name ?? digRow?.name ?? null} onReport={digReport ? () => openReportPage(digReport) : undefined} />
    ) : undefined
  const reportDate =
    page === 'report' && barTicker && barDate ? (
      <ReportSubtitle
        text={reportSubtitle(barDate, shown?.kept ?? null)}
        label={reportDateLabel(barDate)}
        className="rdate"
        others={shown ? reportPage.others : []}
        onOpen={openReportPage}
        onDelete={shown ? () => deleteShown(shown.report_id, shown.ticker) : undefined}
      />
    ) : undefined
  const bar =
    page === 'report'
      ? {
          title: shown?.name ?? shown?.ticker ?? entry?.name ?? openRow?.name ?? 'Reports',
          subtitle: shown ? (
            <ReportSubtitle text={reportSubtitle(shown.created_at, shown.kept)} others={reportPage.others} onOpen={openReportPage} onDelete={() => deleteShown(shown.report_id, shown.ticker)} />
          ) : entry ? (
            reportSubtitle(entry.created_at, null)
          ) : openRow && openRow.report_id === reportPage.reportId ? (
            `Report of ${shortDate(openRow.report_date)}`
          ) : undefined
        }
      : page === 'log'
        ? { title: 'Prediction log', subtitle: logLine }
        : page === 'watch'
          ? { title: 'Watchlist', subtitle: watchLine }
        : page === 'ask'
          ? { title: ask.title ?? 'Ask' }
        : page === 'settings'
          ? { title: 'Settings', subtitle: topicName(settingsTopic) }
          : runView
            ? runTitle(runView, report.readyHold)
            : { title: 'New report' }

  // Start again, for a run that failed and can't resume: the company written again after the
  // Refresh confirm, which offers an updated version of its last finished report first, or a full
  // report. When the line is paused on it, Carry on writes it again first, then the rest.
  const startAgain = (runId: string, ticker: string) => {
    if (writesAgain(report.line, runId)) return void report.carryOn()
    setRefreshing([{ ticker, created_at: companies.find((c) => c.ticker === ticker)?.created_at ?? null }])
  }

  // For the run view: its place in the line, one report's usual time, and when a line paused on
  // this run by the plan's usage limit resumes it by itself.
  const place = report.line ? linePlace(report.line, runView?.runId) : null
  const writing = writingNow(report.line).find((item) => item.run_id === runView?.runId)
  const perReport = perReportOf(report.line, usualReport(usualTimes(runView?.tally ?? null)))
  const resumesAt = runView && report.line?.paused?.run_id === runView.runId ? report.line.paused.wait_until : null

  // What a page holds, for the one on show and the one on its way in.
  const contentOf = (page: Page, digOf: DigStock | null) => {
    const runView = page === 'home' ? report.view : null
    let content = null
    if (page === 'home')
      content = runView ? (
        <RunView
          run={runView}
          reports={companies}
          ready={report.readyHold}
          resuming={report.resuming}
          safety={checkFailed ? 'failed' : safety && !safety.done ? 'running' : 'ok'}
          tool={toolKind}
          buttonOn={buttonOn === true}
          onResume={() => void report.resume()}
          onStartAgain={runView.ticker ? () => startAgain(runView.runId, runView.ticker as string) : undefined}
          onRecheck={recheckOrSay}
          onOpen={report.openReady}
          more={report.line?.waiting.length ?? 0}
          beside={report.beside.length}
          place={writing && place && place.total > 1 ? `${place.at.toLocaleString('en-US')} of ${place.total.toLocaleString('en-US')}` : undefined}
          typicalCalls={writing && isUpdate(writing) ? (writing.calls ?? 0) : callsPerReportOf(report.line)}
          official={companies.find((c) => c.report_id === runView.reportId)?.official ?? null}
          waiting={resumesAt ? waitText(report.line!.paused!) : undefined}
          until={resumesAt ? clockTime(resumesAt) : null}
          adder={
            report.readyHold ? (
              <button className="moreline mv" onClick={report.putAway}>
                {HOME_ICONS.plus}
                Write more reports
              </button>
            ) : runView.failure && !report.line?.paused ? undefined : (
              <AddMore line={report.line} busy={report.busy} perReport={perReport} onStartLine={report.startLine} />
            )
          }
          strip={
            report.line && (
              <>
                <LineBeside runs={report.beside} onShow={report.show} />
                <LineStrip
                  line={report.line}
                  runId={runView.runId}
                  perReport={perReport}
                  onRemove={(ticker) => void report.removeFromLine(ticker)}
                  onAdd={() => {
                    lookUpAdds.current = true
                    setLookUp(true)
                  }}
                  onCancelAll={() => void report.cancelAll()}
                  onCarryOn={() => void report.carryOn()}
                  onOpen={(reportId) => {
                    setOpenReport(reportId)
                    go('report')
                  }}
                  onRecheck={checking ? undefined : recheckOrSay}
                />
              </>
            )
          }
        />
      ) : (
        <Home
          companies={listed ? companies : null}
          tool={{ kind: toolKind, name: toolName, signedOut, safetyFailed: checkFailed, safetyUnfinished: checkUnfinished }}
          fieldRef={homeField}
          buttonOn={buttonOn === true}
          refresh={graded}
          line={report.line}
          busy={report.busy}
          onStart={report.start}
          onStartLine={report.startLine}
          notice={
            report.line && safety && waitsForCheck(report.line, checking) ? (
              <LineWaiting line={report.line} n={safety.n} total={safety.total} onRemove={(ticker) => void report.removeFromLine(ticker)} />
            ) : report.line?.paused && report.line.waiting.length > 0 ? (
              <LinePaused
                line={report.line}
                onCarryOn={() => void report.carryOn()}
                onClear={() => void report.clearLine()}
                onRemove={(ticker) => void report.removeFromLine(ticker)}
                onRecheck={recheckOrSay}
                onCancelAll={() => void report.cancelAll()}
                checking={checking}
                checkReason={writerCheck && !writerCheck.passed && !writerCheck.stopped ? writerCheck.reason : null}
                checkPassed={Boolean(writerCheck?.passed)}
              />
            ) : undefined
          }
          onOpen={openCompany}
          onKeys={() => {
            setSettingsTopic('keys')
            go('settings')
          }}
          onRecheck={recheck}
        />
      )
    else if (page === 'report') content = <Report page={reportPage} wide={wide} />
    else if (page === 'log') content = (
        <Log
          grading={grading}
          refresh={graded}
          onGrade={gradeDue}
          onSubtitle={setLogLine}
          onOpenReport={(reportId) => {
            setOpenReport(reportId)
            go('report')
          }}
        />
      )
    else if (page === 'watch')
      content = (
        <Watch
          refresh={watchRefresh}
          focus={watchFocus}
          onNotify={notify}
          onSubtitle={setWatchLine}
          onOpenReport={(reportId) => {
            setOpenReport(reportId)
            go('report')
          }}
          onDig={openDig}
        />
      )
    else if (page === 'dig' && digOf)
      content = (
        <Dig
          key={digOf.cik}
          cik={digOf.cik}
          ticker={digOf.ticker}
          onTop={digTopOf(digOf.cik)}
          onTake={digTakeOf(digOf.cik)}
        />
      )
    else if (page === 'ask') content = <Ask ask={ask} onOpenReport={openReportPage} />
    else if (page === 'settings')
      content = (
        <Settings
          tools={tools}
          onTools={setTools}
          buttonOn={buttonOn === true}
          safety={safety}
          onSafetyStarted={safetyBegan}
          onSettings={(s) => {
            setPrimaryTool(s.primary_tool)
            setBootSettings(s)
          }}
          topic={settingsTopic}
          onTopic={setSettingsTopic}
          spot={settingsSpot}
          onSpotShown={() => setSettingsSpot(null)}
          onNotify={notify}
        />
      )
    return content
  }

  const sideShown = page !== 'setup' && (wide ? !sideHidden : sideOver)
  // A drag cut short while it would close the sidebar (⌃⌘S hid it meanwhile) leaves nothing behind.
  useEffect(() => {
    if (!sideShown) setSideClosing(false)
  }, [sideShown])
  // While a drag on the edge would close it, the sidebar already looks closed.
  const sideOpen = sideShown && !sideClosing
  const cls = ['win', `on-${page}`, wide ? '' : 'narrow', sideOpen ? '' : 'sbhidden', !wide && sideOver && !sideClosing ? 'sbover' : '', opening ? 'opening' : '']
    .filter(Boolean)
    .join(' ')

  // Until the settings answer: the globe (or empty glass), then "Starting Tearsheet…", then why
  // the engine can't start and what to do. The window is never left blank.
  if (!booted) {
    return (
      <div className="win on-setup sbhidden">
        <Lights />
        <div className="mainarea">
          <header className="top bare" />
          {boot.kind === 'starting' && (
            <div className={globe ? 'boot low' : 'boot'} role="status">
              {!globe && <Mark size={64} />}
              <p>Starting Tearsheet…</p>
            </div>
          )}
          {boot.kind === 'failed' && (
            <div className="boot" role="alert">
              <Mark size={64} />
              <h1>Tearsheet couldn’t start</h1>
              <p className="why">{boot.message}</p>
              <p>Quit Tearsheet and open it again. If it still doesn’t start, the details are in the engine’s log: logs/engine.log in Tearsheet’s folder in Application Support.</p>
              <button className="primary" onClick={() => setBootTry((n) => n + 1)}>
                Try again
              </button>
            </div>
          )}
        </div>
      </div>
    )
  }

  const keyOf = (p: Page, dig: DigStock | null) => (p === 'home' && report.view ? 'home-run' : p === 'dig' && dig ? `dig-${dig.cik}` : p)
  const shownKey = keyOf(page, digOf)
  if (page !== 'setup' && frameKey.current !== shownKey) {
    frameKey.current = shownKey
    builds.current = pageEntrance(shownKey)
  }
  const frameClass = leaving || report.swapping ? 'pagebody leave' : builds.current ? 'pagebody enter' : 'pagebody quiet'

  // The sidebar says at once what was picked, while its page is still on its way in. Dig deeper
  // lights its company's report.
  const sidePage = coming?.page ?? page
  const sideDig = coming ? coming.dig : digOf
  const sideRow = companies.find((c) => c.report_id === openReport) ?? (reportPage.reportId === openReport ? openRow : undefined)
  const sideReport = sidePage === 'dig' && sideDig ? (companies.find((c) => c.cik === sideDig.cik)?.report_id ?? null) : (sideRow?.report_id ?? openReport)

  const fatalNotice = fatal && (
    <p className="notice error fatal" role="alert">
      {fatal}
    </p>
  )

  // Any company's right-click menu (stock/StockMenu.tsx), on every page.
  return (
    <StockMenuProvider
      companies={companies}
      line={report.line}
      onOpen={openReportPage}
      onDig={openDig}
      onWrite={(asked) => {
        setSideOver(false)
        setRefreshing([asked])
      }}
      onLog={() => go('log')}
      onShowWatch={() => go('watch')}
      onWatchChanged={() => setWatchRefresh((n) => n + 1)}
      notify={notify}
    >
      <div className={cls}>
        <Lights />
        <Sidebar
          page={sidePage}
          companies={companies}
          openReport={sideReport}
          writing={report.running ? { ticker: runLabel, on: runView !== null, waiting: report.line?.waiting.length ?? 0 } : null}
          status={status}
          profile={{
            onPicture: () => setPicking(true),
            onSettings: () => {
              setSideOver(false)
              go('settings')
            },
            onShortcuts: () => {
              setSideOver(false)
              setSettingsTopic('about')
              setSettingsSpot('shortcuts')
              go('settings')
            },
            onHelp: () => {
              setSideOver(false)
              setSettingsTopic('about')
              go('settings')
            }
          }}
          onNew={newReport}
          onWriting={() => {
            setSideOver(false)
            go('home')
          }}
          onLookUp={() => {
            setSideOver(false)
            setLookUp(true)
          }}
          onCompany={openCompany}
          onPage={(p) => {
            setSideOver(false)
            go(p)
          }}
          list={sideList}
          onList={setSideList}
          chats={{
            chats: ask.chats,
            openId: ask.opening ?? ask.openId,
            answering: ask.live ? (ask.live.chatId ?? 'new') : null,
            onOpen: (id) => {
              setSideOver(false)
              ask.open(id)
              go('ask')
            },
            onRename: ask.rename,
            onPin: ask.pin,
            onDelete: ask.remove
          }}
          onAsk={newChat}
          hidden={marks.hidden}
          onDelete={marks.remove}
          onRefresh={(rows) => {
            setSideOver(false)
            setRefreshing(rows.map((r) => ({ ticker: r.ticker, created_at: r.created_at })))
          }}
          onPin={(row, pinned) => void marks.pin(row, pinned)}
          watchCount={watchCount}
          onShowHidden={marks.setWantHidden}
          onOpenHidden={(r) => {
            setOpenReport(r.report_id)
            setSideOver(false)
            go('report')
          }}
          onBringBack={(r) => void marks.bringBack(r)}
          onDeleteHidden={marks.removeHidden}
          onOrder={(rows) => {
            shownOrder.current = rows
          }}
        />
        {/* The sidebar's right edge, which sets its width, while the sidebar shows. */}
        {sideShown && <SidebarSizer onClosing={setSideClosing} onClose={closeSidebar} />}
        {!wide && sideOver && !sideClosing && <div className="sidescrim" onMouseDown={() => setSideOver(false)} />}
        {/* Fills the gaps behind the sheet's rounded corners with the sidebar's colour (styles.css, .notch). */}
        <i className="notch" aria-hidden="true" />
        <div className="mainarea">
          {page === 'setup' ? (
            buttonOn !== null && (
              <Setup settings={bootSettings} leaving={leaving} safety={safety} onSafetyStarted={safetyBegan} onStopSafety={() => void stopSafety()} buttonOn={buttonOn} onFinish={setupFinished}>
                {fatalNotice}
              </Setup>
            )
          ) : (
            <>
              <Toolbar
                title={bar.title}
                subtitle={bar.subtitle}
                lead={lead}
                finding={finding}
                findFocus={findFocus}
                onFindClose={() => setFinding(false)}
              >
                {chipView && (
                  <div className="tsafe">
                    <SafetyChip view={chipView} open={chipOpen} onToggle={() => setChipOpen((o) => !o)} />
                  </div>
                )}
                {runView && report.running && (
                  <ConfirmButton quiet label="Cancel run" question="Stop this report?" yes="Cancel run" no="Keep going" onConfirm={() => void report.cancel()} />
                )}
                {page === 'dig' && digTake && <TakeButton take={digTake} />}
                {page === 'report' && (
                  <ReportTools
                    page={reportPage}
                    wide={wide}
                    date={reportDate}
                    onRefresh={refreshShown ? () => setRefreshing([refreshShown]) : undefined}
                    onDig={shownCik !== null && shownTicker ? () => openDig({ cik: shownCik, ticker: shownTicker }) : undefined}
                  />
                )}
              </Toolbar>
              {chipView && safety && chipOpen && (
                <div className="tsafe">
                  <SafetyPopover view={chipView} tool={TOOL_TEXT[safety.tool]} onRetry={recheckOrSay} onStop={() => void stopSafety()} onClose={() => setChipOpen(false)} />
                </div>
              )}
              {fatalNotice}
              <UpdateBanner />
              <div className="pages">
                <main key={shownKey} className={frameClass} data-page={page}>
                  {contentOf(page, digOf)}
                </main>
                {coming && (
                  <main key={keyOf(coming.page, coming.dig)} ref={comingBox} className="pagebody coming" data-page={coming.page} aria-hidden="true">
                    {contentOf(coming.page, coming.dig)}
                  </main>
                )}
              </div>
            </>
          )}
        </div>
        {/* After the sidebar and the toolbar, whose top strips drag the window under it: where drag
            areas overlap, the later one in the page wins (shell/sidebar.test.ts). */}
        {page !== 'setup' && <SidebarButton shown={sideOpen} onClick={toggleSidebar} />}
        {/* These cover the whole window, the sidebar too, so they sit after everything they cover.
            The Refresh sheet is keyed by the companies, so a second Refresh while it is open asks about the new ones. */}
        {refreshing && <RefreshSheet key={refreshing.map((r) => r.ticker).join(' ')} asked={refreshing} busy={report.busy} onStart={(ask) => report.refresh(ask, refreshing.every((r) => !r.created_at))} onClose={() => setRefreshing(null)} />}
        {page === 'report' && reportPage.flag && (
          <FlagSheet key={`${reportPage.flag.reportId}:${reportPage.flag.claimId}`} claim={reportPage.flag.text} source={reportPage.flag.source} onSave={reportPage.saveFlag} onClose={reportPage.closeFlag} />
        )}
        {lookUp && (
          <LookUp
            recent={lookUpAdds.current ? [] : companies}
            rated={companies}
            onPick={(hit) => void pick(hit)}
            onClose={() => {
              lookUpAdds.current = false
              setLookUp(false)
            }}
          />
        )}
        {picking && <ProfileSheet onClose={() => setPicking(false)} />}
        <div className="toasts" aria-live="polite">
          {notice && <Toast key={notice.id} notice={notice} onDone={() => setNotice((n) => (n && n.id === notice.id ? null : n))} />}
        </div>
      </div>
    </StockMenuProvider>
  )
}
