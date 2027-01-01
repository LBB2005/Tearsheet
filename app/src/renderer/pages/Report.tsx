// The report page (the spec's "Pages → 1. Report"). The report itself stays the engine's HTML in
// a sandboxed frame: its numbers column, its two views and its section links are the engine's
// (same-page links and CSS, and the one script it allows). Around it, the app adds the toolbar's
// parts: the Summary / Full report switch (⌘1, ⌘2), the company's other reports under the date, the
// Numbers / Text switch while the chart is open, the Chart button (⌘3) and the downloads. The chart opens from the right as a split beside the report,
// with a divider between them (chart/split.ts): the report keeps the rest of the width, and in
// Full it is hidden until the divider is dragged back. A narrow window keeps the split, and a
// resize moves it at once, with no glide. The panel shows one view at a time (panel/state.ts):
// the price chart, or a chart or table a link in the report opened bigger, with the same switch,
// and close button. The state lives in report/useReport.ts.

import { useEffect, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent, type ReactNode, type RefObject } from 'react'
import { createPortal, flushSync } from 'react-dom'

import type { ViewId } from '../../main/navigation'
import type { ReportSummary } from '../../shared/protocol'
import { reportCss, withLook } from '../appearance/report'
import { useAppearance } from '../appearance/store'
import { ChartPane } from '../chart/ChartPane'
import { Divider } from '../chart/Divider'
import { DIV, fitsBeside, halfSplit, snapWidth, splitWidth, TEXT_MIN, type Snap } from '../chart/split'
import { PanelClose, PanelSwitch } from '../panel/PanelHead'
import { viewTitle } from '../panel/titles'
import { useReportNumbers } from '../panel/useReportNumbers'
import type { PanelChrome } from '../panel/ViewFrame'
import { ViewPane } from '../panel/ViewPane'
import { useTextFrames } from '../report/frames'
import { openOn, postView, viewSaid } from '../report/frameView'
import { NumbersSizer, postWidth } from '../report/NumbersSizer'
import { numbersWidth, widthCss } from '../report/numbersWidth'
import type { ReportPage } from '../report/useReport'
import { swap } from '../shell/hold'
import { oneColumn, reportChoice, shownSide, type View } from '../report/view'
import { Menu, type MenuPlace } from '../shell/Menu'

import '../report/report.css'

// The date menu keeps this far from the window's sides.
const EDGE = 8

const CHART_ICON = (
  <svg viewBox="0 0 24 24" aria-hidden="true">
    <path d="M3 17l5-6 4 4 7-9" />
    <path d="M3 21h18" />
  </svg>
)

const CHEVRON = (
  <svg viewBox="0 0 24 24" aria-hidden="true">
    <path d="M7 10l5 5 5-5" />
  </svg>
)

// The width of an element, kept up to date as it changes. A change is drawn in the frame whose
// layout made it (flushSync), so the chart beside the report never lags a resized window by a
// frame, and the split keeps its share as the window moves.
function useWidth(ref: RefObject<HTMLElement>): number {
  const [width, setWidth] = useState(0)
  useLayoutEffect(() => {
    const el = ref.current
    if (!el) return
    const measure = () => setWidth(el.getBoundingClientRect().width)
    measure()
    const watch = new ResizeObserver(() => flushSync(measure))
    watch.observe(el)
    return () => watch.disconnect()
  }, [ref])
  return width
}

// A frame says it has loaded a little before it draws its first picture.
const PAINT_MS = 100

// Whether the report last went to one column, or back to two, because the page was resized
// (rather than the chart opening, closing or changing width). ReportTools reads it to show the
// Numbers / Text switch at once when a resize brings it.
let oneByResize = false

