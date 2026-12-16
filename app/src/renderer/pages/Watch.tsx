// The Watchlist, flat on the main sheet (the Floating design's "Signal, open", Liam, 15 Dec 2026):
// the lists as tabs; a line of what needs a look; on the left the companies, one hairline row each
// with a bar out from the report's price, and "Up and down" right under them; and on the right the
// picked company (its move since the report, the chart with the report's range ahead, key numbers,
// factors, alerts and a note), or, with 2 to 6 ticked, a chart comparing them with the S&P 500.
// Every number comes from the engine (get_watchlist, engine watchlist.py); alerts arrive as
// watch_changed notes, which App turns into a fresh `refresh`. A right-click on a company (its
// row, the needs-a-look line, the detail's heading, the compare table) opens the stock menu
// (stock/menu.ts), whose Compare ticks it. Write takes asks Dig deeper's AI for a take on each
// company, one after another (the take line, watch/TakeStrip.tsx); each row shows its take's day.

import '../watch/watch.css'

import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from 'react'

import type { CallResult } from '../../preload/api'
import type { FactorItem, LineState, PredictionPrices, WatchEvent, WatchItemBack, WatchList, WatchPage, WatchRow } from '../../shared/protocol'
import { ADVICE_SHORT } from '../../shared/wording'
import { callsPerReportOf, perReportOf, planSummary } from '../home/line'
import { CompareChart } from '../log/CompareChart'
import { compareSeries, sinceFor, type CompareRange, type CompareSeries } from '../log/compare'
import { shortDate } from '../nav'
import type { Notice } from '../overlays/Toast'
import { Spinner } from '../setup/parts'
import { money } from '../shell/Sidebar'
import { useStockMenu, type StockMenu } from '../stock/StockMenu'
import { Axis, Diverge } from '../watch/Diverge'
import { PriceChart } from '../watch/PriceChart'
import { Spark } from '../watch/Spark'
import { TakeStrip } from '../watch/TakeStrip'
import { ThenNow, UpDown } from '../watch/UpDown'
import {
  ageWords,
  attention,
  averageSince,
  barEnd,
  barSpot,
  byReason,
  flipOf,
  groups,
  inOrder,
  isSmart,
  listName,
  liveKey,
  loadKey,
  loadOrder,
  loadPick,
  movePct,
  moveTone,
  needsLook,
  readable,
  rowsOf,
  saveKey,
  saveOrder,
  savePick,
  takeWords,
  toTake,
  SMART,
  nothingToQueue,
  toQueue,
  topReason,
  upAndDown,
  watchCsv,
  watchCsvName,
  type ListKey,
  type WatchOrder
} from '../watch/watch'

export interface WatchProps {
  // Changes whenever the watchlist may have changed: an alert check, a finished report, the line.
  refresh: number
  // A company to open, from a Mac notification's click (main/watchAlerts.ts); `n` makes a second
  // click on the same company count.
  focus: { cik: number; n: number } | null
  onOpenReport: (reportId: string) => void
  // Dig deeper on a company with a report (pages/Dig.tsx).
  onDig: (stock: { cik: number; ticker: string }) => void
  onNotify: (title: string, text?: string, tone?: Notice['tone'], extra?: Pick<Notice, 'action' | 'ms'>) => void
  // The toolbar's line under the title.
  onSubtitle: (text: string) => void
}

const SPANS: [days: number, label: string][] = [
  [63, '3M'],
  [126, '6M'],
  [252, '1Y']
]
const ORDERS: [WatchOrder, string][] = [
  ['move', 'Biggest move'],
  ['date', 'Newest report']
]
const UNCERTAINTY: Record<string, string> = { low: 'Low', medium: 'Medium', high: 'High', very_high: 'Very high', extreme: 'Extreme' }
const UNDO_MS = 8000
const answerOf = <T,>(r: CallResult<T>) => (r.ok ? (r.result as T) : null)
const stockOf = (r: WatchRow) => ({ ticker: r.ticker, cik: r.cik, name: r.name, reportId: r.levels?.report_id ?? null, reportDate: r.levels?.report_date ?? null })
const why = (r: CallResult<unknown>) => r.error?.message || 'Tearsheet’s engine didn’t answer.'

const ICON = {
  plus: 'M12 5v14M5 12h14',
  x: 'M6 6l12 12M18 6L6 18',
  fold: 'M6 9l6 6 6-6',
  bell: 'M18 8a6 6 0 1 0-12 0c0 7-3 8-3 8h18s-3-1-3-8M10.3 20a2 2 0 0 0 3.4 0'
}
const Icon = ({ d }: { d: string }) => (
  <svg className="wic" viewBox="0 0 24 24" aria-hidden="true">
    <path d={d} />
  </svg>
)

function Rate({ rating }: { rating: string | null | undefined }) {
  if (!rating) return <span className="rate none">No report</span>
  return <span className={`rate ${rating.toLowerCase()}`}>{rating}</span>
}

// The report's low to high, with the base, the price at the report and the price now on it.
function Bar({ row }: { row: WatchRow }) {
  const spot = barSpot(row)
  if (!spot) return <span className="wbar empty" aria-hidden="true" />
  const lv = row.levels!
  const label = `Low ${money.format(lv.bear!)}, base ${money.format(lv.base!)}, high ${money.format(lv.bull!)}; now ${money.format(row.price!)}`
  return (
    <span className="wbar" role="img" aria-label={label} title={label}>
      <i className="range" style={{ left: `${spot.bear}%`, width: `${spot.bull - spot.bear}%` }} />
      <i className="base" style={{ left: `${spot.base}%` }} />
      {spot.then !== null && <i className="then" style={{ left: `${spot.then}%` }} />}
      <i className="now" style={{ left: `${spot.now}%` }} />
    </span>
  )
}

