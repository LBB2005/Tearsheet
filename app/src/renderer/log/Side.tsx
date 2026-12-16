// The prediction log's left column (pages/Log.tsx): Ranked (the best and the worst moves) or On
// track (the next grade, and who is furthest toward the base case), then the good-pick consensus
// and the filters. The filters are tick boxes and radio buttons drawn as flat rows, so several
// options of one kind can be on at once.

import { useState } from 'react'

import type { PredictionSummary } from '../../shared/protocol'
import { shortDate } from '../nav'
import { rangeFill } from '../settings/General'
import { at, CheckIcon } from '../setup/parts'
import type { StockMenu } from '../stock/StockMenu'
import { firstGrade } from './log'
import { Move, Rate } from './parts'
import { facetCounts, isFiltered, RISKS, RULE_LIMITS, sectorsOf, showCounts, type Facet, type Filters, type LogRow, type Rule } from './screen'
import { furthest, moveText, ranked, wayOf } from './since'

export interface SideProps {
  rows: LogRow[]
  // The rows the filters leave.
  shown: LogRow[]
  rule: Rule
  filters: Filters
  onRule: (rule: Rule) => void
  onFlip: (facet: Facet, value: string) => void
  onGoodOnly: (on: boolean) => void
  onClear: () => void
  onRankAll: () => void
  onOpen?: (reportId: string) => void
  menuOf: (r: LogRow) => ReturnType<StockMenu['bind']>
}

const madeOn = (p: PredictionSummary) => shortDate(p.run_at.slice(0, 10))

const row = (r: LogRow, onOpen: SideProps['onOpen'], menuOf: SideProps['menuOf']) => ({
  type: 'button' as const,
  disabled: !r.p.report_id || !onOpen,
  title: `${r.p.name ?? r.p.ticker}${r.p.report_id ? '' : ' · no report stored'}`,
  onClick: () => r.p.report_id && onOpen?.(r.p.report_id),
  ...menuOf(r)
})

function Ranked({ shown, onRankAll, onOpen, menuOf }: Pick<SideProps, 'shown' | 'onRankAll' | 'onOpen' | 'menuOf'>) {
  const { best, worst, total } = ranked(shown)
  const list = (title: string, rows: LogRow[]) =>
    rows.length > 0 && (
      <>
        <p className="eyebrow">{title}</p>
        <ul className="hair">
          {rows.map((r) => (
            <li key={r.p.prediction_id}>
              <button className="rk pickrow" {...row(r, onOpen, menuOf)}>
                <b>{r.p.ticker}</b>
                <span className="mono">{madeOn(r.p)}</span>
                <Move v={r.since} />
              </button>
            </li>
          ))}
        </ul>
      </>
    )
  return (
    <section aria-label="Ranked">
      <h4>Ranked</h4>
      <p className="lsub">by the move since the report</p>
      {total === 0 ? <p className="lsub gapt">Nothing matches.</p> : null}
      {list('Best', best)}
      {list('Worst', worst)}
      {total > best.length + worst.length && (
        <div className="rkf">
          <span className="lsub mono">
            {best.length + worst.length} of {total}
          </span>
          <button type="button" className="link" onClick={onRankAll}>
            Rank all {total}
          </button>
        </div>
      )}
    </section>
  )
}

function OnTrack({ shown, onOpen, menuOf }: Pick<SideProps, 'shown' | 'onOpen' | 'menuOf'>) {
  const next = firstGrade(shown.map((r) => r.p))
  const near = furthest(shown)
  return (
    <section aria-label="On track">
      <div className="lh">
        <h4>On track</h4>
        <span className="lsub">toward the base case</span>
      </div>
      {next && (
        <div className="due">
          <span className="lsub">{next.months === 3 ? 'First grade due' : `Next grade due, at ${next.months} months`}</span>
          <b className="mono">{next.when}</b>
          <span className="meter" aria-hidden="true">
            <i style={{ width: `${((next.waited / next.days) * 100).toFixed(1)}%` }} />
          </span>
          <span className="lsub mono">
            {next.waited} of {next.days} days · {next.count} due that day
          </span>
        </div>
      )}
      <p className="eyebrow">Furthest toward the base case</p>
      {near.length === 0 ? (
        <p className="lsub">{shown.length ? 'None called a rise.' : 'Nothing matches.'}</p>
      ) : (
        <ul className="hair">
          {near.map(({ row: r, called, part }) => {
            const way = wayOf(r.since)
            return (
              <li key={r.p.prediction_id}>
                <button className="ot pickrow" {...row(r, onOpen, menuOf)}>
                  <span>
                    <b>{r.p.ticker}</b> <Rate rating={r.p.rating} />
                  </span>
                  <span className={`meter ${way}`} aria-hidden="true">
                    <i style={{ width: `${(Math.min(1, Math.abs(part)) * 100).toFixed(1)}%` }} />
                  </span>
                  <span className={`mono ${way}`}>{part >= 1 ? 'There' : part >= 0 ? `${Math.round(part * 100)}%` : 'Away'}</span>
                  <span className="mono of">
                    {moveText(r.since)} of +{(called * 100).toFixed(0)}%
                  </span>
                </button>
              </li>
            )
          })}
        </ul>
      )}
    </section>
  )
}

