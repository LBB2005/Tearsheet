// Ask, for the whole app: the saved chats, the one on show and the question being answered. App
// holds it, so an answer carries on while another page or another chat is on screen, and the
// sidebar and the Ask page read the same state. The engine answers one question at a time.
//
// Delete hides a chat at once and shows a notice with Undo for UNDO_MS, as a report's does
// (shell/useMarks.ts); only then does the engine delete it. A second delete settles the first. If
// the window closes before the undo has passed, nothing is deleted and the chat is back next time.

import { useCallback, useEffect, useMemo, useRef, useState } from 'react'

import type { ChatRow } from '../../shared/protocol'
import { draws, swap as swapNow } from '../shell/hold'
import { UNDO_MS, type Notify } from '../shell/useMarks'
import { applyAskNote, failTurn, savedTurn, startTurn, type Asked, type AskNote, type Mode, type Turn } from './turns'

const NO_ANSWER = 'Tearsheet’s engine didn’t answer.'

// What is typed in the page's box but not asked yet, kept while other pages show.
export interface Draft {
  text: string
  mode: Mode
  skill: string | null
  picked: { cik: number; ticker: string }[]
}

interface State {
  chats: ChatRow[] | null
  // The chat on show; null for a new one.
  openId: string | null
  // A saved chat on its way in: the one on show stays until it has been read.
  opening: string | null
  turns: Turn[]
  // The question being answered, in whichever chat. While its chat is on show it is in `turns` too.
  live: Turn | null
  // The last answer to end: a chat read just before then still calls it running.
  ended: Turn | null
  // Chats deleted here, hidden until the engine's list no longer has them.
  hidden: string[]
  // Goes up each time another chat, or a new one, comes on show.
  view: number
  // Goes up when a saved chat has loaded, so the page can go to its end.
  landed: number
  // The question to bring to the top of the page.
  lifted: string | null
}

const EMPTY: State = { chats: null, openId: null, opening: null, turns: [], live: null, ended: null, hidden: [], view: 0, landed: 0, lifted: null }

export interface AskApi {
  chats: ChatRow[]
  openId: string | null
  opening: string | null
  // The chat on show's name, or null for a new chat.
  title: string | null
  turns: Turn[]
  live: Turn | null
  view: number
  landed: number
  lifted: string | null
  draft: { current: Draft }
  onNote: (note: AskNote) => void
  // A new, empty chat.
  fresh: () => void
  open: (id: string) => void
  // Ask in the chat on show. Does nothing while another question is being answered.
  send: (asked: Asked, shown: string) => void
  stop: () => void
  rename: (id: string, title: string) => void
  pin: (id: string, pinned: boolean) => void
  remove: (id: string) => void
}