export function Report({ page, wide }: { page: ReportPage; wide: boolean }) {
  const { report, error, chartOpen, chartClosing, panel } = page
  const box = useRef<HTMLDivElement>(null)
  // Everything right of the sidebar: the report page's own width.
  const avail = useWidth(box)
  // The page's width changed in this render: the window or the sidebar was resized. The chart
  // moves with it at once, as a Mac window's parts do, with no glide (chart.css .resizing). Going
  // back to half, an arrow key or a snap still glides the divider.
  const lastAvail = useRef(avail)
  const resizing = avail !== lastAvail.current
  useLayoutEffect(() => {
    lastAvail.current = avail
  })
  // A drag of the divider, live: where it would snap, before it is let go.
  const [drag, setDrag] = useState<Snap | null>(null)
  const [dragging, setDragging] = useState(false)
  const dragNow = useRef<{ on: boolean; snap: Snap | null }>({ on: false, snap: null })

  // The chart opens at Half, in the space there is.
  const placed = page.split ?? (chartOpen && avail > 0 ? halfSplit(avail) : null)
  useLayoutEffect(() => {
    if (chartOpen && !page.split && placed) page.setSplit(placed)
  })

  const at = drag ?? placed
  // The chart sits beside the report, with the divider, in a window of any width Tearsheet
  // allows: narrowing past 1,100 px (where the sidebar goes over the page) doesn't change it.
  // Only a page with no room for both (chart/split.ts) gives the chart all of it, alone.
  const fits = fitsBeside(avail)
  const split = chartOpen && at !== null && fits
  const full = split && at.mode === 'full'
  const alone = chartOpen && !fits
  const chartW = !chartOpen ? 0 : !fits ? avail : at ? splitWidth(at, avail) : 0
  // In Full the divider stays at the left, so the report can be dragged back.
  const paneW = full ? Math.max(0, avail - DIV) : chartW
  // The report's width. Hidden behind a Full chart, or one alone, it keeps the whole width
  // (chart.css), so it never squeezes to nothing and keeps its place.
  const reportW = split && !full ? Math.max(0, avail - chartW - DIV) : avail
  const one = oneColumn(reportW)
  useLayoutEffect(() => {
    if (page.oneColumn === one) return
    oneByResize = resizing
    page.setOneColumn(one)
  })
  const showing = shownSide(page.side, one, page.numbers !== null && page.numbersReady, chartOpen && wide)

  const onStart = () => {
    dragNow.current = { on: true, snap: null }
    setDragging(true)
  }
  const onDrag = (clientX: number) => {
    const r = box.current?.getBoundingClientRect()
    if (!r || !dragNow.current.on) return
    const next = snapWidth(r.right - clientX - DIV / 2, r.width)
    dragNow.current.snap = next
    setDrag(next)
  }
  const onDrop = () => {
    const { on, snap } = dragNow.current
    if (!on) return
    dragNow.current = { on: false, snap: null }
    setDragging(false)
    setDrag(null)
    if (snap) page.setSplit({ mode: snap.mode, width: snap.width })
  }
  const onHalf = () => page.setSplit(halfSplit(avail))
  const onStep = (delta: number) => {
    const next = full && delta < 0 ? snapWidth(avail - TEXT_MIN - DIV, avail) : snapWidth(chartW + delta, avail)
    page.setSplit({ mode: next.mode, width: next.width })
  }

  // The divider goes (the chart closing, or no room beside the report) mid-drag: drop the drag,
  // so the shield and the cursor never stick and a stale drag never decides the next opening.
  useEffect(() => {
    if (split) return
    dragNow.current = { on: false, snap: null }
    setDragging(false)
    setDrag(null)
  }, [split])

  const snapped = drag !== null && (drag.mode === 'half' || drag.mode === 'full')
  const cls = ['rpage', chartOpen && 'chartopen', chartClosing && 'closing', (full || alone) && !chartClosing && 'full', dragging && 'dragging', snapped && 'snapped', resizing && 'resizing']
    .filter(Boolean)
    .join(' ')
  const reportId = page.reportId
  const named = report ?? page.listed
  const text = report ? { key: page.textKey, html: report.html } : null
  const texts = useTextFrames(text, error !== null)
  // Another report loads under the one on show; once its page is drawn, the title, the toolbar and
  // the page change in one picture (shell/hold.ts).
  const { next } = page
  const nextNow = useRef({ next, drawn: page.drawn })
  nextNow.current = { next, drawn: page.drawn }
  const takeNext = (key: string) =>
    swap(() => {
      const { next: doc, drawn } = nextNow.current
      if (doc?.key !== key) return
      texts.take(doc)
      drawn(key)
    })
  // Out of sight, the page is waited for until its frame has drawn.
  const painting = useRef<number | undefined>(undefined)
  useEffect(() => () => window.clearTimeout(painting.current), [])
  const waiting = error === null && texts.shown === null
  const frames = next ? [...texts.frames, next] : texts.frames
  // The look from Settings → Appearance goes into each frame's page (appearance/report.ts). A new
  // look loads the frames again; it only changes on the Appearance page, never with a report open.
  const { resolved } = useAppearance()
  const look = useMemo(() => reportCss(resolved), [resolved])
  // Each frame starts at the numbers column's width kept when it was first put in the page, so
  // its page never changes (which would load it again) as the width is dragged later; the line
  // gives it the width by message as it loads and after (report/NumbersSizer.tsx).
  // It starts on the view on show then, too, and is asked for another by message (frameView.ts).
  const starts = useRef(new Map<string, { width: number; view: View }>())
  const startPage = (key: string, html: string, view: View) => {
    let from = starts.current.get(key)
    if (from === undefined) {
      from = { width: numbersWidth(), view }
      starts.current.set(key, from)
    }
    return withLook(openOn(html, from.view), look + widthCss(from.width))
  }
  const onFrameLoad = (frame: HTMLIFrameElement) => postWidth(frame, numbersWidth())
  // A frame gone from the page needs nothing kept for it.
  useEffect(() => {
    const keys = new Set(frames.map((f) => f.key))
    for (const key of starts.current.keys()) if (!keys.has(key)) starts.current.delete(key)
  })
  // The toolbar's Summary / Full report switch, ⌘1 and ⌘2 go to the report's frame; the frame says
  // which view it is on as it loads, and when a link in it moves to the other.
  const textFrame = useRef<HTMLIFrameElement | null>(null)
  const asksSeen = useRef(page.viewAsks)
  useEffect(() => {
    if (asksSeen.current === page.viewAsks) return
    asksSeen.current = page.viewAsks
    postView(textFrame.current, page.view)
  }, [page.viewAsks, page.view])
  const { viewShown } = page
  useEffect(() => {
    const heard = (e: MessageEvent) => {
      const view = viewSaid(e.data)
      if (view && textFrame.current && e.source === textFrame.current.contentWindow) viewShown(view)
    }
    window.addEventListener('message', heard)
    return () => window.removeEventListener('message', heard)
  }, [viewShown])
  // The report shows both its columns: the line between them can be dragged.
  const columns = !one && showing === 'text' && !full && !alone && !chartClosing

  // The panel's views. The price chart mounts the first time it shows in an opening and stays
  // mounted, hidden, while another view shows, so switching back keeps it as it was. A view's
  // pane mounts as it shows. Either one mounting while the panel was already open fades in where
  // the panel is, rather than sliding in.
  const away = panel.view !== 'price'
  const priceShown = useRef(false)
  if (!chartOpen) priceShown.current = false
  else if (!away) priceShown.current = true
  const openBefore = useRef(false)
  useEffect(() => {
    openBefore.current = chartOpen
  })
  const views = useReportNumbers(reportId, away, page.numbersVersion)
  const titleOf = (v: ViewId) => viewTitle(v, views.numbers?.tables ?? null)
  const chrome: PanelChrome = {
    switcher: <PanelSwitch view={panel.view} last={panel.last} title={titleOf} onShow={page.showView} />,
    close: <PanelClose onClose={page.toggleChart} />
  }

  return (
    <div ref={box} className={cls} data-wait={waiting || undefined}>
      <div className="rmain">
        {error && (
          <div className="notice error rerror" role="alert">
            <span>
              <b>The report didn’t open.</b> {error}
            </span>
            <button className="plain" onClick={page.retry}>
              Try again
            </button>
          </div>
        )}
        {report?.bar?.move_note && texts.frames.length > 0 && <p className="rmove">{report.bar.move_note}</p>}
        {texts.frames.length > 0 && (
          <div className="rframe">
            {/* A sandbox: no forms, pop-ups or top-level navigation (Technical Plan §12), and no
                scripts but the one the engine's page allows by its hash, which takes the numbers
                column's width and the view from this window (report/numbersWidth.ts,
                report/frameView.ts). The numbers frame, one
                column only, runs none. The text and numbers frames are the same report, with Text
                or Numbers as its one column beside the chart; the one not on show stays loaded, at
                the same size, so it keeps its place. While another text frame loads, the one on
                show stays under it (report/frames.ts). Over them, in two columns, the line between
                the columns (report/NumbersSizer.tsx). */}
            {frames.map((f) => {
              const asked = f.key === text?.key
              const coming = f.key === next?.key
              const on = showing === 'text' ? ' on' : ''
              const phase = coming ? ' wait' : !asked || texts.shown === f.key || !page.onShow ? '' : texts.ready === f.key ? ' fadein' : ' wait'
              return (
                <iframe
                  key={f.key}
                  ref={(el) => {
                    if (asked && el) textFrame.current = el
                  }}
                  className={`report-frame${on}${phase}`}
                  aria-hidden={showing !== 'text' || !asked}
                  title="Report"
                  sandbox="allow-scripts"
                  srcDoc={startPage(f.key, f.html, coming && next ? next.view : page.view)}
                  onLoad={(e) => {
                    onFrameLoad(e.currentTarget)
                    if (asked) texts.loaded(f.key)
                    if (!coming && page.onShow) return
                    window.clearTimeout(painting.current)
                    painting.current = window.setTimeout(() => (coming ? takeNext(f.key) : texts.take(f)), PAINT_MS)
                  }}
                />
              )
            })}
            {columns && <NumbersSizer frame={reportW} />}
            {page.numbers && (
              <iframe
                key={`numbers:${page.textKey}`}
                className={showing === 'numbers' ? 'report-frame on' : 'report-frame'}
                aria-hidden={showing !== 'numbers'}
                title="Report, numbers"
                sandbox=""
                srcDoc={withLook(page.numbers.html, look)}
                onLoad={() => page.setNumbersReady(true)}
              />
            )}
          </div>
        )}
      </div>
      {split && (
        <Divider
          label={drag?.label ?? null}
          dragging={dragging}
          width={chartW}
          max={avail}
          onStart={onStart}
          onDrag={onDrag}
          onDrop={onDrop}
          onHalf={onHalf}
          onStep={onStep}
        />
      )}
      {dragging && <div className="dragshield" />}
      {chartOpen && reportId && priceShown.current && (
        <ChartPane
          key={reportId}
          reportId={reportId}
          cik={named?.cik ?? null}
          ticker={named?.ticker ?? null}
          name={named?.name ?? null}
          width={paneW}
          split={split}
          onClose={page.toggleChart}
          switcher={chrome.switcher}
          away={away}
          swap={openBefore.current}
          rangeAsk={panel.rangeAsk}
          onHistory={page.historyDownloaded}
          keyNumbers={report ? report.key_numbers : undefined}
        />
      )}
      {chartOpen && reportId && away && (
        <ViewPane
          key={`${reportId}:${panel.view}`}
          view={panel.view}
          item={panel.item}
          numbers={views.numbers}
          problem={views.problem}
          retry={views.retry}
          ticker={named?.ticker ?? 'This company'}
          memory={page.memory}
          chrome={chrome}
          width={paneW}
          swap={openBefore.current}
        />
      )}
    </div>
  )
}

