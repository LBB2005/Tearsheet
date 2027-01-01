// The big box on the New report page, and the plan that opens under it ("Unfold", the design kit's
// take 2). Companies go into the box as chips: typed and picked from the list under it, typed with
// commas, pasted as a list or a spreadsheet's column, or added as a group from "Or start from". The
// engine checks each addition (home/useCompose.ts), and once there is a chip the plan opens under
// the box: how many reports, about how long and how many AI calls, how many will be official
// predictions, what was left out and why, what becomes of companies that already have a report, and
// when to run. Nothing starts until the button or ⌘↩. ⌥1 to ⌥3 pick when to run.
//
// While a line goes, the same box opens in the run view (AddMore below) and its companies join the
// line instead, so there is no time to pick.
//
// On the New report page the box stands beside the globe (home/Globe.tsx): it says what the globe
// should show, its groups are rows that light up their companies as you point at them (Lists
// below), and a company pressed on the globe goes into the box.

import { useEffect, useId, useMemo, useRef, useState, type ClipboardEvent, type KeyboardEvent, type MouseEvent, type MutableRefObject, type ReactNode, type RefObject } from 'react'

import type { LineGroups, LineSkip, LineState, SearchHit } from '../../shared/protocol'
import { reduced } from '../motion'
import { freshHits, peerRule, shortDate } from '../nav'
import { Menu } from '../shell/Menu'
import { menuKey, useStockMenu } from '../stock/StockMenu'
import { canWriteAnyway, type Batch, type Token } from './compose'
import { Count } from './Count'
import { useLineGroups } from './Globe'
import { boxScene, listScene, membersOf, type Scene } from './globeScene'
import { HOME_ICONS as I } from './icons'
import {
  aboutLong,
  callsPerReportOf,
  checkingText,
  EXISTING_CHOICES,
  isList,
  isUpdate,
  officialCount,
  officialNote,
  officialWarning,
  pastedList,
  perReportOf,
  planCost,
  plansUpdates,
  plural,
  skipGroups,
  skipReason,
  skipTicker,
  slotClause,
  slotsOpen,
  splitQueries,
  type PlanAsk
} from './line'
import { Seg } from './Seg'
import { useCompose } from './useCompose'
import { joins, joinsText, whenChoices, whenText, type When } from './when'

const LIMIT = 5
// Chips in the box before "and N more".
const FOLD_CHIPS = 24
// Companies left out, each said with its reason, before they are counted by reason instead.
const FOLD_LEFT = 6
const FOLD_SKIPS = 8
// A line this long or longer is a big run: the plan says what it does to the prediction log in
// counts, and what happens when the plan's usage runs low.
const BIG = 10
// As long as the plan takes to open and close (home.css .unfold).
const FOLD_MS = 280

const count = (n: number) => n.toLocaleString('en-US')

// The time of day, often enough for "done about 10:56 pm" to stay right.
function useMinute(): Date {
  const [now, setNow] = useState(() => new Date())
  useEffect(() => {
    const timer = window.setInterval(() => setNow(new Date()), 20_000)
    return () => window.clearInterval(timer)
  }, [])
  return now
}

// What the box and the globe beside it tell each other.
export interface GlobeLink {
  // The groups and their companies, or null until the engine answers.
  groups: LineGroups | null
  onScene: (scene: Scene) => void
  // The row pointed at, or null.
  onLead: (row: HTMLElement | null) => void
  // Puts a company, or a group, in the box.
  add: MutableRefObject<((ask: PlanAsk) => void) | null>
}

export interface ComposerProps {
  // ⌘K on the New report page puts the cursor here.
  fieldRef?: RefObject<HTMLInputElement>
  line: LineState | null
  // A report is being written, or the line has more to come, so companies added now wait a turn.
  busy: boolean
  // One report's usual time (s), when the run view knows it better than the line does.
  perReport?: number
  // Starts one full report; gives what went wrong, or null once it has started.
  onStart?: (ticker: string) => Promise<string | null>
  // Starts the line with the companies checked, or adds them to it; `startAt` holds it until then.
  onStartLine: (batches: Batch[], startAt: string | null) => Promise<string | null>
  // The list is empty (or not) again: the page shows more under an empty box.
  onFilled?: (filled: boolean) => void
  // Under an empty box: the groups to start from, or what a new user can try (`add` puts a company
  // in the box). `null` while the page doesn't know which.
  starts: 'groups' | ((add: (ticker: string) => void) => ReactNode) | null
  // Esc in an empty box, and after its companies have joined (the run view closes it).
  onClose?: () => void
  globe?: GlobeLink
}

