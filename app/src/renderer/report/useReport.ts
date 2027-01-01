// The report page's state, kept in the shell so the toolbar, the menus and the flag sheet can
// share it (pages/Report.tsx draws it). It asks the engine for the report in the view and column
// the window needs (view.ts), keeps the company's other reports for the subtitle's menu, holds
// the flag sheet that a Flag link in the frame opens (tearsheet://flag/…, main/navigation.ts),
// and holds the chart split: whether it is open, and where its divider sits (chart/split.ts). The
// split's panel shows one view at a time (panel/state.ts): the price chart, or a chart or table
// that a link in the frame opened bigger (tearsheet://open/…).

import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'

import type { ViewId } from '../../main/navigation'
import type { AnalystSource, ReportResult, ReportSummary } from '../../shared/protocol'
import type { Split } from '../chart/split'
import { markReportSeen, reportEntrance, splitOutMs } from '../motion'
import type { Notice } from '../overlays/Toast'
import { ViewMemory } from '../panel/memory'
import { asked as askedView, FIRST, opened, switched, type Panel } from '../panel/state'
import { draws } from '../shell/hold'
import { flagClaimId, otherReports, renderOptions, type Side, type View } from './view'

// Enough to hold every report of one company; list_reports is newest first.
const LIST_LIMIT = 500

export interface FlagRequest {
  reportId: string
  claimId: string
  // The claim's sentence, as plain text, when it can be found in the report.
  text: string | null
  // Where it comes from and where it stands: "10-K, Item 1 · section 4, The business".
  source: string | null
}

export interface ReportPage {
  // The report the page is about: the one asked for, or, until that one can be seen, the one still
  // on show.
  reportId: string | null
  // The report the frame shows, once it has loaded; null while another one loads. It is laid
  // out by the frame's own width (view.ts), so the chart opening, closing or resizing never
  // loads it again, and the reader keeps their place.
  report: ReportResult | null
  // Names the text frame's load: a new one (another report, another source of analyst ratings, or
  // Try again) replaces the frame.
  // Another view doesn't (frameView.ts), nor the window crossing 1,100 px: the report lays itself
  // out by its own width.
  textKey: string
  // Another report's text, loaded out of sight while the one on show stays; `drawn` puts it, its
  // name and its toolbar on show together, once its page can be seen.
  next: { key: string; html: string; view: View } | null
  drawn: (key: string) => void
  // The page is on screen, rather than being put together out of sight (shell/hold.ts).
  onShow: boolean
  // The same report with Numbers as its one column, loaded the first time the switch picks it
  // (without the entrance motion), so switching never reloads either frame and each keeps its
  // own place. Null until then, and again once the text frame's load changes.
  numbers: ReportResult | null
  // The numbers frame has drawn, so it can be shown without a blank moment.
  numbersReady: boolean
  setNumbersReady: (ready: boolean) => void
  // The report is down to one column beside the chart (view.ts oneColumn); the page measures it.
  oneColumn: boolean
  setOneColumn: (one: boolean) => void
  error: string | null
  // The open report's row in list_reports, for the toolbar while the report itself loads.
  listed: ReportSummary | null
  // The view on show, and a count of the times one was asked for (the toolbar's switch, ⌘1 and
  // ⌘2), which the page passes on to the frame.
  view: View
  viewAsks: number
  side: Side
  // The chart is open beside the report, or on its way out (`chartClosing`).
  chartOpen: boolean
  chartClosing: boolean
  // Where the chart sits while it is open; null until the report page places it at Half as it
  // opens. Nothing is kept once it closes.
  split: Split | null
  // What the panel shows, and what each of its views remembers; both start afresh for each report.
  panel: Panel
  memory: ViewMemory
  // Changes when the company's full price history has downloaded, so the views' numbers load
  // again with the longer spans.
  numbersVersion: number
  others: ReportSummary[]
  flag: FlagRequest | null
  // The toolbar's switch, ⌘1 and ⌘2: goes to that view, in the frame already there.
  show: (view: View) => void
  // The frame's page says it is on that view (a link in it moved there).
  viewShown: (view: View) => void
  // Loads the report again, after it didn't open.
  retry: () => void
  setSide: (side: Side) => void
  toggleChart: () => void
  // A link in the frame: opens the panel on that view, or switches it there, without touching the
  // report frames.
  openView: (view: ViewId, item: string | null) => void
  // The panel's own switch, between the price chart and the last view.
  showView: (view: ViewId) => void
  historyDownloaded: () => void
  // Moves the divider, or picks one of the chart's width buttons.
  setSplit: (split: Split) => void
  closeFlag: () => void
  // Saves the flag; answers with what went wrong, or null once it is saved.
  saveFlag: (note: string) => Promise<string | null>
}

