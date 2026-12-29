// The look-up box (⌘K, or the sidebar's Type a ticker). It searches the bundled S&P 500 list as you type, shows up to five
// companies with their sector, rating and report, and gives the highlighted one's peer-group rule.
// Until something is typed it shows the newest reports.
// Return (on a hit for the text typed now) or a click opens the company's report, or starts a
// new one; the arrows move; Esc closes it. A right-click on a company opens the stock menu
// (stock/menu.ts), and picking one of its options closes the box.

import { useEffect, useMemo, useRef, useState } from 'react'

import type { CompanyRow, SearchHit } from '../../shared/protocol'
import { leaveMs } from '../motion'
import { freshHits, peerRule, shortDate } from '../nav'
import { ICONS } from '../shell/Sidebar'
import { menuKey, useStockMenu } from '../stock/StockMenu'

const LIMIT = 5

export interface LookUpProps {
  // The companies whose newest reports show before anything is typed (none while adding one to the line).
  recent: CompanyRow[]
  // Every company with a report, for its rating.
  rated: CompanyRow[]
  onPick: (hit: SearchHit) => void
  onClose: () => void
}

export function LookUp({ recent, rated, onPick, onClose }: LookUpProps) {
  const [query, setQuery] = useState('')
  const [found, setHits] = useState<SearchHit[]>([])
  const [searched, setSearched] = useState('')
  const [failed, setFailed] = useState<string | null>(null)
  const [at, setAt] = useState(0)
  const [leaving, setLeaving] = useState(false)
  const latest = useRef(0)
  const input = useRef<HTMLInputElement>(null)
  const stockMenu = useStockMenu()

  // Newest first, as they stood when the box opened, so a report that finishes never moves a row.
  const [newest] = useState(() =>
    [...recent]
      .filter((c) => c.report_id)
      .sort((a, b) => (b.created_at ?? '').localeCompare(a.created_at ?? ''))
      .slice(0, LIMIT)
      .map((c): SearchHit => ({ ticker: c.ticker, name: c.name, sector: c.sector, cik: c.cik, report_id: c.report_id, report_date: c.report_date }))
  )
  const typed = query.trim() !== ''
  const hits = typed ? found : newest
  const ratings = useMemo(() => new Map(rated.map((c) => [c.cik, c.rating])), [rated])

  useEffect(() => input.current?.focus(), [])

  // Only the newest answer counts, so a slow reply can't replace a newer one.
  useEffect(() => {
    const q = query.trim()
    const ask = ++latest.current
    if (!q) {
      setHits([])
      setSearched('')
      setFailed(null)
      setAt(0)
      return
    }
    void window.tearsheet.searchCompanies(q, LIMIT).then((reply) => {
      if (ask !== latest.current) return
      setHits(reply.ok && reply.result ? reply.result.slice(0, LIMIT) : [])
      setFailed(reply.ok ? null : reply.error?.message ?? 'The look-up didn’t work.')
      setSearched(q)
      setAt(0)
    })
  }, [query])

  const close = () => {
    if (leaving) return
    setLeaving(true)
    window.setTimeout(onClose, leaveMs())
  }
  const pick = (hit: SearchHit | undefined) => {
    if (!hit || leaving) return
    onPick(hit)
    close()
  }

  return (
    <>
      <div className={leaving ? 'scrim leave' : 'scrim'} onMouseDown={close} />
      <div
        className={leaving ? 'palette leave' : 'palette'}
        role="dialog"
        aria-modal="true"
        aria-label="Look up a company"
        onBlur={(e) => {
          // Should the focus ever move out of the box, it closes rather than staying open over the
          // next page (UI sweep, 15 Nov 2026). Leaving the app (no new focus) keeps it open, and so does the focus moving
          // into a company's stock menu: that menu closes the box itself once an option is picked.
          const to = e.relatedTarget
          if (!(to instanceof Node) || e.currentTarget.contains(to)) return
          if (to instanceof Element && to.closest('[role="menu"]')) return
          close()
        }}
      >
        <div className="pin">
          {ICONS.search}
          <input
            ref={input}
            type="text"
            role="combobox"
            aria-expanded={hits.length > 0}
            aria-controls="lookup-list"
            aria-activedescendant={hits.length ? `lookup-${at}` : undefined}
            aria-autocomplete="list"
            placeholder="Type a ticker or an S&amp;P 500 company"
            spellCheck={false}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'ArrowDown') {
                e.preventDefault()
                setAt((i) => Math.min(i + 1, Math.max(hits.length - 1, 0)))
              } else if (e.key === 'ArrowUp') {
                e.preventDefault()
                setAt((i) => Math.max(i - 1, 0))
              } else if (e.key === 'Enter') {
                e.preventDefault()
                // Only a hit for the text in the field now: never one left from an older query.
                pick((typed ? freshHits(query, searched, hits) : hits)[at])
              } else if (e.key === 'Escape') {
                e.preventDefault()
                close()
              } else if (menuKey(e) && hits[at]) {
                // The highlighted company's stock menu, below its row.
                e.preventDefault()
                const h = hits[at]
                const el = document.getElementById(`lookup-${at}`)
                if (el) stockMenu.openBelow({ ticker: h.ticker, cik: h.cik, name: h.name, reportId: h.report_id, reportDate: h.report_date }, el, { onPick: close })
              } else if (e.key === 'Tab') {
                // The field is the box's only stop (the hits are reached with the arrows), so Tab
                // stays here rather than walking the sidebar behind the box (UI sweep, 15 Nov 2026).
                e.preventDefault()
              }
            }}
          />
          <kbd aria-hidden="true">esc</kbd>
        </div>
        {hits.length > 0 && (
          <ul id="lookup-list" role="listbox" aria-label={typed ? 'Companies' : 'Newest reports'}>
            {hits.map((h, i) => {
              const rating = h.report_id ? ratings.get(h.cik) : null
              return (
              <li key={h.cik} id={`lookup-${i}`} role="option" aria-selected={i === at}>
                <button
                  className={i === at ? 'on' : ''}
                  tabIndex={-1}
                  onMouseEnter={() => setAt(i)}
                  onClick={() => pick(h)}
                  {...stockMenu.bind({ ticker: h.ticker, cik: h.cik, name: h.name, reportId: h.report_id, reportDate: h.report_date }, { onPick: close })}
                >
                  <b>{h.ticker}</b>
                  <span>{h.name}</span>
                  <em>{h.sector}</em>
                  {rating && <i className={`tag4 ${rating.toLowerCase()}`}>{rating}</i>}
                  <small>{h.report_id && h.report_date ? `Report ${shortDate(h.report_date)}` : 'No report yet'}</small>
                </button>
              </li>
              )
            })}
          </ul>
        )}
        {failed && <p className="none">{failed}</p>}
        {!failed && searched && hits.length === 0 && <p className="none">No S&amp;P 500 company matches “{searched}”.</p>}
        {hits.length > 0 && (
          <p className="ft">
            ↩ open or write · right-click for more
            {peerRule(hits, at) && ` · ${peerRule(hits, at)}`}
          </p>
        )}
      </div>
    </>
  )
}
