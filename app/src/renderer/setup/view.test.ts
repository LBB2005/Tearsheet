// screenView (first-run design item 31; one question at a time, 16 Dec 2026): each tool state's
// question, what the foot says, Start and its reason, where the focus goes, and the safety chip.

import { describe, expect, it } from 'vitest'

import type { InstallProgress } from '../../shared/install'
import { toolFlags, type ToolKind, type ToolState, type ToolStatus } from '../../shared/tools'
import { emailReducer, emailStart, type EmailEvent } from './state/email'
import { safetyStarted } from './state/safety'
import { toolReducer, toolStart, type ToolEvent, type ToolMachine } from './state/tool'
import { screenView, type FocusInput, type KeyState, type SafetyInput } from './view'

const tool = (kind: ToolKind, state: ToolState, over: Partial<ToolStatus> = {}): ToolStatus => ({
  kind,
  name: kind === 'claude' ? 'Claude Code' : 'Codex',
  path: state === 'missing' ? null : `/Users/me/.local/bin/${kind}`,
  version: state === 'missing' ? null : kind === 'claude' ? '2.1.317 (Claude Code)' : 'codex-cli 0.165.0',
  reason: null,
  state,
  ...toolFlags(state),
  plan: kind === 'claude' && state === 'ready' ? 'max' : null,
  email: kind === 'claude' && state === 'ready' ? 'you@example.com' : null,
  ...over
})
const machine = (claude: ToolState, codex: ToolState, events: ToolEvent[] = []): ToolMachine =>
  [{ type: 'tools', tools: [tool('claude', claude), tool('codex', codex)] } as ToolEvent, ...events].reduce(toolReducer, toolStart())
const p = (t: ToolKind, step: InstallProgress['step'], status: InstallProgress['status'], reason?: string): ToolEvent => ({ type: 'progress', progress: { tool: t, step, status, reason } })
const email = (...events: EmailEvent[]) => events.reduce(emailReducer, emailStart())
const SAFETY: SafetyInput = { state: null, alreadyPassed: false, startError: null, started: false }
const FOCUS: FocusInput = { backFromMassive: false, elsewhere: false }

function view(m: ToolMachine, o: { key?: KeyState; email?: ReturnType<typeof email>; buttonOn?: boolean; long?: boolean; blocked?: Partial<Record<ToolKind, string>>; safety?: SafetyInput; focus?: FocusInput; news?: boolean } = {}) {
  return screenView({ machine: m, waitedLong: o.long ?? false, blocked: o.blocked ?? {} }, o.key ?? 'missing', o.email ?? email(), o.safety ?? SAFETY, o.focus ?? FOCUS, o.buttonOn ?? true, o.news ?? false)
}