interface Options {
  reportId: string | null
  // The report page is the one on screen, rather than being put together out of sight.
  onShow?: boolean
  wide: boolean
  // The report page is showing (or on its way in); nothing loads while it isn't.
  active: boolean
  notify: (title: string, text?: string, tone?: Notice['tone']) => void
  // Changes when the sidebar's list does, so a newly written report joins the menu.
  refresh?: unknown
  // The chosen source of analyst ratings. The report's page holds that source's panel, so a
  // report opened before the choice changed loads again.
  analysts?: AnalystSource
}

// A claim's sentence, its sources and its section, found by its Flag link. The report's HTML is
// parsed into an inert document (no scripts run, nothing loads), and only its text is taken.
export function claimOf(html: string | undefined, claimId: string): Pick<FlagRequest, 'text' | 'source'> {
  const none = { text: null, source: null }
  if (!html) return none
  try {
    const doc = new DOMParser().parseFromString(html, 'text/html')
    const href = `tearsheet://flag/${claimId}`
    const link = Array.from(doc.querySelectorAll('a.flag')).find((a) => a.getAttribute('href') === href)
    const claim = link?.closest('.cl')
    if (!claim) return none
    // Each source's name, without the number before it; a paragraph quoted twice is named once.
    const names = Array.from(claim.querySelectorAll('summary.chip'), (chip) => Array.from(chip.childNodes, (n) => (n.nodeName === 'SUP' ? '' : n.textContent ?? '')).join('').trim())
    const sources = [...new Set(names.filter(Boolean))].join('; ')
    // "4. The business", from the Summary's point or the full report's heading, without the day
    // it was written.
    const title = claim.closest('li')?.querySelector('.sec') ?? claim.closest('section')?.querySelector('h3, h2')
    const words = title ? Array.from(title.childNodes, (n) => (n.nodeName === 'SMALL' ? '' : n.textContent ?? '')).join('').trim() : ''
    const at = /^(\d+)\.\s*(.+)$/.exec(words)
    const section = at ? `section ${at[1]}, ${at[2]}` : words
    return { text: claim.querySelector('p')?.textContent?.trim() || null, source: [sources, section].filter(Boolean).join(' · ') || null }
  } catch {
    return none
  }
}

