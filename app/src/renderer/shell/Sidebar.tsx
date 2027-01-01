// The sidebar (the Floating design kit, 15 Dec 2026): one flush pane of glass. From top to bottom:
// the strip that drags the window, with the hide button at its right end; New report and Type a ticker;
// Ask; "Reports" beside "Chats" (Chats.tsx), and under the one picked its list: for Reports, Search and
// the sort and filter menu, and one row per company (the one being written first, as "writing…"); Watchlist, Prediction log and Settings; what is being written, or
// why writing stopped, only while there is something to say; and the profile row (Profile.tsx).
//
// A row is its ticker, a tick for an official prediction, the last close and a rating tag. Pinned
// companies come first, then the date groups
// (reportList.ts). Each row has a "…" menu, also on right-click: the stock menu every company has
// (stock/menu.ts: open, refresh, watchlist, the log, copy, EDGAR), then Pin, Select and Delete.
// The "…" has its own slot, so nothing in a row moves as the pointer passes.
// ⌘-click or ⇧-click selects several, and the menu then refreshes or deletes them all. In the
// list, ↑ ↓ Home End move, Return opens, ⌘⌫ deletes and Esc ends a selection or the search.
// Deleting is App's (useMarks.ts): it hides at once and offers Undo. Refresh is App's too: a
// confirm (overlays/RefreshSheet.tsx), then the line.

import { useEffect, useMemo, useRef, useState, type KeyboardEvent, type MouseEvent, type ReactElement } from 'react'

import type { CompanyRow, ReportSummary } from '../../shared/protocol'
import { shortDate, type Page, type StatusLine } from '../nav'
import { useStockMenu } from '../stock/StockMenu'
import { readable } from '../watch/watch'
import { AskRow, ChatList, ListSwitch, type SideChats, type SideList } from './Chats'
import { Menu, type MenuEntry } from './Menu'
import { ProfileRow, type ProfileRowProps } from './Profile'
import { filtersOn, groupRows, loadPrefs, matches, moveText, RATINGS, savePrefs, sectorsOf, selectRange, SORT_NAMES, type ListPrefs, type SortKey } from './reportList'

// Line icons, from the Floating design kit (Lucide shapes).
const icon = (d: string) => (
  <svg viewBox="0 0 24 24" aria-hidden="true">
    <path d={d} />
  </svg>
)
export const ICONS: Record<'side' | 'plus' | 'search' | 'log' | 'watch' | 'gear' | 'filter' | 'more' | 'official', ReactElement> = {
  watch: icon('M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12zM12 9a3 3 0 1 0 0 6a3 3 0 0 0 0-6z'),
  side: icon('M4 5h16v14H4zM9.5 5v14'),
  plus: icon('M12 5v14M5 12h14'),
  search: icon('M11 4a7 7 0 1 0 0 14a7 7 0 0 0 0-14zM20 20l-3.5-3.5'),
  log: icon('M4 4h10a4 4 0 0 1 4 4v12H8a4 4 0 0 1-4-4zM18 20V8M8 8h6M8 12h6'),
  gear: icon(
    'M12 9a3 3 0 1 0 0 6a3 3 0 0 0 0-6zM19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z'
  ),
  filter: icon('M4 5h16l-6 8v5l-4 2v-7z'),
  more: (
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <circle cx="5" cy="12" r="1.7" />
      <circle cx="12" cy="12" r="1.7" />
      <circle cx="19" cy="12" r="1.7" />
    </svg>
  ),
  official: (
    <svg className="off4" viewBox="0 0 24 24" role="img" aria-label="Official prediction">
      <path d="M5 12.5l4.5 4.5L19 7.5" />
    </svg>
  )
}

export const money = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' })

// The button at the right end of the sidebar's top strip, level with the window buttons; beside them
// while the sidebar is hidden, so the sidebar can come back. It sits on strips that drag the window, so App puts it
// after them in the page: there, the later of two overlapping drag areas wins, not z-index.
export function SidebarButton({ shown, onClick }: { shown: boolean; onClick: () => void }) {
  return (
    <button className="sbt" aria-label={shown ? 'Hide the sidebar' : 'Show the sidebar'} aria-expanded={shown} title="Show or hide the sidebar (⌃⌘S)" onClick={onClick}>
      {ICONS.side}
    </button>
  )
}