export function Composer({ fieldRef, line, busy, perReport, onStart, onStartLine, onFilled, starts, onClose, globe }: ComposerProps) {
  const list = useCompose(line)
  const { tokens, plan, batches, checking } = list
  const [query, setQuery] = useState('')
  const [hits, setHits] = useState<SearchHit[]>([])
  const [searched, setSearched] = useState('')
  const [lookFailed, setLookFailed] = useState<string | null>(null)
  const [sel, setSel] = useState(0)
  // The list of companies shows only while the field has the cursor.
  const [focused, setFocused] = useState(true)
  const [when, setWhen] = useState<When>('now')
  const [starting, setStarting] = useState(false)
  // ⌘↩ pressed while the one company in the box is still being checked: it starts once it is.
  const [queued, setQueued] = useState(false)
  // The group pointed at, and what went into the box last, for the globe.
  const [pointed, setPointed] = useState<Scene | null>(null)
  const [asked, setAsked] = useState<PlanAsk | null>(null)
  const own = useRef<HTMLInputElement>(null)
  const field = fieldRef ?? own
  const under = useRef<HTMLDivElement>(null)
  const stockMenu = useStockMenu()
  const now = useMinute()
  const latest = useRef(0)
  // Return pressed before the look-up answered: the text it was pressed on, so the answer for that
  // text adds its first company.
  const enterFor = useRef<string | null>(null)

  const q = query.trim()
  // The hits shown belong to what is in the field now, so Return never adds an older one.
  const current = q !== '' && searched === q
  const fresh = freshHits(query, searched, hits)
  // On screen, the last answer stays until the next one comes, so the list never blinks out and
  // in again with each letter typed.
  const shown = current ? fresh : hits
  const listOpen = q !== '' && !isList(q) && focused && (searched !== '' || lookFailed !== null)
  const filled = tokens.length > 0

  useEffect(() => onFilled?.(filled), [filled, onFilled])

  const add = (ask: PlanAsk, full = false) => {
    setQueued(false)
    setAsked(ask)
    setPointed(null)
    void list.add(ask, full)
  }
  const addTyped = (queries: string[]) => {
    if (queries.length) add({ queries })
  }

  // Searching on each keystroke. Only the newest answer counts, so a slow one can't replace it.
  useEffect(() => {
    const ask = ++latest.current
    // A Return waits for the text it was pressed on only: new text (or Esc) drops it.
    if (enterFor.current !== null && enterFor.current !== q) enterFor.current = null
    if (!q || isList(q)) {
      setHits([])
      setSearched('')
      setLookFailed(null)
      return
    }
    void window.tearsheet.searchCompanies(q, LIMIT).then((reply) => {
      if (ask !== latest.current) return
      const found = reply.ok && reply.result ? reply.result.slice(0, LIMIT) : []
      setHits(found)
      setLookFailed(reply.ok ? null : reply.error?.message || 'The look-up didn’t work.')
      setSearched(q)
      setSel(0)
      if (enterFor.current === q) {
        enterFor.current = null
        setQuery('')
        addTyped([found[0]?.ticker ?? q])
      }
    })
    // addTyped is this render's; the answer only needs it for a Return pressed on this text.
  }, [q])

  const type = (text: string) => {
    list.setWhy(null)
    setQueued(false)
    // A comma (or a semicolon) ends a company: it goes into the box as a chip.
    const end = Math.max(text.lastIndexOf(','), text.lastIndexOf(';'))
    if (end < 0) return setQuery(text)
    addTyped(splitQueries(text.slice(0, end)))
    setQuery(text.slice(end + 1).trimStart())
  }

  // A list pasted from a column, a spreadsheet or a sentence of tickers goes straight in as chips,
  // with whatever was in the field.
  const onPaste = (e: ClipboardEvent<HTMLInputElement>) => {
    const { value, selectionStart, selectionEnd } = e.currentTarget
    const text = pastedList(e.clipboardData.getData('text/plain'))
    const all = value.slice(0, selectionStart ?? value.length) + text + value.slice(selectionEnd ?? value.length)
    if (!isList(all.trim())) return
    e.preventDefault()
    setQuery('')
    addTyped(splitQueries(all))
  }

  const pick = (ticker: string) => {
    setQuery('')
    addTyped([ticker])
    field.current?.focus()
  }

  const clear = () => {
    list.clear()
    setQuery('')
    setWhen('now')
    setQueued(false)
  }

  const items = plan.items
  // What the globe shows: the matches while typing, then the companies in the box, then the group
  // pointed at. A group being checked shows as the whole group until the engine has answered.
  const scene: Scene = listOpen
    ? shown[sel]
      ? { kind: 'found', ticker: shown[sel].ticker, among: shown.map((h) => h.ticker) }
      : { kind: lookFailed ? 'rest' : 'none' }
    : filled
      ? items.length > 0
        ? boxScene(items.map((item) => item.ticker), asked?.group === 'sector' ? asked.sector : undefined, list.typed)
        : checking && asked?.group
          ? listScene(globe?.groups ?? null, asked)
          : { kind: 'rest' }
      : (pointed ?? { kind: 'rest' })
  const said = JSON.stringify(scene)
  const onScene = globe?.onScene
  useEffect(() => onScene?.(JSON.parse(said) as Scene), [said, onScene])
  const pressed = globe?.add
  useEffect(() => {
    if (!pressed) return
    pressed.current = (ask) => {
      if (starting) return
      setQuery('')
      add(ask)
      field.current?.focus()
    }
    return () => {
      pressed.current = null
    }
  })
  const each = perReportOf(plan.line, perReport)
  const cost = planCost(items, each, callsPerReportOf(plan.line), plan.line.typical, plan.line.side_by_side)
  const how = joins(line, busy)
  const choices = whenChoices(plan.line.usage_resets_at, now)
  // A reset that came while the plan was open: usage has reset, so now is the time it meant.
  const choice = choices.find((c) => c.key === when && !c.off) ?? choices[0]

  const start = async () => {
    if (starting || checking || items.length === 0) return
    setStarting(true)
    const one = how === 'fresh' && choice.at === null && items.length === 1 && !isUpdate(items[0])
    const problem = one && onStart ? await onStart(items[0].ticker) : await onStartLine(batches, how === 'fresh' ? choice.at : null)
    // Once a report starts, the run view takes this page's place; a line set for later, or a paused
    // one, leaves the page up with a note at its top, so the box starts again empty.
    setStarting(false)
    if (problem) return list.setWhy(problem)
    clear()
    onClose?.()
  }

  // ⌘↩ starts what the plan says. With a company still in the field it goes in first, and with just
  // the one, it starts as soon as it is checked; a longer list waits to be read.
  const commandReturn = () => {
    const typed = q !== '' ? splitQueries(q) : []
    if (typed.length) {
      setQuery('')
      addTyped(typed.length === 1 && fresh[sel] ? [fresh[sel].ticker] : typed)
      if (typed.length === 1 && !filled) setQueued(true)
    } else if (checking) setQueued(tokens.length === 1 && list.typed)
    else void start()
  }
  useEffect(() => {
    if (!queued || checking || tokens.some((t) => t.state === 'checking')) return
    setQueued(false)
    void start()
  }, [queued, checking, tokens])

  // The plan's keys work wherever the cursor is on the page, but not under a sheet or a menu.
  const keys = useRef<(e: globalThis.KeyboardEvent) => void>(() => undefined)
  keys.current = (e) => {
    if (e.defaultPrevented || e.ctrlKey || (e.target instanceof Element && e.target.closest('[role="dialog"], [role="menu"]'))) return
    if (e.metaKey && !e.altKey && !e.shiftKey && e.key === 'Enter') {
      if (!filled && q === '') return
      e.preventDefault()
      commandReturn()
    } else if (e.altKey && !e.metaKey && !e.shiftKey && filled && how === 'fresh') {
      const at = ['Digit1', 'Digit2', 'Digit3'].indexOf(e.code)
      if (at < 0) return
      e.preventDefault()
      if (!choices[at].off && !starting) setWhen(choices[at].key)
    }
  }
  useEffect(() => {
    const onKey = (e: globalThis.KeyboardEvent) => keys.current(e)
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  const onKey = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.metaKey || e.ctrlKey) return
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault()
      // From an empty field, down into the groups to start from.
      if (q === '' && !filled && e.key === 'ArrowDown') under.current?.querySelector<HTMLButtonElement>('.op')?.focus()
      if (shown.length) setSel((i) => (i + (e.key === 'ArrowDown' ? 1 : shown.length - 1)) % shown.length)
    } else if (e.key === 'Enter') {
      e.preventDefault()
      if (q === '') {
        // Return again writes the one company just added; a longer list waits for its button.
        if (!e.repeat && filled && list.typed && tokens.length === 1) commandReturn()
        return
      }
      if (isList(q)) {
        setQuery('')
        addTyped(splitQueries(q))
      } else if (fresh[sel]) pick(fresh[sel].ticker)
      else if (current && !lookFailed) pick(q)
      else if (!current) enterFor.current = q
    } else if (e.key === 'Escape') {
      e.preventDefault()
      enterFor.current = null
      if (query !== '') setQuery('')
      else if (filled) clear()
      else onClose?.()
    } else if (e.key === 'Backspace' && query === '' && filled && !starting) {
      // As in a Mac token field: Delete in an empty field takes the last company back out.
      e.preventDefault()
      list.remove(tokens[tokens.length - 1])
    } else if (menuKey(e) && listOpen && shown[sel]) {
      // The highlighted company's stock menu, below its row.
      e.preventDefault()
      const h = shown[sel]
      const el = document.getElementById(`home-hit-${sel}`)
      if (el) stockMenu.openBelow({ ticker: h.ticker, cik: h.cik, name: h.name, reportId: h.report_id, reportDate: h.report_date }, el)
    }
  }

  // A press on the box's own ground puts the cursor in the field.
  const onBox = (e: MouseEvent) => {
    if (e.target instanceof Element && e.target.closest('input, button, li')) return
    e.preventDefault()
    field.current?.focus()
  }

  const verb = cost.full === 0 && cost.updates > 0 ? 'Update' : 'Write'
  const reports = `${count(items.length)} ${items.length === 1 ? 'report' : 'reports'}`
  const go = how !== 'fresh' ? `Add ${count(items.length)} to the line` : choice.at ? `Schedule ${reports}` : `${verb} ${reports}`

  return (
    <div className="compose">
      <div className={filled ? 'cbox has' : 'cbox'} onMouseDown={onBox}>
        <div className="cin">
          {I.search}
          <input
            ref={field}
            autoFocus
            role="combobox"
            aria-label="Look up a company"
            aria-expanded={listOpen}
            aria-controls="home-hits"
            aria-activedescendant={listOpen && shown.length ? `home-hit-${sel}` : undefined}
            aria-autocomplete="list"
            placeholder={filled ? 'Add another' : globe ? 'Type a ticker or a company' : 'AAPL, NVDA, MSFT or a column pasted from a spreadsheet'}
            autoComplete="off"
            spellCheck={false}
            readOnly={starting}
            value={query}
            onChange={(e) => type(e.target.value)}
            onPaste={onPaste}
            onKeyDown={onKey}
            onFocus={() => setFocused(true)}
            onBlur={() => setFocused(false)}
          />
          {filled && (
            <button
              className="link4"
              disabled={starting}
              onClick={() => {
                clear()
                field.current?.focus()
              }}
            >
              Clear
            </button>
          )}
        </div>
        {filled && <Tokens tokens={tokens} locked={starting} onRemove={list.remove} />}
        {listOpen && (
          // A press on the list keeps the cursor in the field, so the list stays open for the click.
          <div className="dd" id="home-hits" role="listbox" aria-label="Companies" onMouseDown={(e) => e.preventDefault()}>
            {shown.map((h, i) => (
              <button
                key={h.cik}
                id={`home-hit-${i}`}
                role="option"
                aria-selected={i === sel}
                className={i === sel ? 'ddr on' : 'ddr'}
                tabIndex={-1}
                onMouseEnter={() => setSel(i)}
                onClick={() => pick(h.ticker)}
                {...stockMenu.bind({ ticker: h.ticker, cik: h.cik, name: h.name, reportId: h.report_id, reportDate: h.report_date })}
              >
                <b>{h.ticker}</b>
                <span>
                  {h.name}
                  {h.sector && <small>{h.sector}</small>}
                </span>
                <em>{h.report_id && h.report_date ? `Report from ${shortDate(h.report_date)}` : 'New report'}</em>
              </button>
            ))}
            {/* The company, its sector (above) and the peer-group rule, as the engine words it. */}
            {peerRule(shown, sel) && <div className="rule">{peerRule(shown, sel)}</div>}
            {shown.length > 0 && <div className="ft">{filled ? 'Return adds the company.' : 'Return adds the company, and Return again writes its report.'} The up and down arrows move. Several at once? Separate them with commas, or paste a list.</div>}
            {lookFailed && <div className="none">{lookFailed}</div>}
            {!lookFailed && shown.length === 0 && <div className="none">No S&amp;P 500 company matches “{searched}”. Tearsheet covers the S&amp;P 500 only.</div>}
          </div>
        )}
      </div>
      {list.why && (
        <p className="why" role="alert">
          {list.why}
        </p>
      )}
      {!filled && starts === 'groups' && !globe && <QuickAdd onAsk={(ask) => add(ask)} />}
      {!filled && starts === 'groups' && globe?.groups && (
        // Under the matches while they show; it keeps its place, so nothing moves when they go.
        <div ref={under} className={listOpen ? 'under' : undefined}>
          <Lists
            groups={globe.groups}
            onAsk={(ask) => {
              add(ask)
              field.current?.focus()
            }}
            onPoint={(next, row) => {
              setPointed(next)
              globe.onLead(row)
            }}
            onBack={() => field.current?.focus()}
          />
        </div>
      )}
      {!filled && typeof starts === 'function' && starts(pick)}
      <Unfold open={filled}>
        <div className="cplan" role="group" aria-label="The plan">
          {items.length > 0 ? (
            <div className={checking ? 'ptiles wait' : 'ptiles'}>
              <Tile label={cost.updates === 0 ? (items.length === 1 ? 'report' : 'reports') : cost.full === 0 ? (items.length === 1 ? 'update' : 'updates') : `reports, ${count(cost.updates)} of them ${cost.updates === 1 ? 'an update' : 'updates'}`}>
                <Count value={items.length} />
              </Tile>
              <Tile label="about">
                <span className="swap" key={aboutLong(cost.seconds)}>
                  {aboutLong(cost.seconds).replace(/^about /, '')}
                </span>
              </Tile>
              <Tile label={cost.calls === 1 ? 'AI call' : 'AI calls'}>
                <Count value={cost.calls} />
              </Tile>
            </div>
          ) : (
            !checking && <b className="nothing">None of these can be written</b>
          )}
          {checking ? (
            <p className="fine st" role="status">
              <i className="sp" aria-hidden="true" />
              {checkingText(list.progress)}
            </p>
          ) : (
            <Official plan={plan} />
          )}
          {!checking && <LeftOut skipped={plan.skipped} onAnyway={(ticker) => add({ queries: [ticker] }, true)} />}
          {list.choice && <ExistingChoice value={list.existing} disabled={checking || starting} onPick={(e) => void list.choose(e)} />}
        </div>
        <div className="crun">
          {how === 'fresh' && <WhenToRun choices={choices} value={choice.key} disabled={starting} onPick={setWhen} />}
          {how !== 'fresh' && items.length > 0 && <span className="fine">{joinsText(how, line, items.length, now)}</span>}
          <div className="cgo">
            <kbd aria-hidden="true">⌘↩</kbd>
            <button className="btn2 primary2" aria-keyshortcuts="Meta+Enter" disabled={starting || checking || items.length === 0} onClick={() => void start()}>
              {how !== 'fresh' ? I.plus : choice.at ? I.clock : I.play}
              {starting ? 'Starting…' : items.length === 0 ? 'Write the reports' : go}
            </button>
          </div>
          {how === 'fresh' && (
            <p className="fine ends">
              {items.length > 0 && whenText(choice, cost.seconds, now)} {choices.find((c) => c.off)?.off}
            </p>
          )}
        </div>
        {items.length > 0 && (
          <p className="fine">
            Keep your Mac open; Tearsheet keeps it awake until {items.length > 1 ? 'they’re' : 'it’s'} done.
            {items.length >= BIG && ' If your plan’s usage runs low, the line waits for it to reset and carries on by itself. Past 80% of your weekly usage, it asks you first.'}
          </p>
        )}
      </Unfold>
    </div>
  )
}

