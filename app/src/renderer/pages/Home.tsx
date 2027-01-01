// The New report page (⌘N), which is also the home page: the "Globe" (Liam's pick, 29 Dec 2026). On
// the left a heading, one big box for the companies, and the groups to start from (or companies to
// try, for a new user); beside them every company in the S&P 500 as a globe that shows what the
// field, the groups and the plan say (home/Globe.tsx). Once a company is in the box, the plan opens under it
// (home/Composer.tsx), and nothing starts until its button. Above the box, a line that waits: for
// its time, for the plan's usage, or for the safety check. Under it, what needs fixing (a sign-out,
// a refused key, a safety check that didn't pass), then, while the box is empty, the newest reports
// and what has happened since you were last here. Starting a report replaces the page with the run
// view (App.tsx).

import '../home/home.css'

import { useCallback, useEffect, useRef, useState, type ReactNode, type RefObject } from 'react'

import type { CompanyRow, LineState, PredictionSummary, SettingsResult } from '../../shared/protocol'
import type { Batch } from '../home/compose'
import { Composer, type GlobeLink } from '../home/Composer'
import { useFix } from '../home/fix'
import { Globe, useLineGroups } from '../home/Globe'
import type { Scene } from '../home/globeScene'
import { STAGES } from '../home/run'
import { kept } from '../home/kept'
import { sinceLines, type SinceLine } from '../home/since'
import { useStockMenu } from '../stock/StockMenu'
import { FRED_NOTICE, FRED_TERMS } from '../settings/About'
import { at } from '../setup/parts'
import type { ToolKind } from '../../shared/tools'
import { money } from '../shell/Sidebar'

// For a new user: four companies to try.
const TRY: [string, string][] = [
  ['AAPL', 'Apple'],
  ['MSFT', 'Microsoft'],
  ['JPM', 'JPMorgan Chase'],
  ['COST', 'Costco']
]

const NONE: CompanyRow[] = []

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
  // The report line, and whether a company added now would wait its turn in it.
  line: LineState | null
  busy: boolean
  // Starts a report; gives what went wrong, or null once it has started.
  onStart: (ticker: string) => Promise<string | null>
  // Starts the line with the companies checked, now or at a time, or adds them to it; gives what
  // went wrong, or null once it has.
  onStartLine: (batches: Batch[], startAt: string | null) => Promise<string | null>
  // Above the box: reports waiting in a line that isn't going, or for the safety check.
  notice?: ReactNode
  onOpen: (row: CompanyRow) => void
  // Settings, to add a missing key.
  onKeys: () => void
  // Runs the safety check again; gives what went wrong, or null once it has started.
  onRecheck: () => Promise<string | null>
}

