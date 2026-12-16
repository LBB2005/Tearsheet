// The list being put together on the New report page, as plain data (home/Composer.tsx draws it).
// Each addition (a company typed, a pasted list, a quick add, a Write it anyway) is a part with its
// own plan from the engine, so adding one more company never checks the others again. The parts read
// as one: every company once, as a chip in the box, with what would be written, what was left out
// and why, and how each is sent when the line starts.

import type { LineItem, LinePlan, LineSkip, LineState } from '../../shared/protocol'
import { asksFor, isUpdate, severalMatch, skipTicker, type Existing, type PlanAsk } from './line'

export interface Part {
  id: number
  ask: PlanAsk
  // Write it anyway: a full report, whatever is picked for companies that have one.
  full?: boolean
  // The engine's answer, or null while it checks.
  plan: LinePlan | null
}

export const GROUP_LABEL: Record<NonNullable<PlanAsk['group']>, string> = {
  all: 'All S&P 500',
  sector: 'One sector',
  rest: 'Never researched',
  watchlist: 'Your watchlist',
  peers: 'Peers of your reports',
  out_of_date: 'Out of date'
}

// What the part is checked and sent as, given what is picked for companies with a report.
export const partExisting = (part: Pick<Part, 'ask' | 'full'>, existing: Existing): Existing => (part.full ? 'full' : asksFor(part.ask, existing))

// Out of date only ever updates and Write it anyway is always a full report, so neither follows
// the choice.
export const follows = (part: Part): boolean => !part.full && part.ask.group !== 'out_of_date'

// A chip in the box: a company to be written (in), left out (out), not found (missing), or being
// checked (checking).
export interface Token {
  // Stays the same from being checked to its answer, so the chip doesn't come in twice.
  key: string
  part: number
  ticker: string
  name: string
  state: 'in' | 'out' | 'missing' | 'checking'
}

// The few words on the chip of a company left out.
const OUT_NAME: Record<LineSkip['kind'], string> = {
  unknown: 'Not found',
  unchecked: 'Not checked',
  recent: 'Has a report',
  has_report: 'Has a report',
  up_to_date: 'Up to date',
  in_line: 'In the line',
  twice: 'Listed twice',
  no_report: 'No report yet'
}

export interface Batch {
  tickers: string[]
  existing: Existing
}

export interface Composed {
  tokens: Token[]
  // The parts' plans as one: every company once.
  plan: LinePlan
  // How the companies are sent, in the order they were added.
  batches: Batch[]
  // Some part follows the choice for companies that have a report, and some company has one.
  choice: boolean
}

const upper = (s: string) => s.trim().toUpperCase()

// The same company twice, or one taken back out (×), is dropped here. `removed`: the companies and
// the words taken out, in capitals.
export function composed(parts: Part[], removed: ReadonlySet<string>, existing: Existing, line: LineState): Composed {
  const tokens: Token[] = []
  const items: LineItem[] = []
  const skipped: LineSkip[] = []
  const batches: Batch[] = []
  const slots = new Map<string, number>()
  // A company Write it anyway asked for is no longer left out, from the moment it is asked.
  const anyway = new Set(parts.filter((p) => p.full).flatMap((p) => (p.ask.queries ?? []).map(upper)))
  const seen = new Set<string>()
  let hasReport = false

  for (const part of parts) {
    const queries = part.ask.queries ?? []
    if (!part.plan) {
      if (part.ask.group) tokens.push({ part: part.id, key: `${part.id}`, ticker: part.ask.sector ?? GROUP_LABEL[part.ask.group], name: 'Checking…', state: 'checking' })
      for (const [i, q] of queries.entries()) if (!removed.has(upper(q))) tokens.push({ part: part.id, key: `${part.id}:${i}`, ticker: q, name: 'Checking…', state: 'checking' })
      continue
    }
    const how = partExisting(part, existing)
    const found = new Map(part.plan.items.map((item) => [item.ticker, item]))
    const left = part.plan.skipped.filter((skip) => skip.kind !== 'twice')
    if (follows(part) && (part.plan.items.some(isUpdate) || left.some((s) => s.kind === 'up_to_date' || s.kind === 'has_report' || s.kind === 'recent' || s.kind === 'unchecked'))) hasReport = true

    const takeItem = (item: LineItem, key: string = item.ticker) => {
      const ticker = upper(item.ticker)
      found.delete(item.ticker)
      if (removed.has(ticker) || seen.has(ticker)) return
      seen.add(ticker)
      items.push(item)
      tokens.push({ part: part.id, key: `${part.id}:${key}`, ticker: item.ticker, name: item.name, state: 'in' })
      const last = batches.find((b) => b.existing === how)
      if (last) last.tickers.push(item.ticker)
      else batches.push({ tickers: [item.ticker], existing: how })
    }
    const takeSkip = (skip: LineSkip, key: string = skip.query) => {
      const ticker = skipTicker(skip)
      if (removed.has(upper(ticker)) || removed.has(upper(skip.query)) || seen.has(upper(ticker)) || (!part.full && anyway.has(upper(ticker)))) return
      seen.add(upper(ticker))
      skipped.push(skip)
      const kind = skip.kind ?? 'unknown'
      tokens.push({ part: part.id, key: `${part.id}:${key}`, ticker, name: severalMatch(skip) ? 'More than one match' : OUT_NAME[kind], state: kind === 'unknown' ? 'missing' : 'out' })
    }
    // Typed companies keep the order they were typed in; a quick add's come as the engine gives
    // them, with the ones left out after.
    for (const [i, q] of (part.ask.group ? [] : queries).entries()) {
      const item = found.get(upper(q)) ?? (queries.length === 1 ? part.plan.items[0] : undefined)
      const at = left.findIndex((skip) => upper(skip.query) === upper(q))
      if (item) takeItem(item, `${i}`)
      else if (at >= 0) takeSkip(left.splice(at, 1)[0], `${i}`)
    }
    for (const item of [...found.values()]) takeItem(item)
    for (const skip of left) takeSkip(skip)
    for (const slot of part.plan.next_slots ?? []) slots.set(slot.day, (slots.get(slot.day) ?? 0) + slot.count)
  }
  const next_slots = [...slots].sort(([a], [b]) => a.localeCompare(b)).map(([day, count]) => ({ day, count }))
  return { tokens, plan: { items, skipped, line, next_slots }, batches, choice: hasReport || (existing !== 'update' && parts.some(follows)) }
}

// Whether Write it anyway would do something for a company left out: it has a report that is recent,
// up to date, or left out by choice.
export const canWriteAnyway = (skip: LineSkip): boolean => skip.kind === 'recent' || skip.kind === 'has_report' || skip.kind === 'up_to_date'