const Tile = ({ label, children }: { label: string; children: ReactNode }) => (
  <div>
    <span className="n">{children}</span>
    <span>{label}</span>
  </div>
)

// The plan opens by height and fades (home.css .unfold), and stays in the page until it has closed.
// Under Reduce motion it comes and goes at once.
function Unfold({ open, children }: { open: boolean; children: ReactNode }) {
  const [there, setThere] = useState(open)
  // What it last showed while open, so it doesn't empty itself as it closes.
  const last = useRef(children)
  if (open) last.current = children
  useEffect(() => {
    if (open) return setThere(true)
    const timer = window.setTimeout(() => setThere(false), reduced() ? 0 : FOLD_MS)
    return () => window.clearTimeout(timer)
  }, [open])
  if (!open && (!there || reduced())) return null
  return (
    <div className={open ? 'unfold open' : 'unfold'} aria-hidden={!open || undefined}>
      <div>{open ? children : last.current}</div>
    </div>
  )
}

// The companies in the box, each with × to take it out. A long list folds.
function Tokens({ tokens, locked, onRemove }: { tokens: Token[]; locked: boolean; onRemove: (token: Token) => void }) {
  const [all, setAll] = useState(false)
  const stockMenu = useStockMenu()
  const shown = all ? tokens : tokens.slice(0, FOLD_CHIPS)
  // A pasted list being checked is one check, so its companies can't be taken out one by one yet.
  const inPart = (part: number) => tokens.reduce((n, t) => n + (t.part === part ? 1 : 0), 0)
  return (
    <ul className="toks" aria-label="Companies to write">
      {shown.map((t) => (
        <li
          key={t.key}
          className={t.state === 'in' ? 'tok' : t.state === 'checking' ? 'tok checking' : 'tok out'}
          title={t.name}
          {...(t.state === 'in' || t.state === 'out' ? stockMenu.bind({ ticker: t.ticker, name: t.state === 'in' ? t.name : undefined }, { more: [{ kind: 'item', label: 'Take out of the list', onSelect: () => onRemove(t) }] }) : {})}
        >
          <b>{t.ticker}</b>
          <span>{t.name}</span>
          {(t.state !== 'checking' || inPart(t.part) === 1) && (
            <button className="x4" aria-label={`Remove ${t.ticker}`} disabled={locked} onClick={() => onRemove(t)}>
              {I.x}
            </button>
          )}
        </li>
      ))}
      {tokens.length > FOLD_CHIPS && (
        <li className="tok more">
          <button aria-expanded={all} onClick={() => setAll((on) => !on)}>
            {all ? 'Show fewer' : `and ${count(tokens.length - FOLD_CHIPS)} more`}
          </button>
        </li>
      )}
    </ul>
  )
}