export function useAsk({ notify, ready, onShow = false }: { notify: Notify; ready: boolean; onShow?: boolean }): AskApi {
  const [state, setState] = useState<State>(EMPTY)
  const now = useRef(state)
  const set = useCallback((change: (s: State) => Partial<State>) => {
    now.current = { ...now.current, ...change(now.current) }
    setState(now.current)
  }, [])
  const draft = useRef<Draft>({ text: '', mode: 'fast', skill: null, picked: [] })
  const keys = useRef(0)
  const showing = useRef(onShow)
  showing.current = onShow
  const listed = useRef(0)

  const loadChats = useCallback(async () => {
    const asked = ++listed.current
    const r = await window.tearsheet.listChats().catch(() => null)
    if (asked !== listed.current || !r?.ok || !r.result) return
    const { chats, running } = r.result
    set((s) => ({
      chats,
      hidden: s.hidden.filter((id) => chats.some((c) => c.chat_id === id)),
      // The window was reloaded while an answer was being written: pick it up again.
      live: s.live ?? (running && s.ended?.id !== running.message_id ? { ...startTurn(running.message_id, '', { question: '', mode: 'fast' }, running.chat_id, Date.now()), id: running.message_id } : null)
    }))
  }, [set])
  useEffect(() => {
    if (ready) void loadChats()
  }, [ready, loadChats])

  // `turn` in place of the one with its key, on show or not.
  const swap = (turns: Turn[], turn: Turn) => turns.map((t) => (t.key === turn.key ? turn : t))

  const onNote = useCallback(
    (note: AskNote) => {
      if (note.method === 'engine_restarted' || note.method === 'engine_fatal') {
        set((s) => {
          if (!s.live) return {}
          const failed = failTurn(s.live, 'Tearsheet’s engine stopped while it was answering.')
          return { live: null, ended: failed, turns: swap(s.turns, failed) }
        })
        if (note.method === 'engine_restarted') void loadChats()
        return
      }
      const { message_id: id, chat_id: chatId } = note.params as { message_id: string; chat_id: string }
      set((s) => {
        // A note can overtake the reply that names its question.
        if (!s.live || (s.live.id !== null && s.live.id !== id)) return {}
        const turn = applyAskNote({ ...s.live, id, chatId }, note, Date.now())
        return turn.running ? { live: turn, turns: swap(s.turns, turn) } : { live: null, ended: turn, turns: swap(s.turns, turn) }
      })
      if (note.method === 'ask_done') void loadChats()
    },
    [loadChats, set]
  )

  const fresh = useCallback(() => set((s) => ({ openId: null, opening: null, turns: [], view: s.view + 1, lifted: null })), [set])

  const open = useCallback(
    (id: string) => {
      if (now.current.openId === id) return set(() => ({ opening: null }))
      if (now.current.opening === id) return
      // Where pictures are drawn, the chat on show stays until this one can take its place whole.
      const held = draws()
      if (held) set(() => ({ opening: id }))
      else set((s) => ({ openId: id, turns: [], view: s.view + 1, lifted: null }))
      const { view } = now.current
      void window.tearsheet
        .getChat(id)
        .catch(() => null)
        .then((r) => {
          const stale = () => now.current.view !== view || (held && now.current.opening !== id)
          if (stale()) return
          if (!r?.ok || !r.result) {
            notify('The chat didn’t open', r?.error?.message || NO_ANSWER, 'stop')
            fresh()
            void loadChats()
            return
          }
          const { messages } = r.result
          const show = () => set((s) => {
            let live = s.live
            const turns = messages.map((m) => {
              const saved = savedTurn(m, id, Date.now())
              if (!saved.running) return saved
              if (s.ended?.id === saved.id) return s.ended!
              const mine = live && (live.id === saved.id || (live.id === null && live.chatId === id)) ? live : saved
              live = { ...mine, id: saved.id, shown: saved.shown, asked: saved.asked }
              return live
            })
            return { turns, live, landed: s.landed + 1, ...(held ? { openId: id, opening: null, view: s.view + 1, lifted: null } : {}) }
          })
          if (held && showing.current) swapNow(() => void (stale() || show()))
          else show()
        })
    },
    [fresh, loadChats, notify, set]
  )

  const send = useCallback(
    (asked: Asked, shown: string) => {
      const { live, openId, view } = now.current
      if (live) return
      const turn = startTurn(`q${++keys.current}`, shown, asked, openId, Date.now())
      // One the engine refused was never saved, so asking again takes its place.
      set((s) => ({ live: turn, turns: [...s.turns.filter((t) => t.id !== null), turn], lifted: turn.key, opening: null }))
      void window.tearsheet
        .ask({ ...asked, ...(openId ? { chat_id: openId } : {}) })
        .catch(() => null)
        .then((r) => {
          if (r?.ok && r.result) {
            const { chat_id: chatId, message_id: id } = r.result
            const name = (t: Turn): Turn => (t.key === turn.key ? { ...t, id, chatId } : t)
            set((s) => ({ live: s.live && name(s.live), turns: s.turns.map(name), openId: s.view === view ? chatId : s.openId }))
          } else {
            const failed = failTurn(turn, r?.error?.message || NO_ANSWER)
            set((s) => ({ live: s.live?.key === turn.key ? null : s.live, turns: swap(s.turns, failed) }))
          }
          void loadChats()
        })
    },
    [loadChats, set]
  )

  const stop = useCallback(() => {
    void window.tearsheet
      .stopAsk()
      .catch(() => null)
      .then((r) => {
        if (!r?.ok) notify('The answer didn’t stop', r?.error?.message || NO_ANSWER, 'stop')
      })
  }, [notify])

  // A change to a chat's row shows at once; the engine's list then says how it went.
  const change = useCallback(
    async (id: string, row: Partial<ChatRow>, call: Promise<{ ok: boolean; error?: { message: string } }>, failed: string) => {
      listed.current += 1
      set((s) => ({ chats: s.chats?.map((c) => (c.chat_id === id ? { ...c, ...row } : c)) ?? null }))
      const r = await call.catch(() => null)
      if (!r?.ok) notify(failed, r?.error?.message || NO_ANSWER, 'stop')
      void loadChats()
    },
    [loadChats, notify, set]
  )
  const rename = useCallback((id: string, title: string) => void change(id, { title }, window.tearsheet.renameChat(id, title), 'The chat wasn’t renamed'), [change])
  const pin = useCallback((id: string, pinned: boolean) => void change(id, { pinned }, window.tearsheet.pinChat(id, pinned), pinned ? 'The chat wasn’t pinned' : 'The chat wasn’t unpinned'), [change])

  const pending = useRef<{ id: string; timer: number } | null>(null)
  const settle = useCallback(() => {
    const p = pending.current
    if (!p) return
    pending.current = null
    window.clearTimeout(p.timer)
    void window.tearsheet
      .deleteChat(p.id)
      .catch(() => null)
      .then((r) => {
        if (!r?.ok) {
          set((s) => ({ hidden: s.hidden.filter((x) => x !== p.id) }))
          notify('The chat wasn’t deleted', r?.error?.message || NO_ANSWER, 'stop')
        }
        void loadChats()
      })
  }, [loadChats, notify, set])
  const remove = useCallback(
    (id: string) => {
      settle()
      set((s) => ({ hidden: [...s.hidden, id] }))
      if (now.current.openId === id || now.current.opening === id) fresh()
      pending.current = { id, timer: window.setTimeout(settle, UNDO_MS) }
      const undo = () => {
        if (pending.current?.id !== id) return
        window.clearTimeout(pending.current.timer)
        pending.current = null
        set((s) => ({ hidden: s.hidden.filter((x) => x !== id) }))
      }
      notify('Chat deleted', undefined, undefined, { action: { label: 'Undo', run: undo }, ms: UNDO_MS })
    },
    [fresh, notify, set, settle]
  )

  const { chats: all, hidden, openId } = state
  const chats = useMemo(() => (all ?? []).filter((c) => !hidden.includes(c.chat_id)), [all, hidden])
  const title = openId === null ? null : (chats.find((c) => c.chat_id === openId)?.title ?? state.turns[0]?.shown ?? null)
  return { chats, openId, opening: state.opening, title, turns: state.turns, live: state.live, view: state.view, landed: state.landed, lifted: state.lifted, draft, onNote, fresh, open, send, stop, rename, pin, remove }
}
