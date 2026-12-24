// The prediction log (the spec's "Prediction log"; its rules are in
// docs/superpowers/specs/2026-11-08-prediction-log-page-design.md), in the Floating design's flat
// layout: under a notice with the log's label, each batch's totals (log/Totals.tsx); then at the
// left Ranked or On track, the good-pick consensus and the filters (log/Side.tsx);
// at the right how the prices have moved since the reports, by rating (log/Scoreboard.tsx), every
// prediction on one line (log/List.tsx), the good picks (log/Goods.tsx), a chart comparing the
// ticked ones with the S&P 500 (log/CompareChart.tsx), and the average move by sector and rating
// (log/Matrix.tsx). It only reads: predictions are write-once, and nothing here writes them. Only
// real predictions and real grades show. A right-click on a company (or ⇧F10 on it) opens the
// stock menu (stock/menu.ts), whose Compare ticks it for the chart. Export offers the list as a
// CSV, or one Excel file of all data (main/downloads.ts, the same as File → Export All Data…).

import '../log/log.css'

import { useEffect, useMemo, useRef, useState } from 'react'

import type { CallResult } from '../../preload/api'
import type { GradeResult, LogTotals, PredictionPrices, PredictionSummary } from '../../shared/protocol'
import { ADVICE_SHORT } from '../../shared/wording'
import { CompareChart } from '../log/CompareChart'
import { compareSeries, sinceFor, type CompareRange, type CompareSeries, type Pick } from '../log/compare'
import { Goods } from '../log/Goods'
import { List, type Face } from '../log/List'
import { gradedLine, logSubtitle } from '../log/log'
import { Matrix } from '../log/Matrix'
import { Scoreboard } from '../log/Scoreboard'
import { applyExcept, applyFilters, csvFileName, csvText, loadRule, logRows, NO_FILTERS, only, saveRule, sortRows, toggled, togglePick, type Facet, type Filters, type LogRow, type Rule, type SortKey } from '../log/screen'
import { Side } from '../log/Side'
import { Totals } from '../log/Totals'
import { at, Changes, Spinner } from '../setup/parts'
import { Menu } from '../shell/Menu'
import { useStockMenu } from '../stock/StockMenu'

export interface LogProps {
  // Past predictions being graded, from the app's launch or from Grade what is due here. The
  // sidebar's status line says "Grading past predictions" meanwhile.
  grading: boolean
  // Changes each time grading finishes, so the predictions are read again.
  refresh: number
  // Grades whatever is due (App's gradeDue), with the engine's answer.
  onGrade: () => Promise<CallResult<GradeResult> | null>
  // The toolbar's line under the title.
  onSubtitle: (text: string) => void
  // Opens a prediction's report.
  onOpenReport?: (reportId: string) => void
}