// What the companies will do to the prediction log, said before anything starts, and when official
// predictions open again for those that can't be one now.
function Official({ plan }: { plan: ReturnType<typeof useCompose>['plan'] }) {
  const next = plan.next_slots?.[0]
  const { items } = plan
  if (items.length === 0) return next ? <p className="fine">{slotsOpen(next)}</p> : null
  if (plansUpdates(plan)) return <p className="fine">{officialCount(items, next)}</p>
  if (items.length < BIG) return <p className="fine">{officialNote(items, next)}</p>
  const warning = officialWarning(items)
  const repeat = items.filter((item) => !item.official).length
  return (
    <p className="fine" role="note">
      {warning || `None will be a new official prediction: each was rated in the last 30 days${next ? `; ${slotClause(next)}` : ''}.`}
      {repeat > 0 && warning ? ` ${plural(repeat, 'company was', 'companies were')} rated in the last 30 days, so ${repeat === 1 ? 'it won’t be' : 'they won’t be'}.` : ''}
    </p>
  )
}

// The companies left out: a few say why, each on its own, with Write it anyway where it has a
// report; many are grouped by why, each group folded.
function LeftOut({ skipped, onAnyway }: { skipped: LineSkip[]; onAnyway: (ticker: string) => void }) {
  if (skipped.length === 0) return null
  return (
    <div className="leftout" role="group" aria-label="Left out">
      <b className="lab">Left out</b>
      {skipped.length <= FOLD_LEFT
        ? skipped.map((skip) => (
            <span key={`${skip.kind}:${skip.query}`}>
              <b>{skipTicker(skip)}</b> {skipReason(skip)}
              {canWriteAnyway(skip) && (
                <>
                  {' '}
                  <button className="link4" aria-label={`Write ${skipTicker(skip)} anyway`} onClick={() => onAnyway(skipTicker(skip))}>
                    Write it anyway
                  </button>
                </>
              )}
            </span>
          ))
        : skipGroups(skipped).map((group) => <SkipList key={group.kind} head={group.head} skips={group.skips} detailed={group.kind === 'unknown'} />)}
    </div>
  )
}