// The Numbers / Text switch: which column of the report sits beside the chart. `still` is read
// as it appears: it then shows without its settle-in.
function SideSwitch({ page, still }: { page: ReportPage; still: boolean }) {
  const [quiet] = useState(still)
  const pick = (side: 'numbers' | 'text') => () => page.setSide(side)
  return (
    <span className={quiet ? 'sidesw still' : 'sidesw'} role="group" aria-label="Beside the chart">
      <span className="bl">Beside the chart</span>
      <span className="segt">
        <button className={page.side === 'numbers' ? 'on' : ''} aria-pressed={page.side === 'numbers'} onClick={pick('numbers')}>
          Numbers
        </button>
        <button className={page.side === 'text' ? 'on' : ''} aria-pressed={page.side === 'text'} onClick={pick('text')}>
          Text
        </button>
      </span>
    </span>
  )
}

const REFRESH_ICON = (
  <svg viewBox="0 0 24 24" aria-hidden="true">
    <path d="M4 12a8 8 0 0 1 13.7-5.6L20 8.5" />
    <path d="M20 4v4.5h-4.5" />
    <path d="M20 12a8 8 0 0 1-13.7 5.6L4 15.5" />
    <path d="M4 20v-4.5h4.5" />
  </svg>
)

// Dig deeper's icon: a spark.
const DIG_ICON = (
  <svg viewBox="0 0 24 24" aria-hidden="true">
    <path d="M12 3.5l2.1 6.4 6.4 2.1-6.4 2.1L12 20.5l-2.1-6.4L3.5 12l6.4-2.1z" />
  </svg>
)