describe('each tool state’s question, and the foot’s AI part', () => {
  it('missing: the Install buttons, or the paste command when the button is off', () => {
    const v = view(machine('missing', 'missing'))
    expect(v.card).toBe('connect')
    expect(v.connect).toEqual({ kind: 'pick', mode: 'button' })
    expect([v.step, v.stepWords]).toEqual([1, 'Step 1 of 3'])
    // Nothing is done yet, so the foot is empty.
    expect(v.foot).toEqual({ ai: null, key: null, email: null })
    expect(view(machine('missing', 'missing'), { buttonOn: false }).connect).toEqual({ kind: 'pick', mode: 'paste' })
    expect(view(machine('missing', 'missing', [{ type: 'pick', kinds: ['claude'] }, { type: 'result', result: { outcome: 'refused' } }])).connect).toEqual({ kind: 'pick', mode: 'paste' })
    expect(v.start).toEqual({ enabled: false, reason: 'Waiting for Claude Code or Codex' })
  })

  it('missing, after the copy to Terminal worked: the key question, and "Waiting for Claude Code" with Show the command again', () => {
    const v = view(machine('missing', 'missing', [{ type: 'copied', kinds: ['claude'] }]), { buttonOn: false })
    expect(v.card).toBe('key')
    expect(v.foot.ai).toEqual({ state: 'busy', words: 'Waiting for Claude Code', actions: ['show_command'] })
    expect([v.step, v.stepWords]).toEqual([2, 'While Claude Code signs in'])
    expect(v.start.reason).toBe('Waiting for Claude Code to sign in')
  })

  it('installing: the connect question with the progress words, and nothing in the foot', () => {
    const v = view(machine('missing', 'missing', [{ type: 'pick', kinds: ['claude', 'codex'] }, p('claude', 'install', 'downloading'), p('claude', 'install', 'installing')]))
    expect(v.card).toBe('connect')
    expect(v.connect).toEqual({ kind: 'progress', title: 'Installing Claude Code and Codex', lines: ['Downloading the Claude Code installer from claude.ai', 'Installing Claude Code'] })
    expect(v.foot.ai).toBeNull()
    expect(view(machine('missing', 'missing', [{ type: 'pick', kinds: ['codex'] }])).connect).toMatchObject({ title: 'Installing Codex' })
  })

  it('signing in: the question moves on; the foot offers Stop, then the sign-in page at slow, and the paste command at stuck', () => {
    let m = machine('missing', 'missing', [{ type: 'pick', kinds: ['claude'] }, p('claude', 'signIn', 'opening_browser')])
    let v = view(m)
    expect(v.card).toBe('key')
    expect(v.foot.ai).toEqual({ state: 'busy', words: 'Waiting for you to sign in, in your browser.', actions: ['stop_sign_in'] })
    m = toolReducer(m, p('claude', 'signIn', 'slow'))
    expect(view(m).foot.ai).toMatchObject({ actions: ['stop_sign_in', 'open_sign_in'] })
    m = toolReducer(m, p('claude', 'signIn', 'stuck'))
    v = view(m, { key: 'works' })
    expect(v.foot.ai).toMatchObject({ actions: ['stop_sign_in', 'open_sign_in', 'paste'] })
    expect(v.card).toBe('finish')
    expect(v.start).toEqual({ enabled: false, reason: 'Waiting for Claude Code to sign in' })
  })

  it('signed out, too old, an API key and a free plan: a title, the CUJ 5 sentence and its one button, or the paste command', () => {
    const cases: [ToolKind, ToolState, string, string, string][] = [
      ['claude', 'signed_out', 'Sign in to Claude Code', 'Claude Code is signed out.', 'Sign in to Claude Code'],
      ['claude', 'too_old', 'Update Claude Code', 'This Claude Code is too old for Tearsheet.', 'Update Claude Code'],
      ['claude', 'api_key', 'Use your Claude plan', 'This sign-in uses an API key. Tearsheet runs on your Claude plan.', 'Sign in with your Claude account'],
      ['claude', 'free_plan', 'You need a paid Claude plan', 'Claude Code needs a paid Claude plan, like Pro or Max.', 'Sign in again'],
      ['codex', 'signed_out', 'Sign in to Codex', 'Codex is signed out.', 'Sign in to Codex'],
      ['codex', 'api_key', 'Use your ChatGPT plan', "This Codex sign-in doesn’t use your ChatGPT plan. Signing in with ChatGPT replaces it for all your Codex use, not only Tearsheet’s.", 'Sign in with ChatGPT']
    ]
    for (const [kind, state, title, sentence, button] of cases) {
      const m = kind === 'claude' ? machine(state, 'missing') : machine('missing', state)
      const v = view(m)
      expect(v.card).toBe('connect')
      expect(v.connect).toEqual({ kind: 'fix', tool: kind, state, title, sentence, button, mode: 'button' })
      expect(v.foot.ai).toBeNull()
      expect(view(m, { buttonOn: false }).connect).toMatchObject({ button: 'Copy and open Terminal', mode: 'paste' })
    }
  })

  it('too old, installed another way: the reason, and no button', () => {
    const reason = 'This Claude Code was installed another way (/opt/homebrew/bin). Update it the way you installed it.'
    const v = view(machine('too_old', 'missing'), { blocked: { claude: reason } })
    expect(v.connect).toMatchObject({ kind: 'fix', sentence: reason, button: null })
  })

  it('can’t tell: checking, then after 2 minutes what was found, and the other tool when it is ready', () => {
    const m = [{ type: 'tools', tools: [tool('claude', 'cant_tell'), tool('codex', 'ready')] } as ToolEvent].reduce(toolReducer, toolStart('claude'))
    let v = view(m)
    expect(v.card).toBe('connect')
    expect(v.connect).toMatchObject({ kind: 'checking', tool: 'claude', sentence: 'Checking your Claude sign-in…', long: false, other: 'codex' })
    expect(v.foot.ai).toBeNull()
    v = view(m, { long: true })
    expect(v.connect).toMatchObject({ long: true, found: { path: '/Users/me/.local/bin/claude' } })
    expect(view(machine('cant_tell', 'signed_out')).connect).toMatchObject({ other: null })
    // Before the first read.
    expect(view(toolStart()).connect).toMatchObject({ kind: 'checking', found: null })
  })

  it('failed: the reason, Try again and the paste command', () => {
    const m = machine('missing', 'missing', [{ type: 'pick', kinds: ['codex'] }, p('codex', 'install', 'failed', 'The download failed.'), { type: 'result', result: { outcome: 'failed' } }])
    const v = view(m)
    expect(v.connect).toEqual({ kind: 'failed', reason: 'The download failed.', kinds: ['codex'], mode: 'button' })
  })

  it('ready: the key question until the key works, then the last screen; the connected tools and their plans, two with both', () => {
    let v = view(machine('ready', 'missing'))
    expect(v.card).toBe('key')
    expect([v.step, v.stepWords]).toEqual([2, 'Step 2 of 3'])
    expect(v.foot.ai).toEqual({ state: 'done', connected: [{ kind: 'claude', name: 'Claude Code', plan: 'Claude Max', account: 'Signed in as you@example.com, Claude Max · 2.1.317', role: null }] })
    v = view(machine('ready', 'ready'), { key: 'saved' })
    expect(v.card).toBe('finish')
    expect([v.step, v.stepWords]).toEqual([3, 'Step 3 of 3'])
    expect(v.foot.ai).toEqual({
      state: 'done',
      connected: [
        { kind: 'claude', name: 'Claude Code', plan: 'Claude Max', account: 'Signed in as you@example.com, Claude Max · 2.1.317', role: 'writes' },
        { kind: 'codex', name: 'Codex', plan: 'ChatGPT plan', account: 'Signed in with ChatGPT · 0.165.0', role: 'checks' }
      ]
    })
    expect(v.finish.data).toContain('Codex checks each draft on your ChatGPT plan')
    // No version read: the account alone.
    const noVersion = [{ type: 'tools', tools: [tool('claude', 'ready', { version: null }), tool('codex', 'missing')] } as ToolEvent].reduce(toolReducer, toolStart())
    expect(view(noVersion).foot.ai).toMatchObject({ connected: [{ account: 'Signed in as you@example.com, Claude Max' }] })
  })
})