function SkipList({ head, skips, detailed }: { head: string; skips: LineSkip[]; detailed: boolean }) {
  const [open, setOpen] = useState(false)
  const shown = open ? skips : skips.slice(0, FOLD_SKIPS)
  return (
    <div className="skips">
      <span>{head}</span>
      <span className="tk">{shown.map((skip) => (detailed && skipReason(skip) !== 'not in the S&P 500' ? `${skipTicker(skip)} ${skipReason(skip)}` : skipTicker(skip))).join(' · ')}</span>
      {skips.length > FOLD_SKIPS && (
        <button className="link4" aria-expanded={open} onClick={() => setOpen((on) => !on)}>
          {open ? 'Show fewer' : `Show all ${count(skips.length)}`}
        </button>
      )}
    </div>
  )
}

function ExistingChoice({ value, disabled, onPick }: { value: ReturnType<typeof useCompose>['existing']; disabled: boolean; onPick: (value: ReturnType<typeof useCompose>['existing']) => void }) {
  const id = useId()
  return (
    <div className="cpick">
      <span className="lab" id={id}>
        Companies with a report
      </span>
      <Seg labelledBy={id} choices={EXISTING_CHOICES.map(([key, label]) => ({ key, label }))} value={value} disabled={disabled} onPick={onPick} />
    </div>
  )
}

