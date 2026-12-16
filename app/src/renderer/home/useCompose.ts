// The companies being put together on the New report page (home/compose.ts): asking the engine for
// each addition's plan, taking a company back out, and the choice for companies that already have a
// report, which asks again. While a plan checks SEC's filing list for each company with a report,
// the engine's plan_progress notes say how far it has got.

import { useCallback, useEffect, useMemo, useRef, useState } from 'react'

import type { LinePlan, LineState, PlanProgress } from '../../shared/protocol'
import { composed, follows, partExisting, type Part, type Token } from './compose'
import type { Existing, PlanAsk } from './line'

const EMPTY: LineState = { waiting: [], writing: null, finished: [], paused: null, typical: null }
const upper = (s: string) => s.trim().toUpperCase()

export function useCompose(line: LineState | null) {
  const [parts, setParts] = useState<Part[]>([])
  const [removed, setRemoved] = useState<ReadonlySet<string>>(new Set())
  const [existing, setExisting] = useState<Existing>('update')
  const [why, setWhy] = useState<string | null>(null)
  const [asking, setAsking] = useState(0)
  const [progress, setProgress] = useState<PlanProgress | null>(null)
  // The line as the newest answer gave it, with the usual time of a report and the usage reset.
  const [answered, setAnswered] = useState<LineState | null>(null)
  const ids = useRef(0)
  // Clear starts a new list: an answer that comes for the old one is dropped.
  const list = useRef(0)
  // Plans under way, so their progress notes count; any other check's (the Start's own) don't.
  const under = useRef(0)

  useEffect(
    () =>
      window.tearsheet.onNotification((note) => {
        if (note.method !== 'plan_progress' || under.current === 0) return
        const { done, total } = note.params as Partial<PlanProgress>
        if (typeof done === 'number' && typeof total === 'number') setProgress({ done, total })
      }),
    []
  )

  const planOf = async (part: Part, choice: Existing): Promise<{ plan: LinePlan | null; why: string }> => {
    under.current++
    setAsking((n) => n + 1)
    const reply = await window.tearsheet.planLine(part.ask.queries ?? [], { group: part.ask.group, sector: part.ask.sector, existing: partExisting(part, choice) })
    under.current--
    setAsking((n) => n - 1)
    if (under.current === 0) setProgress(null)
    if (reply.ok && reply.result) setAnswered(reply.result.line)
    return { plan: reply.ok && reply.result ? reply.result : null, why: reply.error?.message || 'The companies couldn’t be checked.' }
  }

  const add = async (ask: PlanAsk, full = false) => {
    const part: Part = { id: ++ids.current, ask, plan: null, ...(full ? { full } : {}) }
    const mine = list.current
    // A company taken out and then added again is back.
    const back = (names: string[]) => setRemoved((r) => (names.some((n) => r.has(upper(n))) ? new Set([...r].filter((t) => !names.some((n) => upper(n) === t))) : r))
    setWhy(null)
    back(ask.queries ?? [])
    setParts((ps) => [...ps, part])
    const answer = await planOf(part, existing)
    if (mine !== list.current) return
    if (!answer.plan) {
      setParts((ps) => ps.filter((p) => p.id !== part.id))
      setWhy(answer.why)
      return
    }
    const plan = answer.plan
    back(plan.items.map((item) => item.ticker))
    setParts((ps) => ps.map((p) => (p.id === part.id ? { ...p, plan } : p)))
  }

  // What becomes of companies that have a report. A check that fails says why, and the list stays
  // as it was.
  const choose = async (next: Existing) => {
    if (next === existing) return
    const before = existing
    const mine = list.current
    const asked = parts.filter(follows)
    setExisting(next)
    setWhy(null)
    const answers = await Promise.all(asked.map((part) => planOf(part, next)))
    if (mine !== list.current) return
    const failed = answers.find((a) => !a.plan)
    if (failed) {
      setExisting(before)
      setWhy(failed.why)
      return
    }
    setParts((ps) =>
      ps.map((p) => {
        const plan = answers[asked.findIndex((a) => a.id === p.id)]?.plan
        return plan ? { ...p, plan } : p
      })
    )
  }

  const clear = useCallback(() => {
    list.current++
    setParts([])
    setRemoved(new Set())
    setExisting('update')
    setWhy(null)
  }, [])

  const all = useMemo(() => composed(parts, removed, existing, answered ?? line ?? EMPTY), [parts, removed, existing, answered, line])

  // × on a chip: a company leaves the list; one still being checked takes its check with it. Once
  // the last one is gone, the list starts again from nothing.
  const remove = (token: Token) => {
    if (all.tokens.length <= 1) return clear()
    setWhy(null)
    if (token.state === 'checking') setParts((ps) => ps.filter((p) => p.id !== token.part))
    else setRemoved((r) => new Set([...r, upper(token.ticker)]))
  }

  return {
    ...all,
    // Just companies typed or picked, no group.
    typed: parts.every((p) => !p.ask.group),
    existing,
    checking: asking > 0,
    progress,
    why,
    setWhy,
    add,
    choose,
    remove,
    clear
  }
}
