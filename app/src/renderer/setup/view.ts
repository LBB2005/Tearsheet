// What the setup screen shows (first-run design item 31; one question at a time, design note of
// 16 Dec 2026), worked out in one pure function from the three state machines: which question is up
// (connect the AI, the price key, or the email and Start), what the foot says is done or still
// waiting, whether Start can be pressed and why not, and where the focus goes. pages/Setup.tsx
// only connects events to it.

import { versionNumber, type ToolKind, type ToolState, type ToolStatus } from '../../shared/tools'
import { emailFixed, emailUsable, type EmailMachine } from './state/email'
import { safetyView, type SafetyState, type SafetyView } from './state/safety'
import { checkerOf, phaseOf, signInWait, waitsOnPaste, writerOf, type ToolMachine, type ToolPhase } from './state/tool'
import { dataSentence, finishWaitLead, fixLabel, fixTitle, installTitle, planLabel, progressWords, signedInAs, signingWords, stateSentence, TOOL_TEXT, waitTool, WORDS } from './words'

// The price key: none yet, one that worked here, or one saved before.
export type KeyState = 'missing' | 'works' | 'saved'

export interface ToolInput {
  machine: ToolMachine
  // "Can't tell" has lasted 2 minutes: the card shows what was found, with Try again and Show log.
  waitedLong: boolean
  // Why the main process won't run a tool's steps (main/toolSteps.ts), from commandsFor: a too-old
  // copy installed another way, or a program path set for a test.
  blocked: Partial<Record<ToolKind, string>>
}

export interface SafetyInput {
  state: SafetyState | null
  // A full check already passed for the writing tool's version.
  alreadyPassed: boolean
  startError: string | null
  // The go-ahead was given and a check was asked for.
  started: boolean
}

export interface FocusInput {
  // Get a free key was pressed, and the window has just come back.
  backFromMassive: boolean
  // The person focused something else meanwhile.
  elsewhere: boolean
}

export interface Connected {
  kind: ToolKind
  // "Claude Code", and "Claude Max": which tool and plan will be used (Goal 6).
  name: string
  plan: string
  // "Signed in as you@x.com, Claude Max · 2.1.317", when it is pointed at.
  account: string
  // What each one does, when both are connected.
  role: 'writes' | 'checks' | null
}

export type AiAction = 'stop_sign_in' | 'open_sign_in' | 'paste' | 'show_command'

// The foot of the screen: what is done, and the sign-in that is still open while the question has
// moved on. A step that isn't done says nothing here: its question comes up by itself.
export interface FootView {
  ai: { state: 'done'; connected: Connected[] } | { state: 'busy'; words: string; actions: AiAction[] } | null
  // `change`: Use another key, and the email's Change, on the last screen only.
  key: { words: string; change: boolean } | null
  email: { value: string; change: boolean } | null
}

export type ConnectCard =
  // Neither tool is here: the three Install buttons, or the three paste commands.
  | { kind: 'pick'; mode: 'button' | 'paste' }
  | { kind: 'progress'; title: string; lines: string[] }
  // A state that isn't ready (CUJ 5): its title, its sentence and its one button, if it has one.
  | { kind: 'fix'; tool: ToolKind; state: ToolPhase; title: string; sentence: string; button: string | null; mode: 'button' | 'paste' }
  | { kind: 'checking'; tool: ToolKind; sentence: string; long: boolean; found: ToolStatus | null; other: ToolKind | null }
  | { kind: 'failed'; reason: string; kinds: ToolKind[]; mode: 'button' | 'paste' }

export interface ScreenView {
  writer: ToolKind
  phase: ToolPhase
  card: 'connect' | 'key' | 'finish'
  // How far along: 1 to 3, for the bars at the top; and the small line over the question.
  step: 1 | 2 | 3
  stepWords: string
  connect: ConnectCard | null
  // `asksEmail`: the last screen asks for the email before Start can be pressed.
  finish: { title: string; lead: string; asksEmail: boolean; data: string }
  // Why Start can't be pressed yet; null once it can.
  start: { enabled: boolean; reason: string | null }
  foot: FootView
  focus: 'key' | 'email' | null
  // The safety chip at the top right, once a check has been asked for or has passed before.
  chip: SafetyView | null
}

const CONNECT: ReadonlySet<ToolPhase> = new Set<ToolPhase>(['missing', 'installing', 'signed_out', 'too_old', 'api_key', 'free_plan', 'cant_tell', 'failed'])
const FIX: ReadonlySet<ToolPhase> = new Set<ToolPhase>(['signed_out', 'too_old', 'api_key', 'free_plan'])

function connectedLine(status: ToolStatus, role: Connected['role']): Connected {
  const version = versionNumber(status.version)
  return { kind: status.kind, name: TOOL_TEXT[status.kind].name, plan: planLabel(status), account: version ? `${signedInAs(status)} · ${version}` : signedInAs(status), role }
}