const WHEN_ICON: Record<When, ReactNode> = { now: I.play, tonight: I.moon, resets: I.refresh }

function WhenToRun({ choices, value, disabled, onPick }: { choices: ReturnType<typeof whenChoices>; value: When; disabled: boolean; onPick: (when: When) => void }) {
  const id = useId()
  const tray = useMemo(
    () =>
      choices.map((c, i) => ({
        key: c.key,
        label: c.label,
        icon: WHEN_ICON[c.key],
        disabled: c.off !== null,
        title: c.off ?? (c.key === 'tonight' ? `${c.label === 'Tonight' ? '11:00 pm today' : '11:00 pm tomorrow'} (⌥${i + 1})` : `⌥${i + 1}`),
        keys: `Alt+${i + 1}`
      })),
    [choices]
  )
  return (
    <div className="cpick">
      <span className="lab" id={id}>
        When to run
      </span>
      <Seg labelledBy={id} choices={tray} value={value} disabled={disabled} onPick={onPick} />
    </div>
  )
}

// The groups to start from: your watchlist, the peers of your reports, every company without a
// report, everything out of date, and the whole S&P 500 (one sector is a list of its own). Each
// goes into the box as a chip and is checked like any other; a group with nothing in it is left off.
function quickAdds(groups: LineGroups): [NonNullable<PlanAsk['group']>, ReactNode, string, number, string][] {
  const all: ReturnType<typeof quickAdds> = [
    ['watchlist', I.eye, 'Your watchlist', groups.watchlist ?? 0, 'Every company on your watchlists'],
    // The same companies as Never researched when every company has a report near it.
    ['peers', I.grid, 'Peers of your reports', groups.peers === groups.rest ? 0 : (groups.peers ?? 0), 'Companies your reports are compared with that have no report yet'],
    ['rest', I.spark, 'Never researched', groups.rest < groups.all ? groups.rest : 0, 'Every S&P 500 company without a finished report yet'],
    // Counted without asking SEC (section ages, prompts, cut sections, confirmed errors and open
    // slots); the plan's check finds new filings too.
    ['out_of_date', I.clock, 'Out of date', groups.out_of_date ?? 0, 'Update every report with something out of date. The check asks SEC for new filings first.'],
    ['all', I.all, 'All S&P 500', groups.all, 'Every company in the S&P 500']
  ]
  return all.filter(([, , , n]) => n > 0)
}

