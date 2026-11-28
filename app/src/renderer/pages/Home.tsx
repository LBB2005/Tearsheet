// The home page, which is also New report (⌘N): the spec's "The home page" and "When something
// breaks later". A greeting with the Glass mark, the one question, and a big look-up field over
// the bundled S&P 500 list. Below it, "Try" companies for a new user, or "Recent" ones and
// "Since you were last here" for a returning one. A problem shows at the top, in a red box with
// its fix. Starting a company replaces the page with the run view (App.tsx). Several companies
// separated by commas, new lines or spaces (tickers) are checked by the engine first, then written
// one after another (the line, home/line.ts); so are the quick adds under the field (the whole
// S&P 500, a sector, the rest without a report, or every company with something out of date).
// The plan card asks what becomes of companies that have a report: update what's out of date
// (the default), write full reports, or leave them out. Ported from
// docs/designs/opening-and-setup.html (S.home, ddInner, since) in A. Settle only.

import '../home/home.css'

import { useEffect, useRef, useState, type ClipboardEvent, type KeyboardEvent, type ReactNode, type RefObject } from 'react'

import type { CompanyRow, PredictionSummary, SearchHit, SettingsResult } from '../../shared/protocol'
import { checkingText, isList, pastedList, plural, splitQueries, type Existing, type PlanAsk } from '../home/line'
import { LinePlanCard, QuickAdd, useLinePlan } from '../home/LineParts'
import { useFix } from '../home/fix'
import { greeting, sinceLines, type SinceLine } from '../home/since'
import { Mark } from '../mark/Mark'
import { menuKey, useStockMenu } from '../stock/StockMenu'
import { freshHits, peerRule, shortDate } from '../nav'
import { FRED_NOTICE, FRED_TERMS } from '../settings/About'
import { at } from '../setup/parts'
import type { ToolKind } from '../../shared/tools'
import { ICONS, money } from '../shell/Sidebar'

const LIMIT = 5

// For a new user: four companies to try.
const TRY: [string, string][] = [
  ['AAPL', 'Apple'],
  ['MSFT', 'Microsoft'],
  ['JPM', 'JPMorgan Chase'],
  ['COST', 'Costco']
]

export interface HomeProps {
  // The sidebar's companies, or null until they are listed.
  companies: CompanyRow[] | null
  tool: { kind: ToolKind; name: string; signedOut: boolean; safetyFailed: boolean; safetyUnfinished: boolean }
  // ⌘K on this page puts the cursor here.
  fieldRef: RefObject<HTMLInputElement>
  // "The button is on": Sign in again runs inside Tearsheet; off, it copies the paste command.
  buttonOn: boolean
  // Changes when grading finishes, so the predictions are asked for again.
  refresh: number
  // Starts a report; gives what went wrong, or null once it has started.
  onStart: (ticker: string) => Promise<string | null>
  // Starts the line with the companies checked, and what becomes of those with a report; gives
  // what went wrong, or null once it has started.
  onStartLine: (queries: string[], existing: Existing) => Promise<string | null>
  // A note at the top, before the problems: reports waiting in a paused line, or waiting for the
  // safety check.
  notice?: ReactNode
  onOpen: (row: CompanyRow) => void
  // Settings, to add a missing key.
  onKeys: () => void
  // Runs the safety check again; gives what went wrong, or null once it has started.
  onRecheck: () => Promise<string | null>
}