describe('the rest of the foot', () => {
  it('the price key once it is in, with Use another key on the last screen only', () => {
    const m = machine('ready', 'missing')
    expect(view(m).foot.key).toBeNull()
    expect(view(m, { key: 'works' }).foot.key).toEqual({ words: 'Massive key works', change: true })
    expect(view(machine('missing', 'missing'), { key: 'saved' }).foot.key).toEqual({ words: 'Massive key saved', change: false })
  })

  it('the email once it is in, with Change on the last screen only; one still being typed stays in its field', () => {
    const m = machine('ready', 'missing')
    expect(view(m).foot.email).toBeNull()
    const suggested = email({ type: 'suggest', email: 'you@example.com' })
    expect(view(m, { email: suggested }).foot.email).toEqual({ value: 'you@example.com', change: false })
    expect(view(m, { key: 'works', email: suggested }).foot.email).toEqual({ value: 'you@example.com', change: true })
    const typed = email({ type: 'type', value: 'me@x.com' })
    expect(view(m, { key: 'works', email: typed }).foot.email).toBeNull()
    // Back on the key question, the typed one is kept and shown.
    expect(view(m, { email: typed }).foot.email).toEqual({ value: 'me@x.com', change: false })
    expect(view(m, { email: email({ type: 'type', value: 'me@x' }) }).foot.email).toBeNull()
  })
})

