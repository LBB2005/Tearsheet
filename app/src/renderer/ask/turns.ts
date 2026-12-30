// One question and its answer on the Ask page (a turn), as pure data: how it starts, what each of
// the engine's notes does to it (ask_step, ask_line, ask_struck, ask_cleared, ask_done), and how a
// saved one opens. useAsk.ts holds the turns; Answer.tsx and Working.tsx draw them.

import type { AskAnswer, AskBlock, AskLine, AskSource, ChatMessage } from '../../shared/protocol'

export type Mode = 'fast' | 'depth'

// A question as the engine takes it, kept so it can be asked again the same way.
export interface Asked {
  question: string
  mode: Mode
  skill?: string
  ciks?: number[]
}

export interface Step {
  name: string
  words: string
  // When it began and ended, on this window's clock (ms).
  at: number
  end: number | null
}

export interface Turn {
  // This window's own name for it: the engine's id comes only with its reply.
  key: string
  id: string | null
  chatId: string | null
  // The question as it is shown: a ready-made one names its companies.
  shown: string
  asked: Asked
  running: boolean
  steps: Step[]
  startedAt: number
  // How long it took; null for one opened from the saved chats, which don't keep it.
  secs: number | null
  lines: (AskLine | undefined)[]
  sources: Record<string, AskSource>
  blocks: Record<string, AskBlock>
  answer: AskAnswer | null
  error: string | null
}

// Each step while it is under way, and once it is done. In depth's downloads say their own words.
const WORDS: Record<string, { now?: string; done: string }> = {
  understand: { now: 'Working out what to look up', done: 'Worked out what to look up' },
  download: { done: 'Checked SEC for new filings' },
  look: { now: 'Reading your saved data', done: 'Read your saved data' },
  write: { now: 'Writing the answer', done: 'Wrote the answer' },
  check: { now: 'Checking against the filings', done: 'Checked against the filings' }
}

export const doneWords = (step: Step) => WORDS[step.name]?.done ?? step.words

// "8s", "1m 5s"; nothing before the first second is up.
export function took(ms: number): string {
  const s = Math.round(ms / 1000)
  if (s < 1) return ''
  return s < 60 ? `${s}s` : `${Math.floor(s / 60)}m ${s % 60}s`
}

export function startTurn(key: string, shown: string, asked: Asked, chatId: string | null, at: number): Turn {
  return {
    key,
    id: null,
    chatId,
    shown,
    asked,
    running: true,
    steps: [{ name: 'understand', words: WORDS.understand.now!, at, end: null }],
    startedAt: at,
    secs: null,
    lines: [],
    sources: {},
    blocks: {},
    answer: null,
    error: null
  }
}

export function stepTo(turn: Turn, name: string, text: string, at: number): Turn {
  const words = WORDS[name]?.now ?? `${text}…`
  const last = turn.steps.at(-1)
  if (last?.name === name) return { ...turn, steps: [...turn.steps.slice(0, -1), { ...last, words }] }
  return { ...turn, steps: [...turn.steps.map((s) => (s.end === null ? { ...s, end: at } : s)), { name, words, at, end: null }] }
}

export const byId = <T extends { id: string }>(list: T[]): Record<string, T> => Object.fromEntries(list.map((x) => [x.id, x]))

// The answer as it ended, which replaces what was shown on the way.
function withAnswer(turn: Turn, answer: AskAnswer): Turn {
  return { ...turn, running: false, lines: answer.lines, sources: byId(answer.sources), blocks: byId(answer.blocks), answer }
}

export function endTurn(turn: Turn, answer: AskAnswer, message: string | null, at: number): Turn {
  return { ...withAnswer(turn, answer), secs: Math.round((at - turn.startedAt) / 1000), error: answer.error ?? message }
}

// It never got an answer: the engine refused the question, or stopped.
export const failTurn = (turn: Turn, error: string): Turn => ({ ...turn, running: false, error })

export interface AskNote {
  method: string
  params: Record<string, unknown>
}

// What a note does to the question being answered. A note it can't use changes nothing.
export function applyAskNote(turn: Turn, note: AskNote, at: number): Turn {
  const p = note.params as Record<string, never>
  switch (note.method) {
    case 'ask_step':
      return stepTo(turn, p.step, p.text, at)
    case 'ask_line': {
      const line = p.line as AskLine
      const lines = [...turn.lines]
      lines[line.n - 1] = line
      const block = p.block as AskBlock | null
      return { ...turn, lines, sources: { ...turn.sources, ...byId(p.sources as AskSource[]) }, blocks: block ? { ...turn.blocks, [block.id]: block } : turn.blocks }
    }
    case 'ask_struck': {
      // Its place is kept: a corrected line with the same number may follow.
      const n = p.n as number
      return { ...turn, lines: turn.lines.map((l, i) => (i === n - 1 && l ? { ...l, kind: 'gap', text: '' } : l)) }
    }
    case 'ask_cleared':
      return { ...turn, lines: [] }
    case 'ask_done':
      return endTurn(turn, p.answer as AskAnswer, p.status === 'done' ? null : (p.message as string | null), at)
    default:
      return turn
  }
}

// A saved question, as it was shown. One still being answered carries on from the notes to come.
export function savedTurn(m: ChatMessage, chatId: string, at: number): Turn {
  const asked: Asked = { question: m.skill ? (m.subject ?? '') : m.question, mode: m.mode, ...(m.skill ? { skill: m.skill, ciks: m.companies } : {}) }
  const turn = { ...startTurn(m.message_id, m.question, asked, chatId, at), id: m.message_id }
  if (m.answer) return { ...withAnswer(turn, m.answer), steps: [], error: m.answer.error }
  return m.status === 'running' ? turn : { ...turn, running: false, steps: [] }
}