const statusText = (status: StatusLine) => (
  <>
    <i />
    <span>{status.text}</span>
    {status.sub && <small>{status.sub}</small>}
  </>
)

// The report being written, at the top of the list as "writing…". `on` while the home page
// shows its run view; `waiting`, how many more are in the line after it.
export interface WritingRow {
  ticker: string
  on: boolean
  waiting?: number
}

export interface SidebarProps {
  page: Page
  companies: CompanyRow[]
  openReport: string | null
  writing: WritingRow | null
  // What is being written, or why writing stopped; null with nothing to say.
  status: StatusLine | null
  // The profile row at the foot (Profile.tsx).
  profile: ProfileRowProps
  // The Hidden group's reports, while the filter menu shows it; null until they have loaded.
  hidden: ReportSummary[] | null
  onNew: () => void
  onWriting: () => void
  onLookUp: () => void
  onCompany: (row: CompanyRow) => void
  onPage: (page: 'log' | 'watch' | 'settings') => void
  // Companies on the watchlist that need a look (engine watch_counts), for the Watchlist row's
  // badge; 0 or undefined shows none.
  watchCount?: number
  onDelete: (rows: CompanyRow[]) => void
  // Refresh: write these companies' reports again, after a confirm (refresh.ts).
  onRefresh: (rows: CompanyRow[]) => void
  onPin: (row: CompanyRow, pinned: boolean) => void
  onShowHidden: (on: boolean) => void
  onOpenHidden: (report: ReportSummary) => void
  onBringBack: (report: ReportSummary) => void
  onDeleteHidden: (report: ReportSummary) => void
  // Which list shows, Reports or Chats, and the chats (Chats.tsx). Ask starts a new chat.
  list: SideList
  onList: (list: SideList) => void
  chats: SideChats
  onAsk: () => void
  // The companies in the order the list shows them, for ⌘[ and ⌘].
  onOrder?: (rows: CompanyRow[]) => void
}

// `shared`: the stock menu (StockMenu.tsx) draws it; the sidebar only marks the row.
type Opened = { key: string; at: { left: number; top: number }; shared?: boolean }

const cikKey = (cik: number) => `c:${cik}`
// The row being written names its company by ticker once the engine has found it.
const isTicker = (text: string) => /^[A-Z][A-Z0-9.-]{0,9}$/.test(text)
const hiddenKey = (id: string) => `h:${id}`