export function useReport({ reportId: asked, onShow = true, wide, active, notify, refresh, analysts = 'off' }: Options): ReportPage {
  const [loaded, setLoaded] = useState<ReportResult | null>(null)
  const [textKey, setTextKey] = useState('')
  const [numbersDoc, setNumbersDoc] = useState<{ key: string; doc: ReportResult } | null>(null)
  const [numbersReady, setNumbersReady] = useState(false)
  const [oneColumn, setOneColumn] = useState(false)
  const [error, setError] = useState<string | null>(null)
  // Each report opens on its Summary; the view chosen applies to that report only.
  const [chosen, setChosen] = useState<{ reportId: string | null; view: View }>({ reportId: null, view: 'summary' })
  const [viewAsks, setViewAsks] = useState(0)
  // Counts Try again presses, so pressing it always loads the report again.
  const [tries, setTries] = useState(0)
  const [side, setSide] = useState<Side>('text')
  const [chart, setChart] = useState<'closed' | 'open' | 'closing'>('closed')
  const [split, setSplitState] = useState<Split | null>(null)
  const [list, setList] = useState<ReportSummary[]>([])
  // The shown company's own reports, all of them: the sidebar's list is capped, so a company's
  // oldest versions would fall out of the date menu.
  // One company's at a time, and the one before it until the report on show changes.
  const [company, setCompany] = useState<Record<number, ReportSummary[]>>({})
  const [flag, setFlag] = useState<FlagRequest | null>(null)
  const [numbersVersion, setNumbersVersion] = useState(0)
  // The report on show, kept while another loads: its name, its numbers in the toolbar, its line of
  // news and its page stay together until the new one's page can be seen, then all change at once
  // (`drawn`). Everything below goes by this report; only the loading goes by the one asked for.
  const [kept, setKept] = useState<{ key: string; doc: ReportResult } | null>(null)
  const loadedNow = loaded && loaded.report_id === asked ? loaded : null
  // Nobody sees the page: there is nothing to keep on it.
  if (!onShow && kept && kept.doc.report_id !== asked) setKept(null)
  const holding = draws() && onShow && asked !== null && error === null && kept !== null && kept.doc.report_id !== asked
  const reportId = holding ? kept.doc.report_id : asked
  const report = holding ? kept.doc : loadedNow
  const shownText = holding ? kept.key : textKey
  useLayoutEffect(() => {
    if (!holding && loadedNow && kept?.doc !== loadedNow) setKept({ key: textKey, doc: loadedNow })
  })
  useEffect(() => {
    if (error !== null) setKept(null)
  }, [error])
  // The panel and its views' memory belong to one report. Another report starts on the price
  // chart with nothing remembered, reset here as it renders, so a view never draws for it with
  // the last report's view or state.
  const [held, setHeld] = useState(() => ({ reportId, panel: FIRST, memory: new ViewMemory() }))
  let mine = held
  if (held.reportId !== reportId) {
    mine = { reportId, panel: FIRST, memory: new ViewMemory() }
    setHeld(mine)
  }
  const panelNow = useRef(mine.panel)
  panelNow.current = mine.panel

  const chartOpen = chart !== 'closed'
  const view: View = chosen.reportId === reportId ? chosen.view : 'summary'
  const viewNow = useRef(view)
  viewNow.current = view
  // The view the report asked for opens on.
  const viewAsked: View = chosen.reportId === asked ? chosen.view : 'summary'
  const viewAskedNow = useRef(viewAsked)
  viewAskedNow.current = viewAsked

  // The last load asked for, and the last one shown: only the newest answer counts, and coming
  // back to the page doesn't reload a report already showing as asked.
  const latest = useRef(0)
  const shownKey = useRef('')
  const key = JSON.stringify([asked, tries, analysts])

  useEffect(() => {
    if (!active || !asked) return
    // Back to the report already on show: an older ask still on its way no longer counts.
    if (key === shownKey.current) {
      latest.current++
      return
    }
    const ask = ++latest.current
    setError(null)
    const done = (result: ReportResult | null, problem: string | null) => {
      if (ask !== latest.current) return
      if (result) {
        shownKey.current = key
        setLoaded(result)
        setTextKey(key)
        markReportSeen(result.report_id)
      }
      setError(problem)
    }
    // The report's own entrance plays the first time it is ever opened (motion.ts), not each time
    // it loads again.
    window.tearsheet.getReport(asked, renderOptions({ view: viewAskedNow.current, side: 'text', motion: reportEntrance(asked) })).then(
      (r) => (r.ok && r.result ? done(r.result, null) : done(null, r.error?.message || 'Tearsheet’s engine didn’t answer.')),
      (e: unknown) => done(null, e instanceof Error ? e.message : 'Tearsheet’s engine didn’t answer.')
    )
  }, [active, asked, key])

  // The numbers frame, the first time the switch picks Numbers for the text frame on show. A
  // failed load leaves the text on show; picking Numbers again tries again.
  const numbers = numbersDoc && numbersDoc.key === shownText && report ? numbersDoc.doc : null
  const numbersAsk = useRef('')
  useEffect(() => {
    // Only while the switch can show it: the chart open beside the report, in a wide window.
    if (!active || !reportId || holding || side !== 'numbers' || !chartOpen || !wide || !report || textKey !== key) return
    if (numbersDoc?.key === key || numbersAsk.current === key) return
    numbersAsk.current = key
    const ask = key
    window.tearsheet.getReport(reportId, renderOptions({ view: viewNow.current, side: 'numbers', motion: false })).then(
      (r) => {
        if (r.ok && r.result) {
          setNumbersReady(false)
          setNumbersDoc({ key: ask, doc: r.result })
        } else numbersAsk.current = ''
      },
      () => {
        numbersAsk.current = ''
      }
    )
  }, [active, reportId, holding, side, chartOpen, report, textKey, key, numbersDoc, wide])

  // The company's reports, for the subtitle's menu of its other reports.
  useEffect(() => {
    if (!active || !reportId) return
    let live = true
    void window.tearsheet.listReports(LIST_LIMIT).then((r) => {
      if (live && r.ok && r.result) setList(r.result)
    })
    return () => {
      live = false
    }
  }, [active, reportId, refresh])

  const reportCik = useRef<number | null>(null)
  reportCik.current = report?.cik ?? null
  // The shown company's every version, for the date menu.
  // (The one just loaded, so the menu is ready as its report comes on show.)
  const shownCik = loadedNow?.cik ?? report?.cik ?? null
  useEffect(() => {
    if (!active || !asked || shownCik === null) return
    const cik = shownCik
    let live = true
    void window.tearsheet.listReports(undefined, false, cik).then((r) => {
      const rows = r.result
      if (!live || !r.ok || !rows) return
      const on = reportCik.current
      setCompany((now) => ({ ...(on !== null && now[on] ? { [on]: now[on] } : {}), [cik]: rows }))
    })
    return () => {
      live = false
    }
  }, [active, asked, shownCik, refresh])

  // A Flag link in the frame. The sheet names the claim by the report on show.
  const html = useRef<string | undefined>(undefined)
  html.current = report?.html
  const shownId = useRef<string | null>(null)
  shownId.current = report?.report_id ?? null
  useEffect(
    () =>
      window.tearsheet.onFlagRequested(({ claimId }) => {
        const id = shownId.current
        if (id) setFlag({ reportId: id, claimId, ...claimOf(html.current, claimId) })
      }),
    []
  )
  // The sheet belongs to the report it was opened on.
  useEffect(() => setFlag(null), [reportId, active])

  // An open link in the frame, while the report page is showing a report.
  const activeNow = useRef(active)
  activeNow.current = active
  const reportNow = useRef(reportId)
  reportNow.current = reportId
  const openViewNow = useRef<(view: ViewId, item: string | null) => void>(() => {})
  useEffect(
    () =>
      window.tearsheet.onOpenView(({ view, item }) => {
        if (activeNow.current && reportNow.current) openViewNow.current(view, item)
      }),
    []
  )

  const viewShown = useCallback((next: View) => setChosen((now) => (now.reportId === reportId && now.view === next ? now : { reportId, view: next })), [reportId])
  const show = useCallback(
    (next: View) => {
      viewShown(next)
      setViewAsks((n) => n + 1)
    },
    [viewShown]
  )
  const retry = useCallback(() => setTries((n) => n + 1), [])
  // The page of the report asked for can be seen: it and everything round it change together.
  const drawn = (docKey: string) => {
    if (loaded && docKey === textKey && kept?.doc !== loaded) setKept({ key: docKey, doc: loaded })
  }
  // ⌘3 and the Chart button. Opening starts the Numbers / Text switch on Text every time, and
  // places the chart afresh; closing lets the split slide away before the report gets its
  // columns back.
  const chartNow = useRef(chart)
  chartNow.current = chart
  const closeTimer = useRef<number | undefined>(undefined)
  useEffect(() => () => window.clearTimeout(closeTimer.current), [])
  const setPanel = useCallback((next: Panel) => {
    panelNow.current = next
    setHeld((h) => ({ ...h, panel: next }))
  }, [])
  // Opens the panel, or stops it sliding shut. From closed, the switch starts on Text and the
  // panel is placed afresh (at Half, by the report page).
  const openPanel = useCallback(() => {
    window.clearTimeout(closeTimer.current)
    if (chartNow.current === 'closed') {
      setSide('text')
      setSplitState(null)
    }
    setChart('open')
  }, [])
  // ⌘3 and the Chart button open the panel on the price chart (or stop it sliding shut), and
  // close it whatever it shows.
  const toggleChart = useCallback(() => {
    window.clearTimeout(closeTimer.current)
    if (chartNow.current === 'open') {
      setChart('closing')
      closeTimer.current = window.setTimeout(() => setChart('closed'), splitOutMs())
    } else {
      if (chartNow.current === 'closed') setPanel(opened(panelNow.current))
      openPanel()
    }
  }, [openPanel, setPanel])
  // A link opens the panel as ⌘3 would, then on the view it names: a closed panel starts afresh,
  // so the price chart that mounts in it counts only this opening's links for its range. A link
  // while the panel slides shut opens it again. It never reloads the report: the text frame's
  // load is left as it is.
  const openView = useCallback(
    (view: ViewId, item: string | null) => {
      const from = chartNow.current === 'closed' ? opened(panelNow.current) : panelNow.current
      const next = askedView(from, chartNow.current === 'open', view, item)
      if (!next) return
      setPanel(next)
      if (chartNow.current !== 'open') openPanel()
    },
    [openPanel, setPanel]
  )
  openViewNow.current = openView
  const showView = useCallback((view: ViewId) => setPanel(switched(panelNow.current, view)), [setPanel])
  const historyDownloaded = useCallback(() => setNumbersVersion((n) => n + 1), [])
  const setSplit = useCallback((next: Split) => setSplitState(next), [])
  const closeFlag = useCallback(() => setFlag(null), [])

  const saveFlag = useCallback(
    async (note: string): Promise<string | null> => {
      if (!flag) return null
      const reply = await window.tearsheet.flagClaim(flagClaimId(flag.reportId, flag.claimId), note)
      if (!reply.ok) return reply.error?.message || 'The flag wasn’t saved.'
      notify('Flag saved', 'Resolve it in the next spot-check.')
      return null
    },
    [flag, notify]
  )

  return {
    reportId,
    report,
    textKey: shownText,
    next: holding && loadedNow ? { key: textKey, html: loadedNow.html, view: viewAsked } : null,
    drawn,
    onShow,
    numbers,
    numbersReady,
    setNumbersReady,
    oneColumn,
    setOneColumn,
    error,
    listed: list.find((r) => r.report_id === reportId) ?? null,
    view,
    viewAsks,
    side,
    chartOpen,
    chartClosing: chart === 'closing',
    split,
    panel: mine.panel,
    memory: mine.memory,
    numbersVersion,
    others: report ? otherReports((report.cik !== null && company[report.cik]) || [], report.cik, report.report_id) : [],
    flag,
    show,
    viewShown,
    retry,
    setSide,
    toggleChart,
    openView,
    showView,
    historyDownloaded,
    setSplit,
    closeFlag,
    saveFlag
  }
}