export function Home({ companies, tool, fieldRef, buttonOn, refresh, onStart, onStartLine, notice, onOpen, onKeys, onRecheck }: HomeProps) {
  const [query, setQuery] = useState('')
  const [hits, setHits] = useState<SearchHit[]>([])
  const [searched, setSearched] = useState('')
  const [lookFailed, setLookFailed] = useState<string | null>(null)
  const [sel, setSel] = useState(0)
  const [starting, setStarting] = useState<string | null>(null)
  const [why, setWhy] = useState<string | null>(null)
  // The list of companies shows only while the field has the cursor.
  const [focused, setFocused] = useState(true)
  // Several companies: the engine's check of them, shown before anything starts.
  const linePlan = useLinePlan()
  const { plan, checking } = linePlan
  const [predictions, setPredictions] = useState<PredictionSummary[] | null>(null)
  const [settings, setSettings] = useState<SettingsResult | null>(null)
  const stockMenu = useStockMenu()
  const latest = useRef(0)
  // Return pressed before the look-up answered: the text it was pressed on, so the answer for that
  // text starts its first company.
  const enterFor = useRef<string | null>(null)

  // The since lines need the predictions and the keys; asked for each time the page opens, and
  // again after grading.
  useEffect(() => {
    let live = true
    void window.tearsheet.listPredictions().then((r) => live && setPredictions(r.ok && r.result ? r.result : []))
    void window.tearsheet.getSettings().then((r) => live && r.ok && r.result && setSettings(r.result))
    return () => {
      live = false
    }
  }, [refresh])

  // Searching on each keystroke. Only the newest answer counts, so a slow one can't replace it.
  useEffect(() => {
    const q = query.trim()
    const ask = ++latest.current
    // A Return waits for the text it was pressed on only: new text (or Esc) drops it, so it can
    // never start a report later, when that text is typed again to look at it.
    if (enterFor.current !== null && enterFor.current !== q) enterFor.current = null
    if (!q || isList(q)) {
      setHits([])
      setSearched('')
      setLookFailed(null)
      return
    }
    void window.tearsheet.searchCompanies(q, LIMIT).then((reply) => {
      if (ask !== latest.current) return
      setHits(reply.ok && reply.result ? reply.result.slice(0, LIMIT) : [])
      setLookFailed(reply.ok ? null : reply.error?.message || 'The look-up didn’t work.')
      setSearched(q)
      setSel(0)
      if (enterFor.current === q) {
        enterFor.current = null
        const top = reply.ok && reply.result ? reply.result[0] : undefined
        if (top) void begin(top.ticker)
      }
    })
    // begin is this render's; the answer only needs it for a Return pressed on this text.
  }, [query])

  // Return on a list: the engine looks each company up, and says which would be new official
  // predictions. Nothing starts until Start.
  const check = async (ask: PlanAsk) => {
    if (checking) return
    setWhy(null)
    const problem = await linePlan.ask(ask)
    if (problem) setWhy(problem)
  }

  // A list pasted from a column or a spreadsheet: its new lines become commas, as the field is
  // one line.
  const onPaste = (e: ClipboardEvent<HTMLInputElement>) => {
    const text = e.clipboardData.getData('text/plain')
    if (!/[\r\n\t]/.test(text.trim())) return
    e.preventDefault()
    const field = e.currentTarget
    const start = field.selectionStart ?? query.length
    const end = field.selectionEnd ?? query.length
    const before = query.slice(0, start).replace(/[\s,]+$/, '')
    const after = query.slice(end).replace(/^[\s,]+/, '')
    setQuery([before, pastedList(text), after].filter(Boolean).join(', '))
    setWhy(null)
    linePlan.clear()
  }

  const beginLine = async (queries: string[], existing: Existing) => {
    if (starting) return
    setStarting('line')
    const problem = await onStartLine(queries, existing)
    // Once the line's first report starts, the run view takes this page's place; behind a paused
    // line, the companies just join it, and the box at the top says so.
    setStarting(null)
    linePlan.clear()
    if (problem) setWhy(problem)
    else setQuery('')
  }

  const begin = async (ticker: string) => {
    if (starting) return
    setStarting(ticker)
    setWhy(null)
    const problem = await onStart(ticker)
    // Once it has started, the run view takes this page's place. A report that joined the line
    // to wait for the safety check leaves this page up, so the field is free again.
    setStarting(null)
    if (problem) setWhy(problem)
    else setQuery('')
  }

  const q = query.trim()
  const listed = isList(q) ? splitQueries(q) : null
  // The hits shown belong to what is in the field now, so Return never starts an older one.
  const current = q !== '' && searched === q
  // Return only ever starts a company found for the text in the field now.
  const fresh = freshHits(query, searched, hits)
  // On screen, the last answer stays until the next one comes, so the list never blinks out and
  // in again with each letter typed.
  const shown = current ? fresh : hits
  const listOpen = q !== '' && !why && !listed && focused && (searched !== '' || lookFailed !== null)
  const first = companies !== null && companies.length === 0

  const lines = sinceLines({
    companies: companies ?? [],
    predictions: predictions ?? [],
    // Until the settings answer, nothing is said about the keys.
    keys: settings?.keys ?? { fred: 'set' },
    rejected: settings?.rejected_keys ?? [],
    fredSkipped: settings?.fred_skipped ?? false,
    tool
  })
  // Problems in red at the top, and notes without alarm (a safety check that didn't finish) there too.
  const problems = lines.filter((l) => l.tone === 'down' || l.tone === 'muted')
  const since = companies && predictions && settings ? lines.filter((l) => l.tone !== 'down' && l.tone !== 'muted') : []

  const onKey = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault()
      if (shown.length) setSel((i) => (i + (e.key === 'ArrowDown' ? 1 : shown.length - 1)) % shown.length)
    } else if (e.key === 'Enter') {
      e.preventDefault()
      if (listed) {
        if (listed.length && !plan) void check({ queries: splitQueries(q) })
        return
      }
      const hit = fresh[sel]
      if (hit) void begin(hit.ticker)
      else if (!current && q !== '') enterFor.current = q
    } else if (e.key === 'Escape') {
      e.preventDefault()
      enterFor.current = null
      setQuery('')
      setWhy(null)
      linePlan.clear()
    } else if (menuKey(e) && listOpen && shown[sel]) {
      // The highlighted company's stock menu, below its row.
      e.preventDefault()
      const h = shown[sel]
      const el = document.getElementById(`home-hit-${sel}`)
      if (el) stockMenu.openBelow({ ticker: h.ticker, cik: h.cik, name: h.name, reportId: h.report_id, reportDate: h.report_date }, el)
    }
  }

  return (
    <div className="homev">
      {notice}
      {problems.map((line) => (
        <Problem key={line.action ?? line.text} line={line} kind={tool.kind} buttonOn={buttonOn} onRecheck={onRecheck} onKeys={onKeys} />
      ))}
      {companies !== null && (
        <div className="hello mv" style={at(0)}>
          <Mark size={22} />
          {greeting(new Date(), first)}
        </div>
      )}
      <h1 className="mv" style={at(1)}>
        Which company today?
      </h1>
      <div className="bigq mv" style={at(2)}>
        {ICONS.search}
        <input
          ref={fieldRef}
          autoFocus
          role="combobox"
          aria-label="Look up a company"
          aria-expanded={listOpen}
          aria-controls="home-hits"
          aria-activedescendant={shown.length ? `home-hit-${sel}` : undefined}
          aria-autocomplete="list"
          placeholder="Ticker or company name, like NVDA or Nvidia"
          autoComplete="off"
          spellCheck={false}
          readOnly={starting !== null}
          value={query}
          onChange={(e) => {
            setQuery(e.target.value)
            setWhy(null)
            linePlan.clear()
          }}
          onPaste={onPaste}
          onKeyDown={onKey}
          onFocus={() => setFocused(true)}
          onBlur={() => setFocused(false)}
        />
        <kbd>⌘K</kbd>
        {/* Why a report didn't start shows in the dropdown's place until the text changes. */}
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
                disabled={starting !== null}
                onMouseEnter={() => setSel(i)}
                onClick={() => void begin(h.ticker)}
                {...stockMenu.bind({ ticker: h.ticker, cik: h.cik, name: h.name, reportId: h.report_id, reportDate: h.report_date })}
              >
                <b>{h.ticker}</b>
                <span>
                  {h.name}
                  {h.sector && <small>{h.sector}</small>}
                </span>
                <em>{starting === h.ticker ? 'Starting…' : h.report_id && h.report_date ? `Report from ${shortDate(h.report_date)}` : 'New report'}</em>
              </button>
            ))}
            {/* The company, its sector (above) and the peer-group rule, as the engine words it. */}
            {peerRule(shown, sel) && <div className="rule">{peerRule(shown, sel)}</div>}
            {shown.length > 0 && <div className="ft">Return starts the report. The up and down arrows move. Several at once? Separate them with commas, or paste a list.</div>}
            {lookFailed && <div className="none">{lookFailed}</div>}
            {!lookFailed && shown.length === 0 && <div className="none">No S&amp;P 500 company matches “{searched}”. Tearsheet covers the S&amp;P 500 only.</div>}
          </div>
        )}
      </div>
      {listed && !plan && !why && listed.length > 0 && (
        <p className="fine listhint mv" style={at(0)}>
          {checking ? checkingText(linePlan.progress) : `Return checks ${listed.length === 1 ? 'this company' : `these ${plural(listed.length, 'company', 'companies')}`}, then writes the reports one after another.`}
        </p>
      )}
      {companies !== null && !first && !plan && !listed && q === '' && (
        <QuickAdd
          disabled={starting !== null || checking}
          onAsk={(ask) => {
            setQuery('')
            void check(ask)
          }}
        />
      )}
      {checking && !listed && !plan && <p className="fine listhint mv">{checkingText(linePlan.progress)}</p>}
      {plan && (
        <LinePlanCard
          plan={plan}
          starting={starting === 'line'}
          existing={linePlan.existing}
          onExisting={
            linePlan.canChoose
              ? (choice) => {
                  setWhy(null)
                  void linePlan.changeExisting(choice).then((problem) => problem && setWhy(problem))
                }
              : undefined
          }
          checking={checking}
          progress={linePlan.progress}
          onStart={() => void beginLine(plan.items.map((item) => item.ticker), linePlan.existing)}
          onCancel={() => {
            linePlan.clear()
            fieldRef.current?.focus()
          }}
        />
      )}
      {why && (
        <p className="why mv" style={at(0)} role="alert">
          {why}
        </p>
      )}
      {companies !== null &&
        (first ? (
          <>
            <div className="sugg mv" style={at(3)}>
              <span>Try</span>
              {TRY.map(([ticker, name]) => (
                <button key={ticker} className="sg" disabled={starting !== null} onClick={() => void begin(ticker)} {...stockMenu.bind({ ticker, name })}>
                  {starting === ticker ? 'Starting…' : name}
                </button>
              ))}
            </div>
            <p className="fine mv" style={at(4)}>
              Your first report takes about 20 minutes. Keep using your Mac; Tearsheet tells you when it’s ready.
            </p>
          </>
        ) : (
          <div className="sugg mv" style={at(3)}>
            <span>Recent</span>
            {companies.slice(0, 4).map((c) => (
              <button key={c.cik} className="sg" title={c.name} onClick={() => onOpen(c)} {...stockMenu.bind({ ticker: c.ticker, cik: c.cik, name: c.name })}>
                <b>{c.ticker}</b>
                {c.price !== null && <em>{money.format(c.price)}</em>}
              </button>
            ))}
          </div>
        ))}
      {!first && since.length > 0 && (
        <div className="card since mv" style={at(4)}>
          <h4>Since you were last here</h4>
          {since.map((line) => (
            <div key={line.text} className="sr">
              <i className={line.tone} />
              {line.detail || line.fredNotice ? (
                <span className="srt">
                  {line.text}
                  {line.detail && <small>{line.detail}</small>}
                  {line.fredNotice && (
                    <small className="fredn">
                      {FRED_NOTICE}{' '}
                      <button className="lk" onClick={() => void window.tearsheet.openExternal(FRED_TERMS)}>
                        FRED’s terms
                      </button>
                    </small>
                  )}
                </span>
              ) : (
                line.text
              )}
              {line.action === 'addFred' && (
                <button className="btn2" onClick={onKeys}>
                  Add key
                </button>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

// A problem, in red at the top of the page, with its fix. "Sign in again" runs the sign-in inside
// Tearsheet when the button is on, with its progress in this box, or copies the paste command and
// opens Terminal when it is off (home/fix.tsx); the window then waits on the person, so the main
// process notices the sign-in by itself (tools_changed) and the box goes once it is fixed.
function Problem({ line, kind, buttonOn, onRecheck, onKeys }: { line: SinceLine; kind: ToolKind; buttonOn: boolean; onRecheck: () => Promise<string | null>; onKeys: () => void }) {
  const fix = useFix(kind, buttonOn, 'signIn')
  const [busy, setBusy] = useState(false)
  const [failed, setFailed] = useState<string | null>(null)

  const recheck = async () => {
    setBusy(true)
    setFailed(null)
    const problem = await onRecheck()
    setBusy(false)
    setFailed(problem)
  }

  return (
    <div className={line.tone === 'muted' ? 'card alert note mv' : 'card alert mv'} style={at(0)} role={line.tone === 'muted' ? 'status' : 'alert'}>
      <div>
        <b>{line.text}</b>
        <span>{line.detail}</span>
        {fix.below}
        {failed && <span className="bad">{failed}</span>}
      </div>
      {line.action === 'signIn' && !fix.active && (
        <button className="btn2" onClick={fix.start}>
          Sign in again
        </button>
      )}
      {line.action === 'recheck' && (
        <button className="btn2" disabled={busy} onClick={() => void recheck()}>
          {busy ? 'Checking…' : 'Run the check again'}
        </button>
      )}
      {line.action === 'addMassive' && (
        <button className="btn2" onClick={onKeys}>
          Add key
        </button>
      )}
      {line.action === 'replaceMassive' && (
        <button className="btn2" onClick={onKeys}>
          Replace the key
        </button>
      )}
    </div>
  )
}