const DOWNLOAD_ICON = (
  <svg viewBox="0 0 24 24" aria-hidden="true">
    <path d="M12 4v10.5" />
    <path d="M7.5 10.5L12 15l4.5-4.5" />
    <path d="M5 20h14" />
  </svg>
)

const VIEWS: [View, string, string][] = [
  ['summary', 'Summary', '⌘1'],
  ['full', 'Full report', '⌘2']
]

// The download button and its menu: the saved report as a PDF, a slide deck or an Excel workbook
// (main/downloads.ts), the same three files as the links at the end of the report.
function Downloads({ reportId }: { reportId: string }) {
  const [at, setAt] = useState<MenuPlace | null>(null)
  const get = (kind: 'pdf' | 'pptx' | 'xlsx') => () => void window.tearsheet.downloadReport(kind, reportId)
  return (
    <>
      <button
        className="plain cbtn icon"
        aria-label="Download this report"
        title="Download this report"
        aria-haspopup="menu"
        aria-expanded={at !== null}
        onClick={(e) => {
          const r = e.currentTarget.getBoundingClientRect()
          setAt((open) => (open ? null : { left: r.right - 200, top: r.bottom + 6 }))
        }}
      >
        {DOWNLOAD_ICON}
      </button>
      {at && (
        <Menu
          label="Download"
          at={at}
          onClose={() => setAt(null)}
          entries={[
            { kind: 'heading', label: 'Download' },
            { kind: 'item', label: 'PDF', onSelect: get('pdf') },
            { kind: 'item', label: 'Slide deck', onSelect: get('pptx') },
            { kind: 'item', label: 'Excel workbook', onSelect: get('xlsx') }
          ]}
        />
      )}
    </>
  )
}