function Options({ title, facet, options, filters, counts, onFlip }: { title: string; facet: Facet; options: [value: string, label: string][]; filters: Filters; counts: Map<string, number>; onFlip: SideProps['onFlip'] }) {
  return (
    <fieldset>
      <legend className="eyebrow">{title}</legend>
      {options.map(([value, label]) => {
        const on = (filters[facet] as string[]).includes(value)
        return (
          <label key={value} className={on ? 'opt pickrow on' : 'opt pickrow'}>
            <input type="checkbox" checked={on} onChange={() => onFlip(facet, value)} />
            <span>{label}</span>
            <em className="mono">{counts.get(value) ?? 0}</em>
          </label>
        )
      })}
    </fieldset>
  )
}

const SLIDERS: [key: 'minUpside' | 'minScore' | 'minChance', label: string, unit: string, spoken: string][] = [
  ['minUpside', 'Upside to base case', '%+', 'Upside check, at least'],
  ['minScore', 'Peer score', '+', 'Peer score check, at least'],
  ['minChance', 'Chance of beating peers', '%+', 'Chance of beating peers check, at least']
]

export function Side(props: SideProps) {
  const { rows, shown, rule, filters, onRule, onFlip, onGoodOnly, onClear, onRankAll, onOpen, menuOf } = props
  const [tab, setTab] = useState<'ranked' | 'track'>('ranked')
  const count = (facet: Facet) => facetCounts(rows, filters, facet)
  const showing = showCounts(rows, filters)
  return (
    <aside className="lside mv" style={at(1)} aria-label="Filters">
      <div className="lbox">
        <div className="segc full" role="group" aria-label="What to show beside the list">
          <button type="button" className={tab === 'ranked' ? 'on' : undefined} aria-pressed={tab === 'ranked'} onClick={() => setTab('ranked')}>
            Ranked
          </button>
          <button type="button" className={tab === 'track' ? 'on' : undefined} aria-pressed={tab === 'track'} onClick={() => setTab('track')}>
            On track
          </button>
        </div>
        {tab === 'ranked' ? <Ranked shown={shown} onRankAll={onRankAll} onOpen={onOpen} menuOf={menuOf} /> : <OnTrack shown={shown} onOpen={onOpen} menuOf={menuOf} />}
      </div>
      <div className="lbox rule" role="group" aria-labelledby="log-rule">
        <p className="eyebrow" id="log-rule">
          ★ Good-pick consensus
        </p>
        <p className="lsub">A good pick meets at least</p>
        <div className="segc" role="group" aria-label="Checks that must agree">
          {[1, 2, 3, 4].map((n) => (
            <button key={n} type="button" className={rule.need === n ? 'on' : undefined} aria-pressed={rule.need === n} aria-label={`${n} of 4`} onClick={() => onRule({ ...rule, need: n })}>
              {n}
            </button>
          ))}
        </div>
        <p className="lsub">of these 4 checks</p>
        <p className="chk">
          <CheckIcon />
          Rated Buy
        </p>
        {SLIDERS.map(([key, label, unit, spoken]) => (
          <label key={key} className="chk">
            <CheckIcon />
            <span>
              {label}{' '}
              <b className="mono">
                {rule[key]}
                {unit}
              </b>
            </span>
            <input type="range" min={RULE_LIMITS[key][0]} max={RULE_LIMITS[key][1]} step={5} value={rule[key]} style={rangeFill(rule[key], RULE_LIMITS[key][0], RULE_LIMITS[key][1])} onChange={(e) => onRule({ ...rule, [key]: Number(e.target.value) })} aria-label={spoken} />
          </label>
        ))}
      </div>
      <div className="lbox opts">
        <fieldset>
          <legend className="eyebrow">Show</legend>
          {(
            [
              [false, 'All predictions', showing.all],
              [true, '★ Good picks only', showing.good]
            ] as const
          ).map(([good, label, n]) => (
            <label key={label} className={filters.goodOnly === good ? 'opt pickrow on' : 'opt pickrow'}>
              <input type="radio" name="logshow" checked={filters.goodOnly === good} onChange={() => onGoodOnly(good)} />
              <span>{label}</span>
              <em className="mono">{n}</em>
            </label>
          ))}
        </fieldset>
        <Options title="Rating" facet="ratings" options={[['Buy', 'Buy'], ['Hold', 'Hold'], ['Sell', 'Sell']]} filters={filters} counts={count('ratings')} onFlip={onFlip} />
        <Options title="Sector" facet="sectors" options={sectorsOf(rows).map((s) => [s, s])} filters={filters} counts={count('sectors')} onFlip={onFlip} />
        <Options title="Risk" facet="risks" options={RISKS.filter(([k]) => rows.some((r) => r.p.uncertainty === k))} filters={filters} counts={count('risks')} onFlip={onFlip} />
        <Options title="Grades" facet="grades" options={[['waiting', 'Waiting'], ['graded', 'Graded']]} filters={filters} counts={count('grades')} onFlip={onFlip} />
        <button className="link" type="button" disabled={!isFiltered(filters)} onClick={onClear}>
          Clear filters
        </button>
      </div>
    </aside>
  )
}
