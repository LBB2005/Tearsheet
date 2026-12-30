// The sidebar's chats (Ask): the Reports / Chats switch over the list, the Ask row, and the list of
// chats that takes the reports' place while Chats is picked. A chat's row is a report's row, with
// its title in place of the ticker: the same height, hover, raised look and "…" menu (also on
// right-click), and the same keys: ↑ ↓ Home End move, Return opens, ⌘⌫ deletes, ⇧F10 opens the menu.

import { useEffect, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from 'react'

import type { ChatRow } from '../../shared/protocol'
import { Menu, type MenuEntry } from './Menu'
import { dateGroup } from './reportList'
import { ICONS } from './Sidebar'

export type SideList = 'reports' | 'chats'

export interface SideChats {
  chats: ChatRow[]
  // The chat on show, while the Ask page is.
  openId: string | null
  // The chat being answered; `new` for a question whose chat is still being made.
  answering: string | null
  onOpen: (id: string) => void
  onRename: (id: string, title: string) => void
  onPin: (id: string, pinned: boolean) => void
  onDelete: (id: string) => void
}

const AskIcon = (
  <svg viewBox="0 0 24 24" aria-hidden="true">
    <path d="M21 12a8 8 0 0 1-8 8H4l2-3.2A8 8 0 1 1 21 12z" />
  </svg>
)

// The row that starts a new chat. While the list shows reports it also stands for the chat on
// show and the answer under way, which have no row of their own there.
export function AskRow({ on, answering, onClick }: { on: boolean; answering: boolean; onClick: () => void }) {
  return (
    <button className={on ? 'row4 on' : 'row4'} aria-current={on ? 'page' : undefined} onClick={onClick}>
      {AskIcon}Ask{answering ? <span className="px">answering…</span> : <kbd>⌘E</kbd>}
    </button>
  )
}

export function ListSwitch({ list, onList }: { list: SideList; onList: (list: SideList) => void }) {
  return (
    <span className="pick4" role="group" aria-label="What the list shows">
      {(['reports', 'chats'] as const).map((l) => (
        <button key={l} id={`side-${l}`} aria-pressed={list === l} onClick={() => onList(l)}>
          {l === 'reports' ? 'Reports' : 'Chats'}
        </button>
      ))}
    </span>
  )
}

interface Group {
  label: string
  rows: ChatRow[]
}

// Pinned first, then by the day each was last used, as the reports are grouped.
export function groupChats(chats: ChatRow[], query: string, now: Date = new Date()): Group[] {
  const q = query.trim().toLowerCase()
  const kept = chats.filter((c) => c.title.toLowerCase().includes(q)).sort((a, b) => Number(b.pinned) - Number(a.pinned) || b.updated_at.localeCompare(a.updated_at))
  const groups: Group[] = []
  for (const c of kept) {
    const label = c.pinned ? 'Pinned' : dateGroup(c.updated_at, now)
    const last = groups.at(-1)
    if (last?.label === label) last.rows.push(c)
    else groups.push({ label, rows: [c] })
  }
  return groups
}

export function ChatList({ heading, chats, openId, answering, onOpen, onRename, onPin, onDelete }: SideChats & { heading: ReactNode }) {
  const [query, setQuery] = useState('')
  const [searching, setSearching] = useState(false)
  const [menu, setMenu] = useState<{ id: string; at: { left: number; top: number } } | null>(null)
  const [naming, setNaming] = useState<string | null>(null)
  const [focusId, setFocusId] = useState<string | null>(null)
  const rows = useRef(new Map<string, HTMLButtonElement>())
  const field = useRef<HTMLInputElement>(null)
  // A row to put the cursor on once the list has redrawn (after a delete or a rename).
  const refocus = useRef<string | null>(null)

  const groups = useMemo(() => groupChats(chats, query), [chats, query])
  const order = groups.flatMap((g) => g.rows.map((c) => c.chat_id))
  const tabId = focusId && order.includes(focusId) ? focusId : openId && order.includes(openId) ? openId : order[0]
  const menuChat = menu ? chats.find((c) => c.chat_id === menu.id) : undefined

  useEffect(() => {
    if (searching) field.current?.focus()
  }, [searching])
  useEffect(() => {
    const id = refocus.current
    if (!id || naming) return
    refocus.current = null
    rows.current.get(id)?.focus()
  })

  const closeSearch = () => {
    setQuery('')
    setSearching(false)
  }
  const focusRow = (id: string | undefined) => {
    if (!id) return
    setFocusId(id)
    rows.current.get(id)?.focus()
  }
  const remove = (id: string) => {
    const i = order.indexOf(id)
    refocus.current = order[i + 1] ?? order[i - 1] ?? null
    setFocusId(refocus.current)
    onDelete(id)
  }
  const menuBelow = (id: string, el: Element) => {
    const r = el.getBoundingClientRect()
    setFocusId(id)
    setMenu({ id, at: { left: r.left, top: r.bottom + 4 } })
  }
  const entries = (c: ChatRow): MenuEntry[] => [
    { kind: 'item', label: 'Rename', onSelect: () => setNaming(c.chat_id) },
    { kind: 'item', label: c.pinned ? 'Unpin' : 'Pin to top', onSelect: () => onPin(c.chat_id, !c.pinned) },
    { kind: 'separator' },
    { kind: 'item', label: 'Delete chat', shortcut: '⌘⌫', danger: true, onSelect: () => remove(c.chat_id) }
  ]

  const onKey = (e: KeyboardEvent<HTMLDivElement>) => {
    const id = (e.target as HTMLElement).dataset.chat
    if (!id) return
    const i = order.indexOf(id)
    if (e.key === 'ArrowUp' && i === 0 && searching) {
      e.preventDefault()
      field.current?.focus()
      return
    }
    const to = { ArrowDown: Math.min(order.length - 1, i + 1), ArrowUp: Math.max(0, i - 1), Home: 0, End: order.length - 1 }[e.key]
    if (to !== undefined) {
      e.preventDefault()
      focusRow(order[to])
    } else if ((e.key === 'Backspace' && e.metaKey) || e.key === 'Delete') {
      e.preventDefault()
      remove(id)
    } else if (e.key === 'Escape' && searching) {
      e.preventDefault()
      e.stopPropagation()
      closeSearch()
    } else if (e.key === 'ContextMenu' || (e.key === 'F10' && e.shiftKey)) {
      e.preventDefault()
      menuBelow(id, e.target as Element)
    }
  }

  const row = (c: ChatRow) => {
    const id = c.chat_id
    const on = id === openId
    const shown = menu?.id === id
    if (naming === id)
      return (
        <div role="listitem" key={id} className="ri4">
          <Rename
            title={c.title}
            onDone={(title, byKey) => {
              setNaming(null)
              if (byKey) refocus.current = id
              if (title && title !== c.title) onRename(id, title)
            }}
          />
        </div>
      )
    return (
      <div role="listitem" key={id} className={shown ? 'ri4 menu' : 'ri4'}>
        <button
          ref={(el) => {
            if (el) rows.current.set(id, el)
            else rows.current.delete(id)
          }}
          data-chat={id}
          tabIndex={id === tabId ? 0 : -1}
          className={on ? 'row4 on' : 'row4'}
          aria-current={on ? 'page' : undefined}
          title={c.title}
          onClick={() => onOpen(id)}
          onFocus={() => setFocusId(id)}
          onContextMenu={(e) => {
            e.preventDefault()
            setFocusId(id)
            setMenu({ id, at: { left: e.clientX, top: e.clientY } })
          }}
        >
          <span className="nm4">{c.title}</span>
          {answering === id && <span className="px">answering…</span>}
        </button>
        <button className="more4" tabIndex={-1} aria-label={`Options for ${c.title}`} aria-haspopup="menu" aria-expanded={shown} onClick={(e) => menuBelow(id, e.currentTarget)}>
          {ICONS.more}
        </button>
      </div>
    )
  }

  return (
    <>
      <div className="hd4">
        {heading}
        {chats.length > 0 && (
          <button
            className={searching ? 'ib4 on' : 'ib4'}
            aria-label="Search your chats"
            aria-pressed={searching}
            title="Search your chats"
            onMouseDown={(e) => e.preventDefault()}
            onClick={() => (searching ? closeSearch() : setSearching(true))}
          >
            {ICONS.search}
          </button>
        )}
      </div>
      {searching && (
        <label className="find4">
          {ICONS.search}
          <input
            ref={field}
            value={query}
            placeholder="Search your chats"
            aria-label="Search your chats"
            spellCheck={false}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Escape') {
                e.preventDefault()
                e.stopPropagation()
                closeSearch()
              } else if (e.key === 'ArrowDown') {
                e.preventDefault()
                focusRow(order[0])
              } else if (e.key === 'Enter' && order[0]) {
                e.preventDefault()
                onOpen(order[0])
              }
            }}
            onBlur={() => {
              if (!query) setSearching(false)
            }}
          />
          {query && (
            <button
              className="x4"
              aria-label="Clear the search"
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => {
                setQuery('')
                field.current?.focus()
              }}
            >
              <svg viewBox="0 0 24 24" aria-hidden="true">
                <path d="M6 6l12 12M18 6L6 18" />
              </svg>
            </button>
          )}
        </label>
      )}
      <div className="list4" onKeyDown={onKey}>
        {chats.length === 0 && <div className="empty4">Your chats will show here.</div>}
        {chats.length > 0 && order.length === 0 && <div className="empty4">No chats match “{query.trim()}”.</div>}
        {groups.map((g) => (
          <div key={g.label} className="grp4">
            <div className="gl4">{g.label}</div>
            <div role="list" aria-label={g.label}>
              {g.rows.map(row)}
            </div>
          </div>
        ))}
      </div>
      {menu && menuChat && <Menu label="Chat options" at={menu.at} entries={entries(menuChat)} onClose={() => setMenu(null)} />}
    </>
  )
}

// A chat's name, typed in its own row: Return or a click elsewhere keeps it, Esc leaves it as it was.
function Rename({ title, onDone }: { title: string; onDone: (title: string | null, byKey: boolean) => void }) {
  const [text, setText] = useState(title)
  const field = useRef<HTMLInputElement>(null)
  const over = useRef(false)
  useEffect(() => {
    field.current?.focus()
    field.current?.select()
  }, [])
  const end = (name: string | null, byKey: boolean) => {
    if (over.current) return
    over.current = true
    onDone(name?.trim() || null, byKey)
  }
  return (
    <span className="row4 name4">
      <input
        ref={field}
        aria-label="Chat name"
        value={text}
        maxLength={70}
        spellCheck={false}
        onChange={(e) => setText(e.target.value)}
        onBlur={() => end(text, false)}
        onKeyDown={(e) => {
          e.stopPropagation()
          if (e.nativeEvent.isComposing) return
          if (e.key === 'Enter' || e.key === 'Escape') {
            e.preventDefault()
            end(e.key === 'Enter' ? text : null, true)
          }
        }}
      />
    </span>
  )
}