export function Log({ grading, refresh, onGrade, onSubtitle, onOpenReport }: LogProps) {
  const [all, setAll] = useState<PredictionSummary[] | null>(null)
  const [failed, setFailed] = useState<string | null>(null)
  const [tries, setTries] = useState(0)
  // The label and every batch's figures, in one answer. The last one stays up while a newer one is
  // worked out; a failed one takes the label and the figures away together.
  const [totals, setTotals] = useState<LogTotals | null>(null)
  const [totalsFailed, setTotalsFailed] = useState<string | null>(null)
  const [totalsTries, setTotalsTries] = useState(0)
  const [line, setLine] = useState<string | null>(null)
  const [rule, setRuleState] = useState<Rule>(() => loadRule())
  const [filters, setFilters] = useState<Filters>(NO_FILTERS)
  const [sort, setSort] = useState<SortKey>('made')
  const [picks, setPicks] = useState<number[] | null>(null)
  const [range, setRange] = useState<CompareRange>('1Y')
  const [face, setFace] = useState<Face>('moves')
  // Rows asked for past the list's first 25.
  const [more, setMore] = useState(0)
  const listTop = useRef<HTMLDivElement>(null)
  const [prices, setPrices] = useState<{ key: string; data: PredictionPrices | null } | null>(null)
  const [saved, setSaved] = useState<{ text: string; path?: string } | null>(null)
  // The Export menu, open under its button; and the Excel file of all data being made, from here
  // or from the File menu (its notes say when it starts and ends).
  const [exportAt, setExportAt] = useState<{ left: number; top: number } | null>(null)
  const [allBusy, setAllBusy] = useState(false)
  // The chart last drawn: it stays up, dimmed, while the next one's prices load, so the panel
  // never collapses to a line of text and springs back on every tick.
  const drawnLast = useRef<CompareSeries | null>(null)
  const subtitle = useRef(onSubtitle)
  subtitle.current = onSubtitle
  const stockMenu = useStockMenu()

  useEffect(() => {
    let live = true
    window.tearsheet.listPredictions().then(
      (r) => {
        if (!live) return
        if (r.ok && r.result) {
          setAll(r.result)
          setFailed(null)
          subtitle.current(logSubtitle(r.result))
        } else setFailed(r.error?.message || 'Tearsheet’s engine didn’t answer.')
      },
      (e: unknown) => live && setFailed(e instanceof Error ? e.message : 'Tearsheet’s engine didn’t answer.')
    )
    return () => {
      live = false
    }
  }, [refresh, tries])

  // Asked for on its own, so the list never waits for it.
  useEffect(() => {
    let live = true
    const fail = (why?: string) => {
      setTotals(null)
      setTotalsFailed(why || 'Tearsheet’s engine didn’t answer.')
    }
    window.tearsheet.getLogTotals().then(
      (r) => {
        if (!live) return
        if (r.ok && r.result) {
          setTotals(r.result)
          setTotalsFailed(null)
        } else fail(r.error?.message)
      },
      (e: unknown) => live && fail(e instanceof Error ? e.message : undefined)
    )
    return () => {
      live = false
    }
  }, [refresh, tries, totalsTries])

  useEffect(
    () =>
      window.tearsheet.onDownload((note) => {
        if (note.all) setAllBusy(note.state === 'saving')
      }),
    []
  )

  const rows = useMemo(() => logRows(all ?? [], rule), [all, rule])
  // The chart opens on the good picks (up to 6), until Liam ticks something himself.
  const chosen = useMemo(() => picks ?? sortRows(rows.filter((r) => r.good), 'checks').slice(0, 6).map((r) => r.p.cik), [picks, rows])
  const pickList: Pick[] = useMemo(
    () => chosen.map((cik) => rows.find((r) => r.newest && r.p.cik === cik)).filter((r): r is LogRow => !!r).map((r) => ({ cik: r.p.cik, ticker: r.p.ticker, run_at: r.p.run_at })),
    [chosen, rows]
  )
  const priceKey = pickList.length ? `${pickList.map((p) => p.cik).join(',')}@${sinceFor(pickList)}` : ''

  useEffect(() => {
    if (!priceKey) return
    let live = true
    window.tearsheet.predictionPrices(pickList.map((p) => p.cik), sinceFor(pickList)).then(
      (r) => live && setPrices({ key: priceKey, data: r.ok && r.result ? r.result : null }),
      () => live && setPrices({ key: priceKey, data: null })
    )
    return () => {
      live = false
    }
    // pickList is read through priceKey, which names everything the call depends on.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [priceKey])

  const setRule = (next: Rule) => {
    setRuleState(next)
    saveRule(next)
  }
  // A new filter or order starts the list at its first rows again.
  const narrow = (next: Filters) => {
    setFilters(next)
    setMore(0)
  }
  const order = (next: SortKey) => {
    setSort(next)
    setMore(0)
    // The report's own numbers are in the list's other face.
    if (['checks', 'upside', 'score', 'chance'].includes(next)) setFace('checks')
  }
  const flip = (facet: Facet, value: string) => narrow({ ...filters, [facet]: toggled(filters[facet] as string[], value) })
  const toList = () => listTop.current?.scrollIntoView({ block: 'start' })
  const tick = (cik: number) => setPicks(togglePick(chosen, cik))
  // A prediction's stock menu: its own report, and Compare for the chart (the newest only).
  const menuOf = (r: LogRow) =>
    stockMenu.bind(
      { ticker: r.p.ticker, cik: r.p.cik, name: r.p.name, reportId: r.p.report_id ?? null, reportDate: r.p.report_id ? r.p.run_at : null },
      { here: 'log', compare: { on: r.newest && chosen.includes(r.p.cik), toggle: () => tick(r.p.cik), why: r.newest ? undefined : 'An older prediction' } }
    )

  const grade = async () => {
    if (grading) return
    setLine(null)
    setLine(gradedLine(await onGrade()))
  }

  const gradeButton = (
    <button className="link" type="button" disabled={grading} onClick={() => void grade()}>
      {grading ? (
        <>
          <Spinner />
          Grading…
        </>
      ) : (
        'Grade what is due'
      )}
    </button>
  )
  const said = line && !grading && (
    <Changes k={line} className="gline" live>
      {line}
    </Changes>
  )

  const shown = useMemo(() => sortRows(applyFilters(rows, filters), sort), [rows, filters, sort])
  // The good picks go by their checks, unless a sort of the report's own numbers is on.
  const picksFirst = useMemo(() => (sort === 'made' || sort === 'move' ? sortRows(shown, 'checks') : shown), [shown, sort])
  const anyRating = useMemo(() => applyExcept(rows, filters, 'ratings'), [rows, filters])
  const anyCell = useMemo(() => applyExcept(rows, filters, 'ratings', 'sectors'), [rows, filters])

  async function exportCsv() {
    setSaved(null)
    const answer = await window.tearsheet.saveCsv(csvFileName(), csvText(shown))
    setSaved(answer.ok ? { text: `Saved ${answer.name} to Downloads.`, path: answer.path } : { text: `The CSV wasn’t saved. ${answer.message}` })
  }

  async function exportAll() {
    setSaved(null)
    setAllBusy(true)
    // Its toast says when it is saved, with Show in Finder (App, report/downloads.ts).
    const note = await window.tearsheet.exportAll()
    if (note) setAllBusy(false)
  }

  if (!all) {
    return (
      <div className="logv panels">
        {failed ? (
          <div className="notice error mv lfail" role="alert">
            <span>The prediction log didn’t load. {failed}</span>
            <button
              className="btn2"
              type="button"
              onClick={() => {
                setFailed(null)
                setTries((n) => n + 1)
              }}
            >
              Try again
            </button>
          </div>
        ) : (
          <p className="loading fine">
            <Spinner />
            Loading the prediction log…
          </p>
        )}
      </div>
    )
  }

  const notice = (
    <div className="lbanner mv" style={at(0)}>
      <svg viewBox="0 0 24 24" aria-hidden="true">
        <circle cx="12" cy="12" r="9" />
        <path d="M12 11v5.5M12 7.6v.1" />
      </svg>
      <p>
        {totals && (
          <>
            <b>{totals.label}.</b> {totals.why}{' '}
          </>
        )}
        This log grades the companies you chose to look up, not the method as a whole. Good picks are a filter on the method’s own numbers. {ADVICE_SHORT}
      </p>
    </div>
  )

  if (all.length === 0) {
    return (
      <div className="logv panels">
        {notice}
        <section className="lsec mv" style={at(1)}>
          <h3>Logged predictions</h3>
          {said}
          <div className="empty">
            <b>No official predictions yet</b>
            <span>Each company’s first full report in any 30 days is logged here, and graded at 3, 6 and 12 months.</span>
          </div>
        </section>
      </div>
    )
  }

  const loadingPrices = !!priceKey && prices?.key !== priceKey
  const fresh = compareSeries(prices && prices.key === priceKey ? prices.data : null, pickList, range)
  if (!loadingPrices && !fresh.empty) drawnLast.current = fresh
  const stale = loadingPrices && drawnLast.current !== null
  const series = stale ? (drawnLast.current as CompareSeries) : fresh
  const ticked = (r: LogRow) => r.newest && chosen.includes(r.p.cik)
  const one = filters.ratings.length === 1 ? filters.ratings[0] : null

  const actions = (
    <>
      <button
        className="link"
        type="button"
        aria-haspopup="menu"
        aria-expanded={exportAt !== null}
        disabled={allBusy}
        onClick={(e) => {
          const r = e.currentTarget.getBoundingClientRect()
          setExportAt(exportAt ? null : { left: r.left, top: r.bottom + 6 })
        }}
      >
        {allBusy ? (
          <>
            <Spinner />
            Making the Excel file…
          </>
        ) : (
          'Export…'
        )}
      </button>
      {exportAt && (
        <Menu
          label="Export"
          at={exportAt}
          onClose={() => setExportAt(null)}
          entries={[
            { kind: 'item', label: `CSV, the ${shown.length} ${shown.length === 1 ? 'row' : 'rows'} in the list`, onSelect: () => void exportCsv(), disabled: shown.length === 0, note: shown.length === 0 ? 'No rows' : undefined },
            { kind: 'item', label: 'Excel, all data', onSelect: () => void exportAll(), note: 'Every company and price' }
          ]}
        />
      )}
      {gradeButton}
    </>
  )
  const notes = (
    <>
      {said}
      {saved && (
        <p className="gline" role="status">
          {saved.text}{' '}
          {saved.path && (
            <button className="link" type="button" onClick={() => void window.tearsheet.showDownload(saved.path as string)}>
              Show in Finder
            </button>
          )}
        </p>
      )}
    </>
  )

  return (
    <div className="logv panels">
      {notice}
      <Totals
        totals={totals}
        failed={totalsFailed}
        onRetry={() => {
          setTotalsFailed(null)
          setTotalsTries((n) => n + 1)
        }}
      />
      <div className="split">
        <Side
          rows={rows}
          shown={shown}
          rule={rule}
          filters={filters}
          onRule={setRule}
          onFlip={flip}
          onGoodOnly={(goodOnly) => narrow({ ...filters, goodOnly })}
          onClear={() => narrow(NO_FILTERS)}
          onRankAll={() => {
            order('move')
            toList()
          }}
          onOpen={onOpenReport}
          menuOf={menuOf}
        />
        <div className="main">
          <Scoreboard rows={anyRating} all={all} ratings={filters.ratings} onRating={(rating) => narrow({ ...filters, ratings: rating ? only(filters.ratings, rating) : [] })} onOpen={onOpenReport} />
          <div ref={listTop}>
            <List
              title={one ? `${one} predictions` : 'Every prediction'}
              rows={shown}
              total={rows.length}
              sort={sort}
              onSort={order}
              face={face}
              onFace={setFace}
              more={more}
              onMore={setMore}
              ticked={ticked}
              onTick={tick}
              onOpen={onOpenReport}
              menuOf={menuOf}
              onClear={() => narrow(NO_FILTERS)}
              actions={actions}
              said={notes}
            />
          </div>
          <Goods rows={picksFirst} need={rule.need} ticked={ticked} onTick={tick} menuOf={menuOf} />
          <CompareChart
            series={series}
            range={range}
            loading={loadingPrices}
            stale={stale}
            picked={pickList.length}
            onRange={setRange}
            onRemove={(key) => setPicks(chosen.filter((c) => String(c) !== key))}
          />
          <Matrix
            rows={anyCell}
            ratings={filters.ratings}
            sectors={filters.sectors}
            onPick={(sector, rating) => {
              const picked = filters.sectors.length === 1 && filters.sectors[0] === sector && filters.ratings.length === 1 && filters.ratings[0] === rating
              narrow({ ...filters, sectors: picked ? [] : [sector], ratings: picked ? [] : [rating] })
            }}
            listed={shown.length}
            onShowList={toList}
            onClear={() => narrow({ ...filters, sectors: [], ratings: [] })}
          />
        </div>
      </div>
    </div>
  )
}
