// Made-up answers for the Ask tests: every figure here is invented.

import type { AskAnswer, AskBlock, AskLine, AskSource, ChatMessage, ChatRow } from '../../shared/protocol'

export const line = (n: number, over: Partial<AskLine> = {}): AskLine => ({ n, kind: 'fact', text: `Line ${n}.`, sources: [], block: null, style: null, label: null, ...over })

export const block = (over: Partial<AskBlock> = {}): AskBlock => ({ id: 'b1', kind: 'table', title: 'A table', note: null, unit: null, source_ids: [], columns: [], rows: [], series: [], marks: [], bars: [], tickers: [], ranges: [], text: null, ...over }) as AskBlock

export const source = (over: Partial<AskSource> = {}): AskSource => ({ id: 's1', kind: 'passage', title: 'Apple Inc.: 10-K', text: 'Tariffs may raise our costs.', url: 'https://www.sec.gov/a.htm', date: '2026-10-31', report_id: null, section: null, links: [], ...over })

export const answer = (over: Partial<AskAnswer> = {}): AskAnswer => ({ lines: [line(1)], sources: [], blocks: [], searched: [], left_out: 0, check: 'none', by_ai: true, kind: 'general', made_at: '2026-11-09T20:00:00+00:00', offer_depth: false, next: [], error: null, ...over }) as AskAnswer

export const message = (over: Partial<ChatMessage> = {}): ChatMessage => ({ message_id: 'm1', asked_at: '2026-11-09T20:00:00+00:00', question: 'What does Apple say?', mode: 'fast', skill: null, subject: null, status: 'done', companies: [], answer: answer(), ...over }) as ChatMessage

export const chat = (id: string, title: string, over: Partial<ChatRow> = {}): ChatRow => ({ chat_id: id, title, created_at: '2026-11-09T20:00:00+00:00', updated_at: '2026-11-09T20:00:00+00:00', questions: 1, pinned: false, ...over })