describe('Start', () => {
  it('needs the tool ready, the key and an email, and says which is missing', () => {
    const m = machine('ready', 'missing')
    expect(view(m).start).toEqual({ enabled: false, reason: 'Waiting for your Massive key' })
    expect(view(m, { key: 'works' }).start).toEqual({ enabled: false, reason: 'Add your email' })
    const ok = view(m, { key: 'works', email: email({ type: 'suggest', email: 'you@example.com' }) })
    expect(ok.start).toEqual({ enabled: true, reason: null })
    expect(ok.finish).toMatchObject({ title: 'You’re ready', asksEmail: false })
    expect(view(m, { key: 'works', email: email({ type: 'type', value: 'me@x.com' }) }).finish).toMatchObject({ title: 'Last thing: your email', asksEmail: true })
    expect(view(m, { key: 'works', email: email({ type: 'type', value: 'me@x.com' }, { type: 'refused', problem: 'No.' }) }).start).toEqual({ enabled: false, reason: 'Add your email' })
  })

  it('never says ready while a sign-in is open, and asks for no email the Claude sign-in will fill in', () => {
    const waiting = (kind: ToolKind) => machine('signed_out', 'signed_out', [{ type: 'pick', kinds: [kind] }, p(kind, 'signIn', 'opening_browser')])
    const claude = view(waiting('claude'), { key: 'works' })
    expect(claude.finish).toMatchObject({ title: 'Almost there', lead: 'Finish signing in to Claude Code, and you can start.', asksEmail: false })
    expect(claude.start).toEqual({ enabled: false, reason: 'Waiting for Claude Code to sign in' })
    expect(claude.focus).toBeNull()
    // Codex doesn't share an email, so there is no point in waiting to ask.
    expect(view(waiting('codex'), { key: 'works' }).finish).toMatchObject({ title: 'Last thing: your email', asksEmail: true })
    expect(view(waiting('codex'), { key: 'works', email: email({ type: 'saved', email: 'me@x.com' }) }).finish.title).toBe('Almost there')
    // Signed in, with no email in the status: now it is asked for.
    expect(view(machine('ready', 'missing'), { key: 'works' })).toMatchObject({ finish: { asksEmail: true }, focus: 'email' })
  })

  it('says where data goes, with the install scripts only when Install ran, and the news sites only when the setting is on', () => {
    const m = machine('ready', 'missing', [{ type: 'pick', kinds: ['claude'] }, p('claude', 'install', 'downloading'), { type: 'result', result: { outcome: 'done' } }])
    const data = view(m, { key: 'works' }).finish.data
    expect(data).toContain('Anthropic')
    expect(data).toContain('The install script came from claude.ai.')
    expect(data).not.toContain('news sites')
    expect(view(machine('ready', 'missing'), { news: true }).finish.data).toContain('The news sites on the allowlist')
  })
})

describe('focus', () => {
  it('goes to the key field back from massive.com, unless something else was focused', () => {
    const m = machine('ready', 'missing')
    expect(view(m).focus).toBeNull()
    expect(view(m, { focus: { backFromMassive: true, elsewhere: false } }).focus).toBe('key')
    expect(view(m, { focus: { backFromMassive: true, elsewhere: true } }).focus).toBeNull()
  })

  it('goes to the email field once the key works, if it is empty or being changed', () => {
    const m = machine('ready', 'missing')
    expect(view(m, { key: 'works' }).focus).toBe('email')
    expect(view(m, { key: 'works', email: email({ type: 'suggest', email: 'you@example.com' }) }).focus).toBeNull()
    expect(view(m, { key: 'works', email: email({ type: 'suggest', email: 'you@example.com' }, { type: 'change' }) }).focus).toBe('email')
    expect(view(m, { key: 'works', email: email({ type: 'type', value: 'me@x.com' }) }).focus).toBeNull()
  })
})

describe('the safety chip', () => {
  it('shows once a check was asked for, has passed before, couldn’t start, or runs for the writing tool', () => {
    const m = machine('ready', 'missing')
    expect(view(m).chip).toBeNull()
    expect(view(m, { safety: { ...SAFETY, started: true } }).chip).toEqual({ state: 'running', n: 0, total: 25, stopping: false, startedAt: null })
    expect(view(m, { safety: { ...SAFETY, alreadyPassed: true } }).chip).toEqual({ state: 'passed' })
    expect(view(m, { safety: { ...SAFETY, startError: 'No.' } }).chip).toEqual({ state: 'failed', reason: 'No.' })
    expect(view(m, { safety: { ...SAFETY, state: { ...safetyStarted('claude', 5), n: 3 } } }).chip).toMatchObject({ state: 'running', n: 3 })
    expect(view(m, { safety: { ...SAFETY, state: safetyStarted('codex', 5) } }).chip).toBeNull()
  })
})