export function Watch({ refresh, focus, onOpenReport, onDig, onNotify, onSubtitle }: WatchProps) {
  const [page, setPage] = useState<WatchPage | null>(null)
  const [failed, setFailed] = useState<string | null>(null)
  const [tries, setTries] = useState(0)
  const [again, setAgain] = useState(0)
  const [key, setKeyState] = useState<ListKey>(loadKey)
  const [order, setOrderState] = useState<WatchOrder>(loadOrder)
  const [pick, setPickState] = useState<number | null>(loadPick)
  const [ticked, setTicked] = useState<number[]>([])
  const [folded, setFolded] = useState<Set<string>>(new Set())
  const [naming, setNaming] = useState<'new' | 'rename' | null>(null)
  const [nameText, setNameText] = useState('')
  const [adding, setAdding] = useState('')
  const [busy, setBusy] = useState(false)
  const queueing = useRef(false) // an Add to the line is on its way (a double click sends one)
  const [lists, setListsOpen] = useState(false)
  const [newFor, setNewFor] = useState(false)
  // The question before reports are queued, shown where it was asked: the list's, or a company's
  // (its CIK), in its panel.
  const [queueAsk, setQueueAsk] = useState<{ tickers: string[]; text: string; existing: 'update' | 'full'; from: 'list' | number } | null>(null)
  const [takeAsk, setTakeAsk] = useState<{ ciks: number[]; text: string } | null>(null)
  const [takeLine, setTakeLine] = useState<LineState | null>(null)
  const subtitle = useRef(onSubtitle)
  subtitle.current = onSubtitle
  const reload = useCallback(() => setAgain((n) => n + 1), [])
  const stockMenu = useStockMenu()

  useEffect(() => {
    let live = true
    window.tearsheet.getWatchlist().then(
      (r) => {
        if (!live) return
        if (r.ok && r.result) {
          setPage(r.result)
          setFailed(null)
          const c = r.result.counts
          subtitle.current(c.watched ? `${c.watched} watched${c.needs_look ? ` · ${c.needs_look} with new alerts` : ''}${r.result.as_of ? ` · ${shortDate(r.result.as_of)} close` : ''}` : 'Nothing watched yet')
        } else setFailed(why(r))
      },
      (e: unknown) => live && setFailed(e instanceof Error ? e.message : 'Tearsheet’s engine didn’t answer.')
    )
    return () => {
      live = false
    }
  }, [refresh, tries, again])

  // The take line as the engine last said, and every change to it; a finished take changes a
  // row's take day.
  useEffect(() => {
    let live = true
    window.tearsheet.getTakeLine().then(
      (r) => live && r.ok && r.result && setTakeLine(r.result),
      () => undefined
    )
    const off = window.tearsheet.onNotification((note) => {
      if (note.method === 'take_line_changed') {
        setTakeLine(note.params as unknown as LineState)
        reload()
      } else if (note.method === 'take_done') reload()
      else if (note.method === 'hello') {
        // A restarted engine has the take line back paused and says nothing else.
        void window.tearsheet.getTakeLine().then((r) => live && r.ok && r.result && setTakeLine(r.result))
        reload()
      }
    })
    return () => {
      live = false
      off()
    }
  }, [reload])

  const setKey = (k: ListKey) => {
    setKeyState(k)
    saveKey(k)
    setTicked([])
    setNaming(null)
    setQueueAsk(null)
    setTakeAsk(null)
  }
  const setOrder = (o: WatchOrder) => {
    setOrderState(o)
    saveOrder(o)
  }
  const setPick = useCallback((cik: number) => {
    setPickState(cik)
    savePick(cik)
    setListsOpen(false)
    setNewFor(false)
  }, [])

  // A Mac notification's click: All watched, on that company.
  useEffect(() => {
    if (!focus) return
    setKeyState('all')
    setPick(focus.cik)
    setTicked([])
  }, [focus, setPick])

  const shownKey = page ? liveKey(page, key) : key
  const rows = useMemo(() => (page ? inOrder(rowsOf(page, shownKey), order) : []), [page, shownKey, order])
  const parts = useMemo(() => (page && shownKey === 'all' ? groups(page).map((g) => ({ ...g, rows: inOrder(g.rows, order) })) : null), [page, shownKey, order])
  // The first company shown is open until one is picked.
  const row = rows.find((r) => r.cik === pick) ?? parts?.[0]?.rows[0] ?? rows[0] ?? null
  const looks = useMemo(() => attention(rows), [rows])
  const compareOn = ticked.length >= 2

  // Seeing a company marks its alerts seen.
  useEffect(() => {
    if (!row || row.unseen === 0) return
    void window.tearsheet.markWatchSeen([row.cik]).then(() => reload())
  }, [row?.cik, row?.unseen, reload]) // eslint-disable-line react-hooks/exhaustive-deps

  // ---------- writes ----------

  const listId = (): number | null => (typeof shownKey === 'number' ? shownKey : null)

  const add = async () => {
    const text = adding.trim()
    if (!text || busy) return
    setBusy(true)
    const r = await window.tearsheet.addToWatchlist(listId(), text.split(/[\s,]+/).filter(Boolean))
    setBusy(false)
    const a = answerOf(r)
    if (!a) return onNotify('Couldn’t add that', why(r), 'stop')
    setAdding('')
    if (a.added.length) {
      setPick(a.added[0].cik)
      const notes = a.added.map((x) => x.note).filter(Boolean).join(' ')
      onNotify(`Added ${a.added.map((x) => x.ticker).join(', ')} to ${a.list.name}`, [notes, a.skipped.map((s) => s.reason).join(' ')].filter(Boolean).join(' ') || undefined)
    } else if (a.skipped.length) onNotify('Nothing added', a.skipped.map((s) => s.reason).join(' '), 'stop')
    if (typeof shownKey !== 'number' && shownKey !== 'all') setKey(a.list.list_id)
    reload()
  }

  const saveName = async () => {
    const name = nameText.trim()
    if (!name) return setNaming(null)
    const r = naming === 'rename' && typeof shownKey === 'number' ? await window.tearsheet.renameWatchlist(shownKey, name) : await window.tearsheet.createWatchlist(name)
    const l = answerOf(r)
    if (!l) return onNotify(naming === 'rename' ? 'Couldn’t rename the list' : 'Couldn’t make the list', why(r), 'stop')
    setNaming(null)
    if (naming === 'new') setKey(l.list_id)
    reload()
  }

  const newListWith = async (cik: number) => {
    const name = nameText.trim()
    if (!name) return setNewFor(false)
    const made = answerOf(await window.tearsheet.createWatchlist(name))
    const r = row
    if (!made || !r) return onNotify('Couldn’t make the list', undefined, 'stop')
    await window.tearsheet.addToWatchlist(made.list_id, [r.ticker])
    setNewFor(false)
    setNameText('')
    onNotify(`Made “${made.name}” with ${r.ticker}`)
    void cik
    reload()
  }

  const deleteList = async (l: WatchList) => {
    const r = await window.tearsheet.deleteWatchlist(l.list_id)
    const d = answerOf(r)
    if (!d) return onNotify('Couldn’t delete the list', why(r), 'stop')
    setKey('all')
    reload()
    let undone = false
    const timer = window.setTimeout(() => {
      if (!undone) void window.tearsheet.eraseWatchlist(l.list_id)
    }, UNDO_MS + 500)
    const leaving = d.leaving.length
    onNotify(
      `Deleted “${l.name}”`,
      leaving
        ? `${leaving} ${leaving === 1 ? 'company was' : 'companies were'} only in it and leave the watchlist; notes are kept for when they come back.`
        : l.count === 0
          ? 'It was empty.'
          : 'Its companies are still in your other lists.',
      undefined,
      {
        action: {
          label: 'Undo',
          run: () => {
            undone = true
            window.clearTimeout(timer)
            void window.tearsheet.restoreWatchlist(l.list_id).then(() => {
              setKey(l.list_id)
              reload()
            })
          }
        },
        ms: UNDO_MS
      }
    )
  }

  const takeOut = async (l: WatchList, r: WatchRow) => {
    const res = await window.tearsheet.removeFromWatchlist(l.list_id, [r.cik])
    const back = answerOf(res)
    if (!back) return onNotify('Couldn’t take it out', why(res), 'stop')
    reload()
    const items: WatchItemBack[] = back.removed
    const elsewhere = r.lists.filter((id) => id !== l.list_id).length
    onNotify(`Took ${r.ticker} out of ${l.name}`, elsewhere ? 'Still in your other lists.' : 'It’s no longer watched; its note is kept.', undefined, {
      action: {
        label: 'Undo',
        run: () => {
          if (items.length) void window.tearsheet.restoreWatchItems(l.list_id, items).then(reload)
        }
      },
      ms: UNDO_MS
    })
  }

  const toggleIn = async (l: WatchList, r: WatchRow) => {
    if (r.lists.includes(l.list_id)) return takeOut(l, r)
    const res = await window.tearsheet.addToWatchlist(l.list_id, [r.ticker])
    if (!res.ok) onNotify('Couldn’t add it', why(res), 'stop')
    reload()
  }

  const stopWatching = async (r: WatchRow) => {
    if (!page) return
    const taken: [number, WatchItemBack[]][] = []
    for (const id of r.lists) {
      const back = answerOf(await window.tearsheet.removeFromWatchlist(id, [r.cik]))
      if (back) taken.push([id, back.removed])
    }
    setListsOpen(false)
    reload()
    onNotify(`Stopped watching ${r.ticker}`, 'Its reports stay in the sidebar, and its note is kept.', undefined, {
      action: { label: 'Undo', run: () => void Promise.all(taken.map(([id, items]) => window.tearsheet.restoreWatchItems(id, items))).then(reload) },
      ms: UNDO_MS
    })
  }

  const setAlert = async (r: WatchRow, change: { range?: boolean; trigger?: boolean; move?: number; age?: boolean }) => {
    const res = await window.tearsheet.setWatchAlerts([r.cik], change)
    if (!res.ok) onNotify('Couldn’t change the alert', why(res), 'stop')
    reload()
  }

  // Queue reports: ask the line first (it changes nothing), then add on Yes.
  const askQueue = async () => {
    const tickers = toQueue(rows).map((r) => r.ticker)
    if (!tickers.length) return
    const plan = answerOf(await window.tearsheet.planLine(tickers, { existing: 'update' }))
    if (!plan) return onNotify('The report line didn’t answer', undefined, 'stop')
    setTakeAsk(null)
    // Nothing to write: say why where the question would have been (nothingToQueue), not a toast.
    setQueueAsk({
      tickers: plan.items.map((i) => i.ticker),
      text: plan.items.length ? planSummary(plan, perReportOf(plan.line), callsPerReportOf(plan.line)) : nothingToQueue(plan, tickers.length),
      existing: 'update',
      from: 'list'
    })
  }
  // One company, from its panel: an update when it has a report, a full report when it has none.
  const askQueueOne = async (r: WatchRow) => {
    setQueueAsk(null)
    const existing = r.levels ? 'update' : 'full'
    const plan = answerOf(await window.tearsheet.planLine([r.ticker], { existing }))
    if (plan?.items.length) {
      const text = r.levels ? planSummary(plan, perReportOf(plan.line), callsPerReportOf(plan.line)) : `${r.ticker}: ${plan.items[0].official ? 'an official prediction' : 'a report, not an official prediction (one was made in the last 30 days)'}.`
      setQueueAsk({ tickers: [r.ticker], text, existing, from: r.cik })
    } else if (plan?.skipped.some((s) => s.kind === 'up_to_date')) setQueueAsk({ tickers: [], text: nothingToQueue(plan, 1), existing, from: r.cik })
    else onNotify('Can’t queue it', plan?.skipped.map((s) => s.reason).join(' '), 'stop')
  }
  const queue = async () => {
    if (!queueAsk || queueing.current) return
    queueing.current = true
    const r = await window.tearsheet.addToLine(queueAsk.tickers, { existing: queueAsk.existing }).finally(() => {
      queueing.current = false
    })
    setQueueAsk(null)
    if (!r.ok) return onNotify('Couldn’t add to the report line', why(r), 'stop')
    onNotify(`Added ${queueAsk.tickers.length} to the report line`, 'They’re written one after another; the sidebar shows progress.')
    reload()
  }

  const askTake = () => {
    const ciks = toTake(rows).map((r) => r.cik)
    if (!ciks.length) return
    setQueueAsk(null)
    setTakeAsk({ ciks, text: `Write AI takes on ${ciks.length} ${ciks.length === 1 ? 'company' : 'companies'}, one after another? About a minute each, on your AI plan.` })
  }
  const writeTakes = async () => {
    if (!takeAsk) return
    const r = await window.tearsheet.startTakeLine(takeAsk.ciks)
    setTakeAsk(null)
    if (!r.ok || !r.result) return onNotify('Couldn’t start the takes', why(r), 'stop')
    setTakeLine(r.result.line)
    const left = r.result.skipped.map((s) => s.reason).join(' ')
    onNotify(`Writing ${r.result.items.length} ${r.result.items.length === 1 ? 'take' : 'takes'}`, left || 'One after another. Each take is saved on its company’s Dig deeper page, and its row shows the date.')
    reload()
  }
  const answer = (r: CallResult<LineState>) => r.ok && r.result && setTakeLine(r.result)

  const exportCsv = async () => {
    if (!page) return
    const r = await window.tearsheet.saveCsv(watchCsvName(listName(page, shownKey)), watchCsv(rows, page.lists))
    if (r.ok) onNotify(`Saved ${r.name}`, 'In your Downloads folder.', undefined, { action: { label: 'Show in Finder', run: () => void window.tearsheet.showDownload(r.path) } })
    else onNotify('Couldn’t save the CSV', r.message, 'stop')
  }

  // A company's stock menu, with Compare for the chart (2 to 6 ticked).
  const tickOne = (cik: number) => setTicked((t) => (t.includes(cik) ? t.filter((c) => c !== cik) : [...t, cik]))
  const menuOf = (r: WatchRow) =>
    stockMenu.bind(stockOf(r), { compare: { on: ticked.includes(r.cik), toggle: () => tickOne(r.cik), why: ticked.length >= 6 ? 'Six at most' : undefined } })

  // The arrow keys go through the rows as they are shown (folded groups left out), from the one
  // with the keyboard, or from the picked one.
  const onListKey = (e: KeyboardEvent<HTMLElement>) => {
    if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return
    e.preventDefault()
    const all = [...e.currentTarget.querySelectorAll<HTMLElement>('[data-cik]')]
    const from = (e.target as HTMLElement).closest('.wrow, .wudr')
    const here = from ? all.findIndex((b) => from.contains(b)) : all.findIndex((b) => Number(b.dataset.cik) === row?.cik)
    const next = all[here + (e.key === 'ArrowDown' ? 1 : -1)]
    if (!next) return
    setPick(Number(next.dataset.cik))
    next.focus()
  }

  // ---------- drawing ----------

  if (failed && !page)
    return (
      <div className="panels watchv">
        <div className="notice error wline">
          <span>The watchlist didn’t load: {failed}</span>
          <button className="btn2" onClick={() => setTries((n) => n + 1)}>
            Try again
          </button>
        </div>
      </div>
    )
  if (!page)
    return (
      <div className="panels watchv">
        <p className="loading fine">
          <Spinner />
          Loading the watchlist…
        </p>
      </div>
    )

  const current = typeof shownKey === 'number' ? page.lists.find((l) => l.list_id === shownKey) ?? null : null
  const name = listName(page, shownKey)
  const queueN = toQueue(rows).length
  const takeN = toTake(rows).length
  const nameField = (onSave: () => void, label: string) => (
    <span className="inl">
      <input
        className="textfield"
        autoFocus
        aria-label={label}
        placeholder="List name"
        maxLength={60}
        value={nameText}
        onChange={(e) => setNameText(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === 'Enter') void onSave()
          if (e.key === 'Escape') {
            setNaming(null)
            setNewFor(false)
          }
        }}
      />
      <button className="btn2 sm" onClick={() => void onSave()}>
        {naming === 'rename' ? 'Save' : 'Make list'}
      </button>
      <button
        className="btn2 sm quiet"
        onClick={() => {
          setNaming(null)
          setNewFor(false)
        }}
      >
        Cancel
      </button>
    </span>
  )
  const queueQuestion = queueAsk && <Ask text={queueAsk.text} yes={queueAsk.tickers.length > 0 ? 'Add to the line' : null} onYes={() => void queue()} onNo={() => setQueueAsk(null)} />

  // ---------- the list ----------

  const moved = upAndDown(rows)
  const nMoved = moved.up.length + moved.down.length + moved.flat.length
  const avg = averageSince(rows)
  const end = barEnd(rows)

  const rowLine = (r: WatchRow, group: string) => {
    const take = takeWords(r)
    const lv = r.levels
    return (
      <div className={`wrow pickrow${r.cik === row?.cik && !compareOn ? ' on' : ''}${ticked.includes(r.cik) ? ' ticked' : ''}`} key={`${group}:${r.cik}`} {...menuOf(r)}>
        <button data-cik={r.cik} onClick={() => setPick(r.cik)} title={readable(topReason(r)?.text ?? r.move_note ?? '') || undefined}>
          <span className="wco">
            <span>
              <b>
                {r.ticker}
                {needsLook(r) && <i className={r.unseen ? 'dot new' : 'dot'} role="img" aria-label={r.unseen ? 'New alert' : 'Needs a look'} />}
              </b>
              {r.queued ? <span className="rate run">{r.queued === 'writing' ? 'Writing' : 'Queued'}</span> : lv?.rating && <Rate rating={lv.rating} />}
            </span>
            {take && <small className={r.take_queued ? 'wtake q' : 'wtake'}>{take}</small>}
          </span>
          <span className="wwhen">
            {lv ? (
              <>
                <span className="mono">{shortDate(lv.report_date)}</span>
                <small>{ageWords(lv.report_date)}</small>
              </>
            ) : (
              <small>No report yet</small>
            )}
          </span>
          <Diverge move={r.since_report} end={end} />
          <span className="wsince">
            <b className={`mono ${moveTone(r.since_report)}`}>{movePct(r.since_report)}</b>
            <ThenNow row={r} />
          </span>
        </button>
        <input type="checkbox" aria-label={`Compare ${r.ticker}`} title={`Compare ${r.ticker}`} checked={ticked.includes(r.cik)} disabled={!ticked.includes(r.cik) && ticked.length >= 6} onChange={() => tickOne(r.cik)} />
      </div>
    )
  }

  const list = (
    <section className={`wlist${ticked.length ? ' ticking' : ''}`} aria-label={name} onKeyDown={onListKey}>
      {nMoved > 0 && <Axis end={end} />}
      {rows.length === 0 ? (
        <div className="empty">
          <b>{shownKey === 'look' ? 'Nothing needs a look.' : shownKey === 'norep' ? 'Every company here has a report.' : 'Nothing here yet.'}</b>
          <span>{isSmart(shownKey) && shownKey !== 'all' ? 'This list fills itself.' : 'Add a ticker with the box above.'}</span>
        </div>
      ) : parts ? (
        parts.map((g) => {
          const id = String(g.id)
          const shut = folded.has(id)
          return (
            <div key={id} className="wgroup">
              <button
                className="gh"
                aria-expanded={!shut}
                onClick={() => setFolded((f) => (f.has(id) ? new Set([...f].filter((x) => x !== id)) : new Set([...f, id])))}
              >
                <Icon d={ICON.fold} />
                {g.name} <em className="mono">{g.rows.length}</em>
              </button>
              {!shut && <div className="hair">{g.rows.map((r) => rowLine(r, id))}</div>}
            </div>
          )
        })
      ) : (
        <div className="hair">{rows.map((r) => rowLine(r, 'l'))}</div>
      )}
      {(rows.length > 1 || ticked.length > 0) && (
        <p className="whint">
          {ticked.length ? (
            <>
              {ticked.length} ticked{ticked.length < 2 ? ': tick one more to compare' : ''}
              <button className="link" onClick={() => setTicked([])}>
                Clear
              </button>
            </>
          ) : (
            'Tick 2 to 6 to compare them.'
          )}
        </p>
      )}
    </section>
  )

  const head = (
    <>
      <div className="whead">
        {naming === 'rename' ? nameField(saveName, 'List name') : <h3>{name}</h3>}
        {nMoved > 1 && (
          <span className="segc" role="group" aria-label="Order the list">
            {ORDERS.map(([key, label]) => (
              <button key={key} className={order === key ? 'on' : ''} aria-pressed={order === key} onClick={() => setOrder(key)}>
                {label}
              </button>
            ))}
          </span>
        )}
        <p className="meta">
          {rows.length} {rows.length === 1 ? 'company' : 'companies'}
          {avg !== null && (
            <>
              {' · '}
              <b className={`mono ${moveTone(avg)}`}>{movePct(avg)}</b> {nMoved > 1 ? 'average ' : ''}since the report
            </>
          )}
          {nMoved > 1 && ` · ${moved.up.length} up, ${moved.down.length} down${moved.flat.length ? `, ${moved.flat.length} flat` : ''}`}
        </p>
      </div>
      <div className="wtools">
        <input
          className="textfield"
          aria-label="Add a ticker"
          placeholder={`Add to ${current ? current.name : page.lists[0]?.name ?? 'Watchlist'}`}
          value={adding}
          onChange={(e) => setAdding(e.target.value)}
          onKeyDown={(e) => e.key === 'Enter' && void add()}
        />
        {busy && <Spinner />}
        <button
          className="btn2 sm quiet"
          disabled={queueN === 0}
          onClick={() => void askQueue()}
          title={queueN === 0 ? 'Every company here is already in the report line.' : `${queueN} not in the line: an update when it has a report and something is out of date, a full report when it has none`}
        >
          Queue reports
        </button>
        <button className="btn2 sm quiet" disabled={takeN === 0} onClick={askTake} title="Dig deeper’s AI take on each company with a report and no take from the last 7 days">
          Write {takeN ? `${takeN} ` : ''}
          {takeN === 1 ? 'take' : 'takes'}
        </button>
        <button className="btn2 sm quiet" disabled={!rows.length} onClick={() => void exportCsv()}>
          Export CSV
        </button>
        {current && naming !== 'rename' && (
          <>
            <button
              className="btn2 sm quiet"
              onClick={() => {
                setNameText(current.name)
                setNaming('rename')
              }}
            >
              Rename
            </button>
            <button className="btn2 sm danger" onClick={() => void deleteList(current)}>
              Delete list
            </button>
          </>
        )}
      </div>
      {queueAsk?.from === 'list' && queueQuestion}
      {takeAsk && <Ask text={takeAsk.text} yes="Write takes" onYes={() => void writeTakes()} onNo={() => setTakeAsk(null)} />}
      {takeLine && (
        <TakeStrip
          line={takeLine}
          onRemove={(ticker) => void window.tearsheet.removeFromTakeLine(ticker).then(answer)}
          onCarryOn={() => void window.tearsheet.carryOnTakeLine().then(answer)}
          onClear={() => void window.tearsheet.clearTakeLine().then(answer)}
        />
      )}
    </>
  )

  const tab = (k: ListKey, label: string, flagged = false) => (
    <button key={String(k)} className={`wtab${shownKey === k ? ' on' : ''}`} aria-current={shownKey === k ? 'page' : undefined} onClick={() => setKey(k)}>
      {label} <em className="mono">{rowsOf(page, k).length}</em>
      {flagged && <i className="dot new" role="img" aria-label="Something needs a look" />}
    </button>
  )
  const right = compareOn ? (
    <Compare rows={page.rows.filter((r) => ticked.includes(r.cik))} order={ticked} onClear={() => setTicked([])} onRemove={(cik) => setTicked((t) => t.filter((c) => c !== cik))} menuOf={menuOf} />
  ) : row ? (
    <Detail
      key={row.cik}
      row={row}
      lists={page.lists}
      listsOpen={lists}
      onListsOpen={setListsOpen}
      newFor={newFor}
      onNewFor={(on) => {
        setNameText('')
        setNewFor(on)
      }}
      newField={nameField(() => newListWith(row.cik), 'New list name')}
      onToggleIn={(l) => void toggleIn(l, row)}
      onTakeOut={(l) => void takeOut(l, row)}
      onStop={() => void stopWatching(row)}
      onAlert={(c) => void setAlert(row, c)}
      onOpenReport={onOpenReport}
      onDig={() => onDig({ cik: row.cik, ticker: row.ticker })}
      onQueue={() => void askQueueOne(row)}
      question={queueAsk?.from === row.cik ? queueQuestion : null}
      onSaved={reload}
      menu={menuOf(row)}
    />
  ) : null

  return (
    <div className="panels watchv">
      <nav className="wtabs" aria-label="Watchlists">
        {tab(...SMART[0])}
        {page.lists.map((l) => tab(l.list_id, l.name, rowsOf(page, l.list_id).some(needsLook)))}
        {SMART.slice(1).map(([k, label]) => tab(k, label))}
        {naming === 'new' ? (
          nameField(saveName, 'New list name')
        ) : (
          <button
            className="wtab new"
            onClick={() => {
              setNameText('')
              setNaming('new')
            }}
          >
            <Icon d={ICON.plus} />
            New list
          </button>
        )}
      </nav>

      {page.prices_note && <p className="notice wline">{readable(page.prices_note)}</p>}

      {looks.length > 0 && (
        <div className="wline attn" role="region" aria-label="Needs a look">
          <b>
            {looks.length} {looks.length === 1 ? 'needs' : 'need'} a look
          </b>
          {byReason(looks.slice(0, 6)).map(({ text, looks: same }) => (
            <span key={text ?? 'new'}>
              {text === null && <span>{same.length === 1 ? 'New alert' : 'New alerts'}</span>}
              {same.map(({ row: r, reason }) => (
                <button key={r.cik} onClick={() => setPick(r.cik)} title={reason ? readable(reason.text) : undefined} {...menuOf(r)}>
                  <b>{r.ticker}</b>
                  {same.length === 1 && text && ` ${text}`}
                </button>
              ))}
              {same.length > 1 && text && <span>{text}</span>}
            </span>
          ))}
          {looks.length > 6 && <button onClick={() => setKey('look')}>and {looks.length - 6} more</button>}
        </div>
      )}
      {looks.length === 0 && rows.length > 0 && <p className="wline calm">Nothing here needs a look today.</p>}

      <div className={`wsplit${right ? '' : ' solo'}`}>
        <div className="wleft">
          {head}
          {page.rows.length === 0 ? (
            <section className="wfirst">
              <h4>Start a watchlist</h4>
              <p>Type tickers in the box above (MU, AMD…) to follow their price against each report’s low, base and high, and hear when one crosses a line. Companies with no report yet can be watched too.</p>
              <p className="fine">{ADVICE_SHORT}</p>
            </section>
          ) : (
            <>
              {list}
              <UpDown name={name} rows={rows} asOf={page.as_of} picked={compareOn ? null : row?.cik ?? null} onPick={setPick} onKeyDown={onListKey} menuOf={menuOf} />
            </>
          )}
        </div>
        {right}
      </div>
    </div>
  )
}