export function Home({ companies, tool, fieldRef, buttonOn, refresh, line, busy, onStart, onStartLine, notice, onOpen, onKeys, onRecheck }: HomeProps) {
  const [predictions, setPredictions] = useState<PredictionSummary[] | null>(() => kept().predictions ?? null)
  const [settings, setSettings] = useState<SettingsResult | null>(null)
  const [filled, setFilled] = useState(false)
  const onFilled = useCallback((on: boolean) => setFilled(on), [])
  const stockMenu = useStockMenu()
  const [scene, setScene] = useState<Scene>({ kind: 'rest' })
  const [lead, setLead] = useState<HTMLElement | null>(null)
  const add: GlobeLink['add'] = useRef(null)

  // The since lines need the predictions and the keys; asked for each time the page opens, and
  // again after grading. The engine answers in the order asked, so the settings, its quickest
  // answer, go first. They aren't kept between visits (home/kept.ts): a key added in Settings
  // would be called missing for a moment.
  useEffect(() => {
    let live = true
    void window.tearsheet.getSettings().then((r) => live && r.ok && r.result && setSettings(r.result))
    return () => {
      live = false
    }
  }, [refresh])
  // Counted again after a report is written or deleted.
  const groups = useLineGroups(companies && companies.map((c) => c.report_id).join())
  useEffect(() => {
    let live = true
    void window.tearsheet.listPredictions().then((r) => {
      if (r.ok && r.result) kept().predictions = r.result
      if (live) setPredictions(r.ok && r.result ? r.result : [])
    })
    return () => {
      live = false
    }
  }, [refresh])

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
  // Problems, and notes without alarm (a safety check that didn't finish), each with its fix.
  const problems = lines.filter((l) => l.tone === 'down' || l.tone === 'muted')
  const since = companies && predictions && settings ? lines.filter((l) => l.tone !== 'down' && l.tone !== 'muted') : []

  return (
    // Opened from another page, it is waited for until it has all it shows (shell/hold.ts).
    <div className="homev" data-wait={settings === null || predictions === null || groups === null || undefined}>
      <Globe
        companies={groups?.companies}
        reports={companies ?? NONE}
        scene={scene}
        lead={lead}
        onPick={(company) => add.current?.(scene.kind === 'sectors' ? { group: 'sector', sector: company.sector } : { queries: [company.ticker] })}
      />
      <div className="hcol">
        <header className="pghead mv" style={at(0)}>
          <h2>New report</h2>
          <p>{filled ? `${tool.name} writes each report, and a second AI pass checks every claim.` : 'Type or paste tickers. Reports are written a few at a time, and the line waits when the usage limit runs out.'}</p>
        </header>
        {notice}
        <div className="mv" style={at(2)}>
          <Composer
            fieldRef={fieldRef}
            line={line}
            busy={busy}
            onStart={onStart}
            onStartLine={onStartLine}
            onFilled={onFilled}
            globe={{ groups, onScene: setScene, onLead: setLead, add }}
            starts={
              companies === null
                ? null
                : first
                  ? (add) => (
                      <div className="starts" role="group" aria-label="Try">
                        <span className="lab">Try</span>
                        {TRY.map(([ticker, name]) => (
                          <button key={ticker} className="chipb" onClick={() => add(ticker)} {...stockMenu.bind({ ticker, name })}>
                            {name}
                          </button>
                        ))}
                      </div>
                    )
                  : 'groups'
            }
          />
        </div>
        {first && !filled && (
          <p className="fine mv" style={at(4)}>
            Your first report takes about 20 minutes. Keep using your Mac; Tearsheet tells you when it’s ready.
          </p>
        )}
        {problems.map((line) => (
          <Problem key={line.action ?? line.text} line={line} kind={tool.kind} buttonOn={buttonOn} onRecheck={onRecheck} onKeys={onKeys} />
        ))}
        {!filled && companies !== null && !first && (
          <section className="recent mv" style={at(5)} aria-label="Recent">
            <h3 className="lab">Recent</h3>
            <div className="starts">
              {companies.slice(0, 4).map((c) => (
                <button key={c.cik} className="chipb" title={c.name} onClick={() => onOpen(c)} {...stockMenu.bind({ ticker: c.ticker, cik: c.cik, name: c.name })}>
                  {c.ticker}
                  {c.price !== null && <em>{money.format(c.price)}</em>}
                </button>
              ))}
            </div>
          </section>
        )}
        {!filled && !first && since.length > 0 && (
          <section className="since mv" style={at(6)} aria-label="Since you were last here">
            <h3 className="lab">Since you were last here</h3>
            <div className="hair">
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
                          <button className="link4" onClick={() => void window.tearsheet.openExternal(FRED_TERMS)}>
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
          </section>
        )}
        {!filled && (
          <ol className="stepsrow mv" style={at(7)} aria-label="What a report goes through">
            {STAGES.map((stage, k) => (
              <li key={stage.name}>
                <i aria-hidden="true">{k + 1}</i>
                {stage.name}
              </li>
            ))}
          </ol>
        )}
      </div>
    </div>
  )
}

// A problem, in red under the box, with its fix. "Sign in again" runs the sign-in inside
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
    <div className={line.tone === 'muted' ? 'card alert note mv' : 'card alert mv'} style={at(4)} role={line.tone === 'muted' ? 'status' : 'alert'}>
      <div>
        <b>{line.text}</b>
        <span>{line.detail}</span>
        {fix.below}
        {failed && <span className="bad">{failed}</span>}
      </div>
      {line.action === 'signIn' && !fix.active && (
        <button className="btn2 sm" onClick={fix.start}>
          Sign in again
        </button>
      )}
      {line.action === 'recheck' && (
        <button className="btn2 sm" disabled={busy} onClick={() => void recheck()}>
          {busy ? 'Checking…' : 'Run the check again'}
        </button>
      )}
      {line.action === 'addMassive' && (
        <button className="btn2 sm" onClick={onKeys}>
          Add key
        </button>
      )}
      {line.action === 'replaceMassive' && (
        <button className="btn2 sm" onClick={onKeys}>
          Replace the key
        </button>
      )}
    </div>
  )
}