// Beside the globe: a row for each, in one panel. Pointing at a row, or coming to it with the
// arrows, lights its companies on the globe and says below what it is; One sector opens the
// sectors in the rows' place. Esc goes back, and a letter goes on in the field.
export function Lists({ groups, onAsk, onPoint, onBack }: { groups: LineGroups; onAsk: (ask: PlanAsk) => void; onPoint: (scene: Scene | null, row: HTMLElement | null) => void; onBack: () => void }) {
  const [sectors, setSectors] = useState(false)
  const [at, setAt] = useState<string | null>(null)
  const box = useRef<HTMLDivElement>(null)
  const moved = useRef(false)
  // The rows changed places: the cursor goes to the first sector, or back to One sector.
  useEffect(() => {
    if (!moved.current) return
    moved.current = false
    const rows = box.current?.querySelectorAll<HTMLButtonElement>('.op')
    ;(sectors ? rows?.[1] : rows?.[rows.length - 1])?.focus()
  }, [sectors])
  // A row that goes (picked, or the rows changing) no longer points at anything.
  useEffect(() => () => onPoint(null, null), [])

  const point = (key: string | null, scene: Scene | null, row: HTMLElement | null) => {
    setAt(key)
    onPoint(scene ?? (sectors ? { kind: 'sectors', on: null } : null), row)
  }
  const flip = (open: boolean) => {
    moved.current = true
    setSectors(open)
    setAt(null)
    onPoint(open ? { kind: 'sectors', on: null } : null, null)
  }
  const pointing = (key: string, scene: () => Scene, joined: boolean) => ({
    className: at === key ? 'op on' : 'op',
    onMouseEnter: (e: MouseEvent<HTMLElement>) => point(key, scene(), joined ? e.currentTarget : null),
    onFocus: (e: { currentTarget: HTMLElement }) => point(key, scene(), joined ? e.currentTarget : null)
  })
  const onKey = (e: KeyboardEvent) => {
    if (e.metaKey || e.ctrlKey || e.altKey) return
    const step = e.key === 'ArrowDown' ? 1 : e.key === 'ArrowUp' ? -1 : 0
    if (step) {
      e.preventDefault()
      const rows = [...(box.current?.querySelectorAll<HTMLButtonElement>('.op') ?? [])]
      const next = rows.indexOf(document.activeElement as HTMLButtonElement) + step
      if (next < 0) onBack()
      else rows[Math.min(next, rows.length - 1)]?.focus()
    } else if (e.key === 'Escape') {
      e.preventDefault()
      e.stopPropagation()
      if (sectors) flip(false)
      else onBack()
    } else if (e.key.length === 1 && e.key !== ' ') onBack()
  }
  const adds = quickAdds(groups)
  const now = adds.find(([group]) => group === at)
  const first = now ? membersOf(groups, { group: now[0] }).slice(0, 3) : []

  return (
    <div
      ref={box}
      className={sectors ? 'lists tight' : 'lists'}
      role="group"
      aria-label={sectors ? 'Sectors' : 'Or start from'}
      onKeyDown={onKey}
      onMouseLeave={() => point(null, null, null)}
      onBlur={(e) => !e.currentTarget.contains(e.relatedTarget) && point(null, null, null)}
    >
      {sectors ? (
        <>
          <button className="op bk" onClick={() => flip(false)}>
            {I.left}
            <span>All lists</span>
          </button>
          {groups.sectors.map((s) => (
            <button key={s.name} {...pointing(s.name, () => ({ kind: 'sectors', on: s.name }), true)} onClick={() => onAsk({ group: 'sector', sector: s.name })}>
              <span>{s.name}</span> <em>{count(s.count)}</em>
            </button>
          ))}
        </>
      ) : (
        <>
          {adds.map(([group, icon, label, n]) => (
            <button key={group} {...pointing(group, () => listScene(groups, { group }), true)} onClick={() => onAsk({ group })}>
              {icon}
              <span>{label}</span> <em>{count(n)}</em>
            </button>
          ))}
          {groups.sectors.length > 0 && (
            <button {...pointing('sectors', () => ({ kind: 'sectors', on: null }), false)} aria-expanded={false} onClick={() => flip(true)}>
              {I.list}
              <span>One sector</span> {I.right}
            </button>
          )}
          <p className="fine note">
            {now ? `${now[4].replace(/\.$/, '')}.${first.length ? ` ${first.join(', ')}${now[3] > first.length ? ` and ${count(now[3] - first.length)} more` : ''}.` : ''}` : at === 'sectors' ? 'Pick one of the S&P 500’s sectors.' : 'Every dot is a company. The coloured ones have a report.'}
          </p>
        </>
      )}
    </div>
  )
}