export function Sidebar(props: SidebarProps) {
  const { page, companies, openReport, writing, status, hidden, onNew, onWriting, onLookUp, onCompany, onPage, onDelete, onRefresh, onPin, onOpenHidden, onBringBack, onDeleteHidden, watchCount } = props
  const { list: which, onList, chats, onAsk } = props
  const row = (on: boolean) => (on ? 'row4 on' : 'row4')
  // Dig deeper belongs to its company's report.
  const onReport = page === 'report' || page === 'dig'
  const newOn = page === 'home' && !writing?.on

  const [prefs, setPrefsState] = useState<ListPrefs>(loadPrefs)
  const [query, setQuery] = useState('')
  const [searching, setSearching] = useState(false)
  // The chats' own search (Chats.tsx): null while closed. Changing lists closes it.
  const [chatSearch, setChatSearch] = useState<string | null>(null)
  useEffect(() => setChatSearch(null), [which])
  const [selected, setSelected] = useState<number[]>([])
  const [anchor, setAnchor] = useState<number | null>(null)
  const [menu, setMenu] = useState<Opened | null>(null)
  const stockMenu = useStockMenu()
  const [focusKey, setFocusKey] = useState<string | null>(null)
  const rows = useRef(new Map<string, HTMLButtonElement>())
  const searchField = useRef<HTMLInputElement>(null)
  const list = useRef<HTMLDivElement>(null)
  // A row to put the cursor on once the list has redrawn (after a delete).
  const refocus = useRef<string | null>(null)

  const setPrefs = (next: ListPrefs) => {
    setPrefsState(next)
    savePrefs(next)
    setSelected([])
  }

  // App loads the Hidden group while it is on.
  const showHidden = useRef(props.onShowHidden)
  showHidden.current = props.onShowHidden
  useEffect(() => showHidden.current(prefs.showHidden), [prefs.showHidden])

  // One row per company: while its report is written, the company's own row gives way to it.
  const listed = useMemo(() => (writing ? companies.filter((c) => c.ticker !== writing.ticker) : companies), [companies, writing])
  const groups = useMemo(() => groupRows(listed, prefs, query), [listed, prefs, query])
  const visible = useMemo(() => groups.flatMap((g) => g.rows), [groups])
  const hiddenRows = prefs.showHidden ? (hidden ?? []).filter((r) => matches(r, query)) : []
  const order = [...(writing ? ['w'] : []), ...visible.map((c) => cikKey(c.cik)), ...hiddenRows.map((r) => hiddenKey(r.report_id))]
  const openKey = visible.find((c) => onReport && c.report_id === openReport)
  const tabKey = focusKey && order.includes(focusKey) ? focusKey : openKey ? cikKey(openKey.cik) : order[0]

  const selectedRows = visible.filter((c) => selected.includes(c.cik))
  const selecting = selectedRows.length > 0
  const filters = filtersOn(prefs)

  const orderOut = useRef(props.onOrder)
  orderOut.current = props.onOrder
  useEffect(() => orderOut.current?.(visible), [visible])

  useEffect(() => {
    if (searching) searchField.current?.focus()
  }, [searching])

  useEffect(() => {
    const key = refocus.current
    if (!key) return
    refocus.current = null
    rows.current.get(order.includes(key) ? key : order[order.length - 1])?.focus()
  })

  const focusRow = (key: string | undefined) => {
    if (!key) return
    setFocusKey(key)
    rows.current.get(key)?.focus()
  }
  const keep = (key: string) => (el: HTMLButtonElement | null) => {
    if (el) rows.current.set(key, el)
    else rows.current.delete(key)
  }

  const clearSelection = () => {
    setSelected([])
    setAnchor(null)
  }
  const closeSearch = () => {
    setQuery('')
    setSearching(false)
  }

  // Delete rows, and put the cursor on the row after them.
  const remove = (gone: CompanyRow[]) => {
    if (gone.length === 0) return
    const keys = gone.map((c) => cikKey(c.cik))
    const first = Math.min(...keys.map((k) => order.indexOf(k)).filter((i) => i >= 0))
    const next = order.filter((k) => !keys.includes(k))[Math.max(0, first)] ?? null
    const inList = list.current?.contains(document.activeElement) ?? false
    if (next && (inList || (focusKey !== null && keys.includes(focusKey)))) {
      refocus.current = next
      setFocusKey(next)
    }
    clearSelection()
    onDelete(gone)
  }

  const clickCompany = (e: MouseEvent, c: CompanyRow) => {
    setFocusKey(cikKey(c.cik))
    if (e.shiftKey) {
      const from = anchor ?? openKey?.cik ?? null
      setSelected(
        selectRange(
          visible.map((r) => r.cik),
          from,
          c.cik
        )
      )
      if (anchor === null) setAnchor(from ?? c.cik)
      return
    }
    if (e.metaKey || selecting) {
      setSelected((s) => (s.includes(c.cik) ? s.filter((x) => x !== c.cik) : [...s, c.cik]))
      setAnchor(c.cik)
      return
    }
    onCompany(c)
  }

  const openMenu = (key: string, at: { left: number; top: number }) => {
    setFocusKey(key)
    const company = visible.find((c) => cikKey(c.cik) === key)
    const report = hiddenRows.find((r) => hiddenKey(r.report_id) === key)
    const several = company && selectedRows.length > 1 && selected.includes(company.cik)
    const onClose = () => setMenu((m) => (m?.key === key ? null : m))
    if (company && !several) {
      setMenu({ key, at, shared: true })
      stockMenu.open({ ticker: company.ticker, cik: company.cik, name: company.name }, at, { more: companyMore(company), onClose })
    } else if (report?.ticker) {
      setMenu({ key, at, shared: true })
      stockMenu.open({ ticker: report.ticker, cik: report.cik, name: report.name, reportId: report.report_id }, at, { more: hiddenMore(report), onClose })
    } else setMenu({ key, at })
  }
  const menuBelow = (key: string, el: Element) => {
    const r = el.getBoundingClientRect()
    openMenu(key, { left: r.left, top: r.bottom + 4 })
  }

  // Several selected: the menu is for them all.
  const selectedEntries = (): MenuEntry[] => [
    {
      kind: 'item',
      label: `Refresh ${selectedRows.length} selected…`,
      onSelect: () => {
        onRefresh(selectedRows)
        clearSelection()
      }
    },
    { kind: 'separator' },
    { kind: 'item', label: `Delete ${selectedRows.length} selected`, shortcut: '⌘⌫', danger: true, onSelect: () => remove(selectedRows) },
    { kind: 'item', label: 'Cancel selection', onSelect: clearSelection }
  ]

  // The sidebar's own options, after the stock menu's.
  const companyMore = (c: CompanyRow): MenuEntry[] => [
    { kind: 'item', label: c.pinned ? 'Unpin' : 'Pin to top', onSelect: () => onPin(c, !c.pinned) },
    {
      kind: 'item',
      label: 'Select',
      onSelect: () => {
        setSelected([c.cik])
        setAnchor(c.cik)
      }
    },
    { kind: 'separator' },
    { kind: 'item', label: c.reports > 1 ? `Delete all ${c.reports} reports` : 'Delete report', shortcut: '⌘⌫', danger: true, onSelect: () => remove([c]) }
  ]

  const hiddenMore = (r: ReportSummary): MenuEntry[] => [
    { kind: 'item', label: 'Bring back', onSelect: () => onBringBack(r) },
    ...(r.kept_because === null ? ([{ kind: 'separator' }, { kind: 'item', label: 'Delete report', danger: true, onSelect: () => onDeleteHidden(r) }] as MenuEntry[]) : [])
  ]

  // A hidden report with no ticker has only the sidebar's options.
  const hiddenEntries = (r: ReportSummary): MenuEntry[] => [{ kind: 'item', label: 'Open', onSelect: () => onOpenHidden(r) }, ...hiddenMore(r)]

  const sectors = sectorsOf(listed)
  const sortEntries = (): MenuEntry[] => [
    { kind: 'heading', label: 'Sort' },
    ...(Object.keys(SORT_NAMES) as SortKey[]).map((sort): MenuEntry => ({ kind: 'check', radio: true, label: SORT_NAMES[sort], checked: prefs.sort === sort, onSelect: () => setPrefs({ ...prefs, sort }) })),
    { kind: 'separator' },
    { kind: 'heading', label: 'Show' },
    ...RATINGS.map(
      (rating): MenuEntry => ({
        kind: 'check',
        label: rating,
        checked: !prefs.hideRatings.includes(rating),
        onSelect: () => setPrefs({ ...prefs, hideRatings: prefs.hideRatings.includes(rating) ? prefs.hideRatings.filter((x) => x !== rating) : [...prefs.hideRatings, rating] })
      })
    ),
    { kind: 'check', label: 'Only official predictions', checked: prefs.officialOnly, onSelect: () => setPrefs({ ...prefs, officialOnly: !prefs.officialOnly }) },
    ...(sectors.length > 1 || prefs.sector
      ? ([
          { kind: 'heading', label: 'Sector' },
          { kind: 'check', radio: true, label: 'Every sector', checked: prefs.sector === null, onSelect: () => setPrefs({ ...prefs, sector: null }) },
          ...sectors.map((sector): MenuEntry => ({ kind: 'check', radio: true, label: sector, checked: prefs.sector === sector, onSelect: () => setPrefs({ ...prefs, sector }) }))
        ] as MenuEntry[])
      : []),
    { kind: 'separator' },
    { kind: 'check', label: 'Hidden reports', checked: prefs.showHidden, onSelect: () => setPrefs({ ...prefs, showHidden: !prefs.showHidden }) },
    ...(filters > 0 ? ([{ kind: 'item', label: 'Clear filters', onSelect: () => setPrefs({ ...prefs, hideRatings: [], officialOnly: false, sector: null }) }] as MenuEntry[]) : [])
  ]

  const onListKey = (e: KeyboardEvent<HTMLDivElement>) => {
    const key = (e.target as HTMLElement).dataset.key
    if (!key) return
    const i = order.indexOf(key)
    const company = visible.find((c) => cikKey(c.cik) === key)
    const report = hiddenRows.find((r) => hiddenKey(r.report_id) === key)
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      focusRow(order[Math.min(order.length - 1, i + 1)])
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      if (i === 0 && searching) searchField.current?.focus()
      else focusRow(order[Math.max(0, i - 1)])
    } else if (e.key === 'Home') {
      e.preventDefault()
      focusRow(order[0])
    } else if (e.key === 'End') {
      e.preventDefault()
      focusRow(order[order.length - 1])
    } else if ((e.key === 'Backspace' && e.metaKey) || e.key === 'Delete') {
      e.preventDefault()
      if (company) remove(selecting && selected.includes(company.cik) ? selectedRows : [company])
      else if (report && report.kept_because === null) onDeleteHidden(report)
    } else if (e.key === 'Escape' && (selecting || searching)) {
      e.preventDefault()
      e.stopPropagation()
      if (selecting) clearSelection()
      else closeSearch()
    } else if (e.key === 'a' && e.metaKey && company) {
      e.preventDefault()
      setSelected(visible.map((c) => c.cik))
    } else if ((e.key === 'ContextMenu' || (e.key === 'F10' && e.shiftKey)) && (company || report)) {
      e.preventDefault()
      menuBelow(key, e.target as Element)
    }
  }

  const companyRow = (c: CompanyRow) => {
    const key = cikKey(c.cik)
    const on = onReport && c.report_id === openReport
    const picked = selected.includes(c.cik)
    const shown = menu?.key === key
    const figure = prefs.sort === 'move' ? moveText(c.since_report) : c.price === null ? null : money.format(c.price)
    return (
      <div role="listitem" key={key} className={['ri4', picked ? 'sel' : '', shown ? 'menu' : ''].filter(Boolean).join(' ')}>
        <button
          ref={keep(key)}
          data-key={key}
          tabIndex={key === tabKey ? 0 : -1}
          className={row(on)}
          aria-current={on ? 'page' : undefined}
          aria-pressed={selecting ? picked : undefined}
          title={c.move_note ? `${c.name}\n${readable(c.move_note)}` : c.name}
          onClick={(e) => clickCompany(e, c)}
          onFocus={() => setFocusKey(key)}
          onContextMenu={(e) => {
            e.preventDefault()
            openMenu(key, { left: e.clientX, top: e.clientY })
          }}
        >
          {selecting && <i className="ck4" aria-hidden="true" />}
          {/* The spaces keep the row's parts apart when it is read aloud; a flex row draws none. */}
          <b>{c.ticker}</b> {c.official && ICONS.official} {figure && <span className="px">{figure}</span>}{' '}
          {c.rating && <span className={`tag4 ${c.rating.toLowerCase()}`}>{c.rating}</span>}
        </button>
        <button className="more4" tabIndex={-1} aria-label={`Options for ${c.ticker}`} aria-haspopup="menu" aria-expanded={shown} onClick={(e) => menuBelow(key, e.currentTarget)}>
          {ICONS.more}
        </button>
      </div>
    )
  }

  const hiddenRow = (r: ReportSummary) => {
    const key = hiddenKey(r.report_id)
    const on = onReport && r.report_id === openReport
    const shown = menu?.key === key
    return (
      <div role="listitem" key={key} className={shown ? 'ri4 hid4 menu' : 'ri4 hid4'}>
        <button
          ref={keep(key)}
          data-key={key}
          tabIndex={key === tabKey ? 0 : -1}
          className={row(on)}
          aria-current={on ? 'page' : undefined}
          title={r.name ?? undefined}
          onClick={() => onOpenHidden(r)}
          onFocus={() => setFocusKey(key)}
          onContextMenu={(e) => {
            e.preventDefault()
            openMenu(key, { left: e.clientX, top: e.clientY })
          }}
        >
          <b>{r.ticker ?? '—'}</b> {r.kept_because === 'official' && ICONS.official} <span className="px">{shortDate(r.created_at)}</span>{' '}
          {r.rating && <span className={`tag4 ${r.rating.toLowerCase()}`}>{r.rating}</span>}
        </button>
        <button className="more4" tabIndex={-1} aria-label={`Options for the hidden ${r.ticker ?? ''} report`} aria-haspopup="menu" aria-expanded={shown} onClick={(e) => menuBelow(key, e.currentTarget)}>
          {ICONS.more}
        </button>
      </div>
    )
  }

  const menuCompany = menu ? visible.find((c) => cikKey(c.cik) === menu.key) : undefined
  const menuHidden = menu ? hiddenRows.find((r) => hiddenKey(r.report_id) === menu.key) : undefined
  const sortShown = menu?.key === 'sort'

  // Search, Reports / Chats, and the filter. One row for both lists, so the switch can slide and
  // keep the cursor, with a place held for each button so the switch stays in the middle.
  const onChats = which === 'chats'
  const searchOpen = onChats ? chatSearch !== null : searching
  const searchName = onChats ? 'Search your chats' : 'Search your reports'
  const heading = (
    <div className="hd4">
      {(!onChats || chats.chats.length > 0) && (
        <button
          className={searchOpen ? 'ib4 on' : 'ib4'}
          aria-label={searchName}
          aria-pressed={searchOpen}
          title={searchName}
          // A press never takes the cursor out of an empty search, which would close it first.
          onMouseDown={(e) => e.preventDefault()}
          onClick={() => {
            if (onChats) setChatSearch(searchOpen ? null : '')
            else if (searchOpen) closeSearch()
            else setSearching(true)
          }}
        >
          {ICONS.search}
        </button>
      )}
      <ListSwitch
        list={which}
        onList={(l) => {
          clearSelection()
          onList(l)
        }}
      />
      {!onChats && (
        <button
          className={filters > 0 || prefs.showHidden || prefs.sort !== 'newest' ? 'ib4 on' : 'ib4'}
          aria-label={filters > 0 ? `Sort and filter (${filters === 1 ? 'a filter' : `${filters} filters`} on)` : 'Sort and filter'}
          aria-haspopup="menu"
          aria-expanded={sortShown}
          title="Sort and filter"
          onClick={(e) => menuBelow('sort', e.currentTarget)}
        >
          {ICONS.filter}
          {filters > 0 && <i className="dot4" />}
        </button>
      )}
    </div>
  )
  const reports = (
    <>
      {searching && (
        <label className="find4">
          {ICONS.search}
          <input
            ref={searchField}
            value={query}
            placeholder="Search your reports"
            aria-label="Search your reports"
            spellCheck={false}
            onChange={(e) => {
              setQuery(e.target.value)
              setSelected([])
            }}
            onKeyDown={(e) => {
              if (e.key === 'Escape') {
                e.preventDefault()
                e.stopPropagation()
                closeSearch()
              } else if (e.key === 'ArrowDown') {
                e.preventDefault()
                focusRow(order.find((k) => k !== 'w'))
              } else if (e.key === 'Enter' && visible[0]) {
                e.preventDefault()
                onCompany(visible[0])
              }
            }}
            onBlur={() => {
              if (!query) setSearching(false)
            }}
          />
          {query && (
            // Clears the words and keeps the search open, with the cursor in it (a press here
            // never takes the cursor out of the field first).
            <button
              className="x4"
              aria-label="Clear the search"
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => {
                setQuery('')
                searchField.current?.focus()
              }}
            >
              <svg viewBox="0 0 24 24" aria-hidden="true">
                <path d="M6 6l12 12M18 6L6 18" />
              </svg>
            </button>
          )}
        </label>
      )}
      <div className="list4" ref={list} onKeyDown={onListKey}>
        {writing && (
          <div role="list" aria-labelledby="side-reports">
            <div role="listitem">
              <button
                ref={keep('w')}
                data-key="w"
                tabIndex={tabKey === 'w' ? 0 : -1}
                className={row(writing.on)}
                aria-current={writing.on ? 'page' : undefined}
                onClick={onWriting}
                onFocus={() => setFocusKey('w')}
                {...(isTicker(writing.ticker) ? stockMenu.bind({ ticker: writing.ticker }) : {})}
              >
                <b>{writing.ticker}</b>
                <span className="px">{writing.waiting ? `writing… · ${writing.waiting} waiting` : 'writing…'}</span>
              </button>
            </div>
          </div>
        )}
        {!writing && companies.length === 0 && <div className="empty4">Your reports will show here.</div>}
        {companies.length > 0 && visible.length === 0 && (
          <div className="empty4">
            {query.trim() && filters === 0 ? (
              <>No reports match “{query.trim()}”.</>
            ) : (
              <>
                {query.trim() ? <>No reports match “{query.trim()}” with these filters.</> : 'No reports match these filters.'}{' '}
                <button className="link4" onClick={() => setPrefs({ ...prefs, hideRatings: [], officialOnly: false, sector: null })}>
                  Clear filters
                </button>
              </>
            )}
          </div>
        )}
        {groups.map((g) => (
          <div key={g.key} className="grp4">
            {g.label && (
              <div className="gl4" id={`side-g-${g.key}`}>
                {g.label}
              </div>
            )}
            <div role="list" aria-labelledby={g.label ? `side-g-${g.key}` : 'side-reports'}>
              {g.rows.map(companyRow)}
            </div>
          </div>
        ))}
        {prefs.showHidden && (
          <div className="grp4">
            <div className="gl4" id="side-g-hidden">
              Hidden
            </div>
            {hidden !== null && hiddenRows.length === 0 && <div className="empty4">{query.trim() ? 'No hidden reports match.' : 'No hidden reports.'}</div>}
            <div role="list" aria-labelledby="side-g-hidden">
              {hiddenRows.map(hiddenRow)}
            </div>
          </div>
        )}
      </div>
      {selecting && (
        <div className="selbar4" role="toolbar" aria-label="Selected reports">
          <span>{selectedRows.length} selected</span>
          <button className="danger" onClick={() => remove(selectedRows)}>
            Delete
          </button>
          <button onClick={clearSelection}>Cancel</button>
        </div>
      )}
    </>
  )

  return (
    <aside className="side4" aria-label="Sidebar">
      {/* The strip beside the window buttons drags the window, as the toolbar does. */}
      <div className="sidedrag" />
      <div className="in">
        <div className="nav4">
          <button className={row(newOn)} aria-current={newOn ? 'page' : undefined} onClick={onNew}>
            {ICONS.plus}New report<kbd>⌘N</kbd>
          </button>
          <button className="row4" onClick={onLookUp}>
            {ICONS.search}Type a ticker<kbd>⌘K</kbd>
          </button>
          <AskRow current={page === 'ask' && onChats && chats.openId === null} answering={which === 'reports' && chats.answering !== null} onClick={onAsk} />
        </div>
        {heading}
        {onChats ? <ChatList search={chatSearch} onSearch={setChatSearch} {...chats} openId={page === 'ask' ? chats.openId : null} /> : reports}
        <div className="foot4">
          <button className={row(page === 'watch')} aria-current={page === 'watch' ? 'page' : undefined} onClick={() => onPage('watch')}>
            {ICONS.watch}Watchlist
            {watchCount ? (
              <span className="cnt4" aria-label={`${watchCount} need a look`}>
                {watchCount}
              </span>
            ) : (
              <kbd>⌘J</kbd>
            )}
          </button>
          <button className={row(page === 'log')} aria-current={page === 'log' ? 'page' : undefined} onClick={() => onPage('log')}>
            {ICONS.log}Prediction log<kbd>⌘L</kbd>
          </button>
          <button className={row(page === 'settings')} aria-current={page === 'settings' ? 'page' : undefined} onClick={() => onPage('settings')}>
            {ICONS.gear}Settings<kbd>⌘,</kbd>
          </button>
        </div>
        {/* Always in the page, so a screen reader hears the line come and change. */}
        <div role="status">
          {status &&
            (status.tone === 'stop' || !status.home ? (
              <div className={`status4 ${status.tone}`}>{statusText(status)}</div>
            ) : (
              <button className={`status4 ${status.tone}`} onClick={onWriting}>
                {statusText(status)}
              </button>
            ))}
        </div>
        <ProfileRow {...props.profile} />
      </div>
      {menu && !menu.shared && menuCompany && <Menu label={`${selectedRows.length} selected reports`} at={menu.at} entries={selectedEntries()} onClose={() => setMenu(null)} />}
      {menu && !menu.shared && menuHidden && <Menu label="Hidden report" at={menu.at} entries={hiddenEntries(menuHidden)} onClose={() => setMenu(null)} />}
      {sortShown && <Menu label="Sort and filter" at={menu.at} entries={sortEntries()} onClose={() => setMenu(null)} />}
    </aside>
  )
}
