// What the New report page's globe shows (home/Globe.tsx draws it), and the few words under it.
// The page says it from what is under the cursor, in the box or being written.

import type { GroupCompany, LineGroups } from '../../shared/protocol'
import { calls } from '../../shared/pace'
import type { PlanAsk } from './line'
import { runStep, stageOf, TOTAL, type RunState } from './run'

export type Scene =
  // The whole S&P 500, turning. Companies with a report have their rating's colour.
  | { kind: 'rest' }
  // Some of the companies, lit where they are: a list pointed at, or the companies in the box.
  | { kind: 'some'; tickers: string[]; sector?: string }
  // The sectors are being picked from, `on` the one pointed at.
  | { kind: 'sectors'; on: string | null }
  // A company found while typing, with the other matches.
  | { kind: 'found'; ticker: string; among: string[] }
  // Nothing matches what is typed.
  | { kind: 'none' }
  // One company up close, with the largest of the companies it is compared with.
  | { kind: 'one'; ticker: string }
  // A report being written, a picture for each stage; `part` of `of` done.
  | { kind: 'run'; ticker: string; stage: number; part: number; of: number; stopped: 'no' | 'hold' | 'bad' }
  // Written: the dots spell the rating.
  | { kind: 'done'; ticker: string; rating: string }

const REST: Scene = { kind: 'rest' }

// The companies a quick add stands for.
export function membersOf(groups: LineGroups | null, ask: Pick<PlanAsk, 'group' | 'sector'>): string[] {
  const all = groups?.companies ?? []
  const { group, sector } = ask
  const inIt = (c: GroupCompany) => (group === 'all' ? true : group === 'sector' ? c.sector === sector : group !== undefined && c.groups.includes(group))
  return all.filter(inIt).map((c) => c.ticker)
}

// A list as a scene: its sector faces you when it is one, and an empty list is the whole globe.
export function listScene(groups: LineGroups | null, ask: Pick<PlanAsk, 'group' | 'sector'>): Scene {
  const tickers = membersOf(groups, ask)
  if (tickers.length === 0) return REST
  return { kind: 'some', tickers, ...(ask.group === 'sector' ? { sector: ask.sector } : {}) }
}

// The companies in the box: one that was typed or picked is shown up close, several are lit. A list
// of one is still a list, so the globe stays as it is.
export function boxScene(tickers: string[], sector?: string, typed = true): Scene {
  if (tickers.length === 0) return REST
  return tickers.length === 1 && typed ? { kind: 'one', ticker: tickers[0] } : { kind: 'some', tickers, ...(sector ? { sector } : {}) }
}

// A run, from what the engine has counted: nothing is shown as done that it hasn't said is done.
export function runScene(run: RunState, ready: boolean): Scene {
  if (!run.ticker) return REST
  const step = runStep(run, ready)
  const t = run.tally
  if (step === TOTAL) return t?.rating ? { kind: 'done', ticker: run.ticker, rating: t.rating } : { kind: 'one', ticker: run.ticker }
  const stage = stageOf(step)
  const stopped = !run.failure ? 'no' : run.failure.code === 'USAGE_LIMIT' ? 'hold' : 'bad'
  const { ticker } = run
  const at = (part: number, of: number): Scene => ({ kind: 'run', ticker, stage, part, of, stopped })
  if (stage === 0) return at([t?.prices, t?.facts, t?.filings, t?.rates, t?.insider].filter((x) => x !== null && x !== undefined && x !== false).length, 5)
  if (stage === 1) return at(5, 5)
  const counted = calls(t, stage === 2 ? 'extract' : stage === 3 ? 'narrate' : 'verify')
  return at(counted?.done ?? 0, counted?.total ?? 0)
}

const n = (x: number) => x.toLocaleString('en-US')
const plural = (x: number, one: string, many = `${one}s`) => `${n(x)} ${x === 1 ? one : many}`

// The words under the globe, and how much of the S&P 500 the gauge round it lights.
export function caption(scene: Scene, companies: readonly GroupCompany[], reports: number): { text: string; share: number } {
  const all = companies.length
  const some = (k: number) => ({ text: `${n(k)} of ${n(all)} companies`, share: all ? k / all : 0 })
  switch (scene.kind) {
    case 'some':
      return some(scene.tickers.length)
    case 'none':
      return { text: 'No match', share: 0 }
    case 'found':
      return { text: companies.find((c) => c.ticker === scene.ticker)?.sector ?? '', share: 1 / Math.max(1, all) }
    case 'one':
      return { text: '', share: 0 }
    case 'run':
      if (scene.of === 0 || scene.stage < 2) return { text: '', share: 0 }
      if (scene.stage === 2) return { text: `${n(scene.part)} of ${plural(scene.of, 'AI read')} done`, share: 0 }
      return { text: `${n(scene.part)} of ${plural(scene.of, 'section')} ${scene.stage === 3 ? 'written' : 'checked'}`, share: 0 }
    case 'done':
      return { text: '', share: 0 }
    case 'sectors':
      if (scene.on) return some(companies.filter((c) => c.sector === scene.on).length)
    // falls through
    default:
      return reports > 0 ? { text: `${n(reports)} of ${n(all)} have a report`, share: all ? reports / all : 0 } : { text: `${n(all)} companies`, share: 0 }
  }
}