// The toolbar's right side on the report page: the Numbers / Text switch while the chart is open
// beside the report, the Summary / Full report switch, the report's date with the company's other
// reports (`date`), Dig deeper (today's picture of the stock: pages/Dig.tsx), Refresh (a new
// report on this company, after a confirm: shell/refresh.ts), the Chart button and the downloads.
// The words on the buttons fold away when the toolbar runs out of room (report/bar.ts FOLDS).
export function ReportTools({ page, wide, date, onRefresh, onDig }: { page: ReportPage; wide: boolean; date?: ReactNode; onRefresh?: () => void; onDig?: () => void }) {
  // The switch settles in when the chart brings it (opening, or leaving Full). A resize that
  // brings it (the window widened past 1,100 px, or the report narrowed to one column) shows it
  // at once, as the rest of the window moves at once.
  const seen = useRef({ wide, one: page.oneColumn })
  useLayoutEffect(() => {
    seen.current = { wide, one: page.oneColumn }
  })
  const byResize = wide !== seen.current.wide || (page.oneColumn !== seen.current.one && oneByResize)
  return (
    <>
      {page.chartOpen && wide && page.split?.mode !== 'full' && page.oneColumn && <SideSwitch page={page} still={byResize} />}
      {page.report && (
        <span className="segt rviews" role="group" aria-label="What the report shows">
          {VIEWS.map(([view, label, keys]) => (
            <button key={view} className={page.view === view ? 'on' : ''} aria-pressed={page.view === view} title={`${label} (${keys})`} onClick={() => page.show(view)}>
              {label}
            </button>
          ))}
        </span>
      )}
      <span className="rdiv" aria-hidden="true" />
      {date}
      {onDig && (
        <button className="plain cbtn" aria-label="Dig deeper" title="Dig deeper: today’s picture of this stock, its sector, market, peers, analysts, insiders and news" onClick={onDig}>
          {DIG_ICON}
          <span className="bl">Dig deeper</span>
        </button>
      )}
      {onRefresh && (
        <button className="plain cbtn" aria-label="Refresh" title="Refresh: write a new report on this company. You’re asked first." onClick={onRefresh}>
          {REFRESH_ICON}
          <span className="bl">Refresh</span>
        </button>
      )}
      <button className="plain cbtn" aria-label="Chart" aria-pressed={page.chartOpen} title="Open or close the chart (⌘3)" onClick={page.toggleChart}>
        {CHART_ICON}
        <span className="bl">Chart</span>
      </button>
      {page.report && <Downloads reportId={page.report.report_id} />}
    </>
  )
}