export function screenView(tool: ToolInput, key: KeyState, email: EmailMachine, safety: SafetyInput, focus: FocusInput, buttonOn: boolean, news = false): ScreenView {
  const m = tool.machine
  const writer = writerOf(m)
  const W = TOOL_TEXT[writer]
  const phase = phaseOf(m)
  const status = m.tools?.find((t) => t.kind === writer) ?? null
  const checker = phase === 'ready' ? checkerOf(m) : null
  const pasted = waitsOnPaste(m)
  const mode = buttonOn && !m.refused ? 'button' : 'paste'
  const picked = m.picked ?? [writer]
  const blocked = tool.blocked[writer] ?? null
  const ready = phase === 'ready'
  const keyIn = key !== 'missing'
  const emailOk = emailUsable(email)
  const fixed = emailFixed(email)

  // Which question.
  const card: ScreenView['card'] = CONNECT.has(phase) && !pasted ? 'connect' : keyIn ? 'finish' : 'key'
  const last = card === 'finish'

  // The foot's AI part: the connected tools, or the sign-in still open behind another question.
  let ai: FootView['ai'] = null
  if (ready && status) {
    const other = checker ? m.tools?.find((t) => t.kind === checker) : undefined
    const connected = [connectedLine(status, other ? 'writes' : null)]
    if (other) connected.push(connectedLine(other, 'checks'))
    ai = { state: 'done', connected }
  } else if (pasted) {
    ai = { state: 'busy', words: `Waiting for ${W.name}`, actions: ['show_command'] }
  } else if (phase === 'signing_in') {
    const actions: AiAction[] = ['stop_sign_in']
    const wait = signInWait(m)
    if (wait === 'slow' || wait === 'stuck') actions.push('open_sign_in')
    if (wait === 'stuck') actions.push('paste')
    ai = { state: 'busy', words: signingWords(picked), actions }
  }

  // The connect question.
  let connect: ConnectCard | null = null
  if (card === 'connect') {
    if (phase === 'missing') connect = { kind: 'pick', mode }
    else if (phase === 'installing') connect = { kind: 'progress', title: installTitle(picked), lines: m.progress.map(progressWords) }
    else if (phase === 'failed') connect = { kind: 'failed', reason: m.failure ?? '', kinds: picked, mode }
    else if (phase === 'cant_tell') {
      const otherKind: ToolKind = writer === 'claude' ? 'codex' : 'claude'
      const other = m.tools?.find((t) => t.kind === otherKind)?.state === 'ready' ? otherKind : null
      connect = { kind: 'checking', tool: writer, sentence: stateSentence(writer, 'cant_tell'), long: tool.waitedLong, found: status, other }
    } else if (FIX.has(phase)) {
      const state = phase as 'signed_out' | 'too_old' | 'api_key' | 'free_plan'
      const sentence = state === 'too_old' && blocked ? blocked : stateSentence(writer, state)
      const button = state === 'too_old' && blocked ? null : mode === 'button' ? fixLabel(writer, state) : WORDS.copyOpen
      connect = { kind: 'fix', tool: writer, state, title: fixTitle(writer, state), sentence, button, mode }
    }
  }

  // Start.
  const enabled = ready && keyIn && emailOk
  let reason: string | null = null
  if (!ready) reason = phase === 'missing' && !pasted ? 'Waiting for Claude Code or Codex' : waitTool(writer)
  else if (!keyIn) reason = WORDS.waitKey
  else if (!emailOk) reason = WORDS.addEmail

  // The last screen: the email if it isn't in, a wait if a sign-in is still open, then Start. While
  // the Claude sign-in is open nothing is asked: it fills the email in.
  const fillsIn = writer === 'claude' && !ready && email.state === 'none'
  const asksEmail = !fixed && !fillsIn
  const finish = {
    title: asksEmail ? WORDS.finishEmail : ready ? WORDS.finishReady : WORDS.finishWait,
    lead: asksEmail ? WORDS.emailLead : ready ? WORDS.finishReadyLead : finishWaitLead(writer),
    asksEmail,
    data: dataSentence({ writer, checker, installed: m.installed, news })
  }

  // Focus: back from massive.com onto the key field, if nothing else was focused; once the key
  // works, the email field, if it is empty or being changed.
  let to: ScreenView['focus'] = null
  if (card === 'key' && focus.backFromMassive && !focus.elsewhere) to = 'key'
  else if (last && asksEmail && (!email.value.trim() || email.state === 'editing')) to = 'email'

  const chipShown = safety.started || safety.alreadyPassed || safety.startError !== null || (safety.state !== null && safety.state.tool === writer)
  const chip = chipShown ? safetyView(safety.state, writer, safety.alreadyPassed, safety.startError) : null

  return {
    writer,
    phase,
    card,
    step: card === 'connect' ? 1 : last ? 3 : 2,
    stepWords: card === 'connect' ? WORDS.connectStep : last ? WORDS.finishStep : ready ? WORDS.keyStep : `While ${W.name} signs in`,
    connect,
    finish,
    start: { enabled, reason },
    foot: {
      ai,
      key: keyIn ? { words: key === 'works' ? WORDS.keyWorks : WORDS.keySaved, change: last } : null,
      // On the last screen an email still being typed is in its field, not here.
      email: (last ? fixed : emailOk) ? { value: email.value, change: last } : null
    },
    focus: to,
    chip
  }
}