// A question before something is started, on a line of its own where it was asked. With nothing to
// say yes to it only tells why, with OK.
function Ask({ text, yes, onYes, onNo }: { text: string; yes: string | null; onYes: () => void; onNo: () => void }) {
  return (
    <div className="wline confirm wask">
      <span>{text}</span>
      {yes && (
        <button className="btn2 sm primary2" onClick={onYes}>
          {yes}
        </button>
      )}
      <button className="btn2 sm quiet" onClick={onNo}>
        {yes ? 'Cancel' : 'OK'}
      </button>
    </div>
  )
}

// ---------- the picked company ----------

interface DetailProps {
  row: WatchRow
  lists: WatchList[]
  listsOpen: boolean
  onListsOpen: (open: boolean) => void
  newFor: boolean
  onNewFor: (on: boolean) => void
  newField: ReactNode
  onToggleIn: (l: WatchList) => void
  onTakeOut: (l: WatchList) => void
  onStop: () => void
  onAlert: (change: { range?: boolean; trigger?: boolean; move?: number; age?: boolean }) => void
  // The stock menu's handlers, for the heading.
  menu?: ReturnType<StockMenu['bind']>
  onOpenReport: (reportId: string) => void
  onDig: () => void
  onQueue: () => void
  // The question before this company is queued, once asked.
  question: ReactNode
  onSaved: () => void
}