// The toolbar's subtitle. When the company has other reports, it is a small menu of them, newest
// first; picking one opens it. Its last item deletes the report on show (`onDelete`). Beside the report's top bar it shows `label` (the report's date)
// instead of `text`, and `text` becomes what pointing at it says.
export function ReportSubtitle({
  text,
  others,
  onOpen,
  label,
  className,
  onDelete
}: {
  text: string
  others: ReportSummary[]
  onOpen: (reportId: string) => void
  label?: ReactNode
  className?: string
  onDelete?: () => void
}) {
  const [open, setOpen] = useState(false)
  const [at, setAt] = useState<{ left: number; top: number }>({ left: 0, top: 0 })
  const button = useRef<HTMLButtonElement>(null)
  const box = useRef<HTMLSpanElement>(null)
  const items = useRef<(HTMLButtonElement | null)[]>([])

  // Kept inside the window: the date sits near its right edge.
  useLayoutEffect(() => {
    const el = box.current
    if (open && el) setAt((a) => ({ ...a, left: Math.max(EDGE, Math.min(a.left, window.innerWidth - el.offsetWidth - EDGE)) }))
  }, [open])
  useEffect(() => {
    if (open) items.current[0]?.focus()
  }, [open])
  // A new report, or one with no others, closes the menu.
  useEffect(() => setOpen(false), [text, others.length])

  if (others.length === 0)
    return label ? (
      <span className={className} title={text}>
        {label}
      </span>
    ) : (
      <>{text}</>
    )

  const toggle = () => {
    const r = button.current?.getBoundingClientRect()
    if (r) setAt({ left: r.left - 8, top: r.bottom + 6 })
    setOpen((o) => !o)
  }
  const close = () => {
    setOpen(false)
    button.current?.focus()
  }
  const onKey = (e: KeyboardEvent) => {
    const list = items.current.filter((b): b is HTMLButtonElement => b !== null)
    const i = list.indexOf(document.activeElement as HTMLButtonElement)
    if (e.key === 'Escape') {
      e.preventDefault()
      close()
    } else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault()
      const next = (i + (e.key === 'ArrowDown' ? 1 : -1) + list.length) % list.length
      list[next]?.focus()
    } else if (e.key === 'Tab') close()
  }

  return (
    <>
      <button
        ref={button}
        className={className ?? 'subbtn'}
        aria-haspopup="menu"
        aria-expanded={open}
        title={label ? `${text}. Pick another of this company’s reports.` : 'This company’s other reports'}
        onClick={toggle}
      >
        {label ?? text}
        {CHEVRON}
      </button>
      {open &&
        // On the body, so a click anywhere closes it first, the sidebar too.
        createPortal(
          <>
            <span className="rmenu-scrim" onMouseDown={() => setOpen(false)} />
            <span ref={box} className="rmenu" role="menu" aria-label="Other reports" style={{ left: at.left, top: at.top }} onKeyDown={onKey}>
              <span className="rmenu-h">Other reports</span>
              {others.map((r, i) => {
                const choice = reportChoice(r)
                return (
                  <button
                    key={r.report_id}
                    ref={(b) => {
                      items.current[i] = b
                    }}
                    role="menuitem"
                    onClick={() => {
                      setOpen(false)
                      onOpen(r.report_id)
                    }}
                  >
                    <span>{choice.label}</span>
                    <small>{choice.note}</small>
                  </button>
                )
              })}
              {onDelete && (
                <>
                  <span className="rmenu-sep" role="separator" />
                  <button
                    ref={(b) => {
                      items.current[others.length] = b
                    }}
                    role="menuitem"
                    className="danger"
                    onClick={() => {
                      setOpen(false)
                      onDelete()
                    }}
                  >
                    <span>Delete this report</span>
                  </button>
                </>
              )}
            </span>
          </>,
          document.body
        )}
    </>
  )
}