// In the run view, where there is no globe to light: chips, with the sectors in a menu.
export function QuickAdd({ onAsk }: { onAsk: (ask: PlanAsk) => void }) {
  const groups = useLineGroups()
  const [sectors, setSectors] = useState<{ left: number; top: number } | null>(null)
  if (!groups) return null
  return (
    <div className="starts" role="group" aria-label="Or start from">
      <span className="lab">Or start from</span>
      {quickAdds(groups).map(([group, icon, label, n, title]) => (
        <button key={group} className="chipb" title={title} onClick={() => onAsk({ group })}>
          {icon}
          {label} <em>{count(n)}</em>
        </button>
      ))}
      {groups.sectors.length > 0 && (
        <button
          className="chipb"
          aria-haspopup="menu"
          aria-expanded={sectors !== null}
          onClick={(e) => {
            const box = e.currentTarget.getBoundingClientRect()
            setSectors({ left: box.left, top: box.bottom + 6 })
          }}
        >
          {I.list}
          One sector {I.down}
        </button>
      )}
      {sectors && (
        <Menu
          label="Sectors"
          at={sectors}
          entries={groups.sectors.map((s) => ({ kind: 'item' as const, label: s.name, note: count(s.count), onSelect: () => onAsk({ group: 'sector', sector: s.name }) }))}
          onClose={() => setSectors(null)}
        />
      )}
    </div>
  )
}

// In the run view: the dashed row that opens the box in its place, to add more companies to the line.
export function AddMore(props: Pick<ComposerProps, 'line' | 'busy' | 'perReport' | 'onStartLine'>) {
  const [open, setOpen] = useState(false)
  const row = useRef<HTMLButtonElement>(null)
  const box = useRef<HTMLDivElement>(null)
  const back = useRef(false)
  useEffect(() => {
    if (!open && back.current) row.current?.focus()
    back.current = open
    if (!open) return
    // The row is often at the window's foot: the box comes up, with room for its list and plan.
    // A frame later, as the field taking the cursor scrolls too, and would stop this one.
    const frame = requestAnimationFrame(() => box.current?.scrollIntoView?.({ block: 'start', behavior: reduced() ? 'auto' : 'smooth' }))
    return () => cancelAnimationFrame(frame)
  }, [open])
  if (open)
    return (
      <div ref={box} className="addmore">
        <Composer {...props} starts="groups" onClose={() => setOpen(false)} />
      </div>
    )
  return (
    <button ref={row} className="moreline" onClick={() => setOpen(true)}>
      {I.plus}
      Add more companies to the line
    </button>
  )
}