function Detail({ row, lists, listsOpen, onListsOpen, newFor, onNewFor, newField, onToggleIn, onTakeOut, onStop, onAlert, onOpenReport, onDig, onQueue, question, onSaved, menu }: DetailProps) {
  const lv = row.levels
  const [span, setSpan] = useState(252)
  const [series, setSeries] = useState<{ dates: string[]; close: number[] } | null>(null)
  const [factors, setFactors] = useState<FactorItem[] | null>(null)
  const [events, setEvents] = useState<WatchEvent[]>([])
  const [note, setNote] = useState(row.note)
  const [noteSaved, setNoteSaved] = useState<string | null>(null)
  const saveTimer = useRef<number | undefined>(undefined)
  // The note typed and not saved yet, if any.
  const unsaved = useRef<string | null>(null)
  const reportId = lv?.report_id ?? null

  useEffect(() => {
    let live = true
    setSeries(null)
    const since = new Date(Date.now() - 400 * 864e5).toISOString().slice(0, 10)
    const load = reportId
      ? window.tearsheet.getChart(reportId).then((r) => (r.ok && r.result ? { dates: r.result.dates, close: r.result.close } : null))
      : window.tearsheet.watchPrices(row.cik, since).then((r) => (r.ok && r.result ? r.result : null))
    load.then(
      (s) => live && setSeries(s ?? { dates: [], close: [] }),
      () => live && setSeries({ dates: [], close: [] })
    )
    if (reportId)
      window.tearsheet.getReportNumbers(reportId).then(
        (r) => live && setFactors(r.ok && r.result ? r.result.factors : null),
        () => live && setFactors(null)
      )
    window.tearsheet.watchEvents(row.cik, 6).then(
      (r) => live && setEvents(r.ok && r.result ? r.result : []),
      () => undefined
    )
    return () => {
      live = false
    }
  }, [row.cik, reportId, row.unseen])

  const saveNote = (text: string) => {
    window.clearTimeout(saveTimer.current)
    unsaved.current = null
    void window.tearsheet.setWatchNote(row.cik, text).then((r) => {
      if (r.ok) {
        setNoteSaved('Saved')
        onSaved()
      } else setNoteSaved('Not saved: ' + (r.error?.message ?? 'the engine didn’t answer'))
    })
  }
  // A note still waiting for its save when the company or the page changes is saved then: a
  // field that goes with its page loses no focus first, so its blur never saves it.
  const latestSave = useRef(saveNote)
  latestSave.current = saveNote
  useEffect(
    () => () => {
      window.clearTimeout(saveTimer.current)
      if (unsaved.current !== null) latestSave.current(unsaved.current)
    },
    []
  )

  const flip = flipOf(row)
  const inLists = lists.filter((l) => row.lists.includes(l.list_id))
  const day = row.price !== null && row.previous_close ? row.price / row.previous_close - 1 : null
  const share = row.price !== null && lv?.report_price != null ? row.price - lv.report_price : null
  // The move note says the move in full, so the engine's own line about it is left out; "No report
  // yet" is said below, where a report can be queued.
  const reasons = row.reasons.filter((r) => (r.kind !== 'moved' || !row.move_note) && r.text !== 'No report yet.')
  const move = (
    <>
      {row.move_note && (
        <p className={`wmove${row.reasons.some((r) => r.kind === 'moved') ? ' big' : ''}`}>
          <Spark path={row.since_path} />
          <span>{readable(row.move_note)}</span>
        </p>
      )}
      {reasons.length > 0 && (
        <ul className="reasons">
          {reasons.map((r) => (
            <li key={r.kind} className={r.kind}>
              {readable(r.text)}
            </li>
          ))}
        </ul>
      )}
    </>
  )

  return (
    <section className="wdet" aria-label={`${row.ticker}, ${row.name}`}>
      <div className="dhead" onContextMenu={menu?.onContextMenu}>
        <h3>
          {row.ticker} <span className="nm">{row.name}</span>
        </h3>
        <p>
          <Rate rating={lv?.rating} />
          {lv?.capped && (
            <span className="rate hold" title="A red flag holds the rating at Hold">
              Capped
            </span>
          )}
          <b className="mono">{row.price === null ? '—' : money.format(row.price)}</b>
          {day !== null && <span className={`mono ${moveTone(day)}`}>{movePct(day)}</span>}
          {row.price_date && (
            <span className="mut">
              {shortDate(row.price_date)} close{row.stale ? ' (old)' : ''}
            </span>
          )}
          {row.queued && <span className="rate run">{row.queued === 'writing' ? 'Being written now' : 'In the report line'}</span>}
        </p>
      </div>

      {lv ? (
        <div className="wsp">
          <div className="wsph">
            <span className="eyebrow">Since the report</span>
            <span className="mut">
              {shortDate(lv.report_date)} {lv.source === 'prediction' ? 'prediction' : 'report'} · {ageWords(lv.report_date)}
            </span>
          </div>
          <div className="wspb">
            <b className={`mono ${moveTone(row.since_report)}`}>{movePct(row.since_report)}</b>
            <span>
              <ThenNow row={row} />
              {share !== null && <small className="mono mut">{perShare(share)} a share</small>}
            </span>
          </div>
          {move}
        </div>
      ) : (
        move
      )}

      <div className="mem">
        <span className="mut">In</span>
        {inLists.length ? (
          inLists.map((l) => (
            <span className="mchip" key={l.list_id}>
              {l.name}
              <button aria-label={`Take ${row.ticker} out of ${l.name}`} onClick={() => onTakeOut(l)}>
                <Icon d={ICON.x} />
              </button>
            </span>
          ))
        ) : (
          <span className="mut">no list</span>
        )}
        <span className="relw">
          <button className="link" aria-expanded={listsOpen} onClick={() => onListsOpen(!listsOpen)}>
            <Icon d={ICON.plus} />
            Add to a list
          </button>
          {listsOpen && (
            <div className="wpop" role="dialog" aria-label={`Lists for ${row.ticker}`} onKeyDown={(e) => e.key === 'Escape' && onListsOpen(false)}>
              <span className="mh">Lists for {row.ticker}</span>
              {lists.map((l) => (
                <label key={l.list_id}>
                  <input type="checkbox" checked={row.lists.includes(l.list_id)} onChange={() => onToggleIn(l)} />
                  {l.name}
                  <em>{l.count}</em>
                </label>
              ))}
              <span className="sepl" />
              {newFor ? newField : <button onClick={() => onNewFor(true)}>New list with {row.ticker}</button>}
              <span className="sepl" />
              <button className="danger" onClick={onStop}>
                Stop watching {row.ticker}
              </button>
            </div>
          )}
        </span>
      </div>

      <div className="wsec">
        <h4>
          {lv?.bear != null ? 'Price, then the report’s 12-month range' : 'Price'}
          <span className="segc" role="group" aria-label="How far back">
            {SPANS.map(([d, label]) => (
              <button key={d} className={span === d ? 'on' : ''} aria-pressed={span === d} onClick={() => setSpan(d)}>
                {label}
              </button>
            ))}
          </span>
        </h4>
        {series === null ? (
          <p className="loading fine wchartwait">
            <Spinner />
            Loading prices…
          </p>
        ) : (
          <PriceChart row={row} dates={series.dates} close={series.close} span={span} />
        )}
      </div>

      {lv ? (
        <>
          <div className="wsec">
            <h4>
              Key numbers
              {reportId && (
                <span className="wlinks">
                  <button className="link" onClick={onDig}>
                    Dig deeper
                  </button>
                  <button className="link" onClick={() => onOpenReport(reportId)}>
                    Open report
                  </button>
                </span>
              )}
            </h4>
            <dl className="kv">
              <div>
                <dt>Base case</dt>
                <dd>
                  {lv.base === null ? '—' : money.format(lv.base)} {row.to_base !== null && <span className={moveTone(row.to_base, 0)}>{movePct(row.to_base, 0)}</span>}
                </dd>
              </div>
              <div>
                <dt>Low–high</dt>
                <dd>{lv.bear === null || lv.bull === null ? '—' : `${money.format(lv.bear)}–${money.format(lv.bull)}`}</dd>
              </div>
              <div>
                <dt>Since the report{lv.report_price !== null ? ` (${money.format(lv.report_price)})` : ''}</dt>
                <dd className={moveTone(row.since_report)}>{movePct(row.since_report)}</dd>
              </div>
              <div>
                <dt>Score · uncertainty</dt>
                <dd>
                  {lv.score_percentile ?? '—'} · {lv.uncertainty ? UNCERTAINTY[lv.uncertainty] ?? lv.uncertainty : '—'}
                </dd>
              </div>
              <div>
                <dt>Rating changes at</dt>
                <dd>{flip ? `${flip.above ? 'above' : 'below'} ${money.format(flip.price)} → ${flip.to}` : lv.rating ? 'not by price alone' : '—'}</dd>
              </div>
              <div>
                <dt>Report</dt>
                <dd>
                  {shortDate(lv.report_date)}
                  {lv.official ? ', official' : ''}
                </dd>
              </div>
              <div>
                <dt>Next official prediction</dt>
                <dd>{row.slot_open ? 'now' : row.official_from ? `from ${shortDate(row.official_from)}` : '—'}</dd>
              </div>
              <div className="wqueue">
                <button className="link" onClick={onQueue} disabled={row.queued !== null}>
                  {row.slot_open ? 'Queue an update (official)' : 'Queue an update'}
                </button>
              </div>
            </dl>
            {question}
          </div>

          <div className="wsec">
            <h4>
              Six factors
              <span className="mut">percentile among peers</span>
            </h4>
            {factors === null ? (
              <p className="fine">{reportId ? 'Not stored for this report.' : 'No report on show.'}</p>
            ) : (
              <div className="wfbars">
                {factors.map((f) => (
                  <div className="wfbar" key={f.name} title={f.readout}>
                    <span>{f.name}</span>
                    <i>
                      <s style={{ width: `${f.percentile}%` }} />
                    </i>
                    <b className="mono">{f.percentile}</b>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="wsec">
            <h4>
              <span>
                <Icon d={ICON.bell} /> Tell me when
              </span>
              <span className="mut">for {row.ticker}, in every list</span>
            </h4>
            <div className="alerts">
              <label>
                <input type="checkbox" checked={row.alerts.range} onChange={(e) => onAlert({ range: e.target.checked })} />
                <span>
                  It closes outside the low–high range
                  <small>{lv.bear !== null && lv.bull !== null ? `below ${money.format(lv.bear)} or above ${money.format(lv.bull)}` : 'no range in this report'}</small>
                </span>
              </label>
              <label>
                <input type="checkbox" checked={row.alerts.trigger} onChange={(e) => onAlert({ trigger: e.target.checked })} />
                <span>
                  It crosses the rating-change price
                  <small>{flip ? `${flip.above ? 'above' : 'below'} ${money.format(flip.price)}, holding the score and peers fixed` : 'none the price can reach'}</small>
                </span>
              </label>
              <label>
                <input type="checkbox" checked={row.alerts.move !== null && row.alerts.move > 0} onChange={(e) => onAlert({ move: e.target.checked ? 0.1 : 0 })} />
                <span>
                  It moves {Math.round((row.alerts.move ?? 0.1) * 100)}% from the report’s price
                  <small>{lv.report_price !== null ? `${money.format(lv.report_price * (1 - (row.alerts.move ?? 0.1)))} or ${money.format(lv.report_price * (1 + (row.alerts.move ?? 0.1)))}` : ''}</small>
                </span>
              </label>
              <label>
                <input type="checkbox" checked={row.alerts.age} onChange={(e) => onAlert({ age: e.target.checked })} />
                <span>
                  A new report would be an official prediction
                  <small>{row.official_from ? `from ${shortDate(row.official_from)}` : '30 days after the last one'}</small>
                </span>
              </label>
            </div>
            <p className="fine">Checked on each day’s close while Tearsheet is open; ⌘W keeps it open.</p>
          </div>
        </>
      ) : (
        <div className="wsec">
          <div className="empty">
            <b>{row.ticker} has no report yet.</b>
            <span>{row.queued ? 'It’s in the report line. Its first report will be an official prediction.' : 'Queue one to get a rating, a base case and a range. Its first report is an official prediction.'}</span>
          </div>
          {question ??
            (!row.queued && (
              <button className="btn2 sm" onClick={onQueue}>
                Queue a report
              </button>
            ))}
        </div>
      )}

      <div className="wsec">
        <h4>
          My note
          <span className="mut">{noteSaved ?? 'kept on this Mac'}</span>
        </h4>
        <textarea
          className="wnote"
          aria-label={`Note on ${row.ticker}`}
          placeholder={`Why am I watching ${row.ticker}?`}
          maxLength={10000}
          value={note}
          onChange={(e) => {
            const text = e.target.value
            setNote(text)
            setNoteSaved(null)
            unsaved.current = text
            window.clearTimeout(saveTimer.current)
            saveTimer.current = window.setTimeout(() => saveNote(text), 800)
          }}
          onBlur={() => note !== row.note && saveNote(note)}
        />
      </div>

      {events.length > 0 && (
        <div className="wsec">
          <h4>Recent alerts</h4>
          <ul className="events hair">
            {events.map((e) => (
              <li key={e.event_id}>
                <span className="mono">{shortDate(e.close_date)}</span> {readable(e.text)}
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  )
}

// A move in dollars a share: "+$65.14", "−$29.95", and "$0.00" with no sign.
function perShare(v: number): string {
  const size = money.format(Math.abs(v))
  return `${size === '$0.00' ? '' : v < 0 ? '−' : '+'}${size}`
}

// ---------- 2 to 6 ticked: the Prediction log's compare chart ----------

function Compare({ rows, order, onClear, onRemove, menuOf }: { rows: WatchRow[]; order: number[]; onClear: () => void; onRemove: (cik: number) => void; menuOf?: (r: WatchRow) => ReturnType<StockMenu['bind']> }) {
  const [range, setRange] = useState<CompareRange>('3M')
  const [prices, setPrices] = useState<{ key: string; data: PredictionPrices | null } | null>(null)
  const drawnLast = useRef<CompareSeries | null>(null)
  const picks = useMemo(
    () =>
      order
        .map((cik) => rows.find((r) => r.cik === cik))
        .filter((r): r is WatchRow => !!r)
        .map((r) => ({ cik: r.cik, ticker: r.ticker, run_at: r.levels?.report_date ?? new Date().toISOString().slice(0, 10) })),
    [rows, order]
  )
  const since = sinceFor(picks)
  const key = `${picks.map((p) => p.cik).join(',')}@${since}`
  useEffect(() => {
    let live = true
    window.tearsheet.predictionPrices(picks.map((p) => p.cik), since).then(
      (r) => live && setPrices({ key, data: r.ok && r.result ? r.result : null }),
      () => live && setPrices({ key, data: null })
    )
    return () => {
      live = false
    }
  }, [key]) // eslint-disable-line react-hooks/exhaustive-deps
  const fresh = prices?.key === key
  const series = fresh ? compareSeries(prices?.data ?? null, picks, range) : drawnLast.current
  if (fresh && series) drawnLast.current = series
  const byCik = new Map(rows.map((r) => [r.cik, r]))
  return (
    <section className="wdet" aria-label="Comparing">
      <div className="dhead">
        <span className="wback">
          <h3>Comparing {picks.length}</h3>
          <button className="btn2 sm quiet" onClick={onClear}>
            Back to one company
          </button>
        </span>
        <p className="mut">{picks.map((p) => p.ticker).join(', ')}</p>
      </div>
      <div className="logv">
        {series ? (
          <CompareChart series={series} range={range} loading={!fresh} stale={!fresh} picked={picks.length} onRange={setRange} onRemove={(key) => onRemove(Number(key))} />
        ) : (
          <p className="loading fine">
            <Spinner />
            Loading prices…
          </p>
        )}
      </div>
      <div className="wtable">
        <table className="t compact">
          <thead>
            <tr>
              <th>Company</th>
              <th>Rating</th>
              <th className="r">Since report</th>
              <th className="r">To base</th>
              <th>Range</th>
              <th className="r">Rating changes at</th>
            </tr>
          </thead>
          <tbody>
            {picks.map((p) => {
              const r = byCik.get(p.cik)!
              const flip = flipOf(r)
              return (
                <tr key={p.cik} {...menuOf?.(r)}>
                  <td className="tk">{r.ticker}</td>
                  <td>
                    <Rate rating={r.levels?.rating} />
                  </td>
                  <td className={`r mono ${moveTone(r.since_report)}`}>{movePct(r.since_report)}</td>
                  <td className={`r mono ${moveTone(r.to_base, 0)}`}>{movePct(r.to_base, 0)}</td>
                  <td>
                    <Bar row={r} />
                  </td>
                  <td className="r mono">{flip ? `${money.format(flip.price)} → ${flip.to}` : '—'}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </section>
  )
}
