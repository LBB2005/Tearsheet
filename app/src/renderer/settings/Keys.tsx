// Settings' Data keys page: Massive and FRED with setup's paste-and-check card
// (setup/KeyCard.tsx), and Alpha Vantage, which isn't used yet, saved as it is and shown only with
// the author_tools setting on (launch-readiness S3: only Tearsheet's author has one). One row each: the
// key's name and what it gives, whether it is added, and Add key or Replace key. Keys are never
// shown: the window lets go of a key once the engine has it.

import { useState } from 'react'

import type { Keys } from '../../shared/protocol'
import { KEY_TEXT, KeyCard } from '../setup/KeyCard'
import { at, Changes, ExternalIcon, Spinner } from '../setup/parts'
import type { KeyService } from '../setup/helpers'
import { Label, Standing } from './General'

const KEYS: { service: KeyService | 'alphavantage'; name: string; what: string }[] = [
  { service: 'massive', name: 'Massive', what: 'Prices' },
  { service: 'fred', name: 'FRED', what: 'Economic data' },
  { service: 'alphavantage', name: 'Alpha Vantage', what: 'Not used yet' }
]

// A key is set, missing, set but refused by its service on the last call that used it, or locked:
// macOS didn't let Tearsheet open it this session (Settings' list of what needs you says how).
type KeyState = 'set' | 'missing' | 'refused' | 'locked'

const STATE_TEXT: Record<KeyState, string> = { set: 'Added', missing: 'Not added', refused: 'Not accepted', locked: 'Locked in Keychain' }

export function KeysPanel({ keys, rejected, authorTools = false, onSaved }: { keys: Keys; rejected: string[]; authorTools?: boolean; onSaved: () => Promise<void> }) {
  const state = (service: string): KeyState =>
    keys[service] === 'locked' ? 'locked' : keys[service] !== 'set' ? 'missing' : rejected.includes(service) ? 'refused' : 'set'
  return (
    <div className="sgrp keys">
      {KEYS.filter(({ service }) => authorTools || service !== 'alphavantage').map(({ service, name, what }) =>
        service === 'alphavantage' ? (
          <PlainKeyRow key={service} name={name} what={what} state={state(service)} onSaved={onSaved} />
        ) : (
          <KeyRow key={service} service={service} name={name} what={what} state={state(service)} onSaved={onSaved} />
        )
      )}
      <div className="sline">
        <Label title="SEC EDGAR" help="No key, only your contact email, which is in General." />
        <span className="sval">Not needed</span>
      </div>
    </div>
  )
}

function KeyHead({ name, what, state, tone, open, action, onToggle }: { name: string; what: string; state: KeyState; tone: string; open: boolean; action: string; onToggle: () => void }) {
  // A key that needs adding or replacing gets the accent button until its card is open.
  const urgent = !open && state !== 'set' && tone !== 'off'
  return (
    <div className="sline">
      <Label title={name} help={what} />
      <Standing tone={state === 'set' ? 'ok' : state === 'refused' || state === 'locked' ? 'bad' : tone} text={STATE_TEXT[state]} icon="lock" />
      <button className={urgent ? 'pb go' : 'pb'} aria-expanded={open} aria-label={`${action}: ${name}`} onClick={onToggle}>
        {action}
      </button>
    </div>
  )
}

// Massive and FRED: setup's Paste it here card, which checks the key with one call before the
// engine saves it. A missing key opens with the card showing.
function KeyRow({ service, name, what, state, onSaved }: { service: KeyService; name: string; what: string; state: KeyState; onSaved: () => Promise<void> }) {
  // A missing key, or one its service stopped accepting, opens with the card showing. A locked
  // one doesn't: the key is fine, and the fix is macOS's Always Allow.
  const [open, setOpen] = useState(state === 'missing' || state === 'refused')
  const [proof, setProof] = useState<string | null>(null)
  const text = KEY_TEXT[service]
  const toggle = () => {
    setOpen((o) => !o)
    setProof(null)
  }
  const action = open ? (proof ? 'Done' : state === 'missing' ? 'Hide' : 'Cancel') : state === 'missing' ? 'Add key' : 'Replace key'
  return (
    <div className="keyrow">
      <KeyHead name={name} what={what} state={state} tone={service === 'massive' ? 'bad' : 'hold'} open={open} action={action} onToggle={toggle} />
      {open && (
        <div className="keyform">
          {!proof && (
            <button className="link" onClick={() => void window.tearsheet.openExternal(text.url)}>
              Get a free key at {text.site} <ExternalIcon />
            </button>
          )}
          <KeyCard
            service={service}
            i={0}
            heading={null}
            checkOnPaste
            showCheck
            onWorks={(p) => {
              setProof(p)
              void onSaved()
            }}
          />
        </div>
      )}
    </div>
  )
}

type PlainStatus = { kind: 'idle' } | { kind: 'saving' } | { kind: 'saved' } | { kind: 'bad'; text: string }

// Alpha Vantage isn't used yet, so its key is saved as it is, with no check (checkKey covers
// Massive and FRED only), as the settings always did.
function PlainKeyRow({ name, what, state, onSaved }: { name: string; what: string; state: KeyState; onSaved: () => Promise<void> }) {
  const [open, setOpen] = useState(false)
  const [value, setValue] = useState('')
  const [status, setStatus] = useState<PlainStatus>({ kind: 'idle' })
  const saving = status.kind === 'saving'
  const toggle = () => {
    setOpen((o) => !o)
    setValue('')
    setStatus({ kind: 'idle' })
  }
  const save = async () => {
    const key = value.trim()
    if (saving) return
    if (!key) return setStatus({ kind: 'bad', text: 'Paste your key first.' })
    setStatus({ kind: 'saving' })
    const reply = await window.tearsheet.setKey('alphavantage', key).catch(() => null)
    // The window lets go of the key either way. The engine's own text is never shown, so a key
    // can't reach the window even if an error ever echoed one.
    setValue('')
    if (reply?.ok) {
      setStatus({ kind: 'saved' })
      void onSaved()
    } else setStatus({ kind: 'bad', text: 'The key wasn’t saved. Try again.' })
  }
  const action = open ? (status.kind === 'saved' ? 'Done' : 'Cancel') : state === 'missing' ? 'Add key' : 'Replace key'
  return (
    <div className="keyrow">
      <KeyHead name={name} what={what} state={state} tone="off" open={open} action={action} onToggle={toggle} />
      {open && (
        <div className="keyform">
          <div className={status.kind === 'saved' ? 'card mv done' : 'card mv'} style={at(0)}>
            <div className="field">
              <input
                type="password"
                placeholder="Your Alpha Vantage key"
                aria-label="Your Alpha Vantage key"
                autoComplete="off"
                spellCheck={false}
                value={value}
                disabled={saving}
                onChange={(e) => setValue(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') {
                    e.preventDefault()
                    void save()
                  }
                }}
              />
              <button className="btn2" disabled={saving} onClick={() => void save()}>
                Save
              </button>
            </div>
            {status.kind !== 'idle' && (
              <Changes k={status.kind === 'bad' ? `bad:${status.text}` : status.kind} className={status.kind === 'saved' ? 'st ok' : status.kind === 'bad' ? 'st bad' : 'st'} live>
                {status.kind === 'saving' ? (
                  <>
                    <Spinner />
                    Saving…
                  </>
                ) : status.kind === 'saved' ? (
                  'Saved.'
                ) : (
                  status.text
                )}
              </Changes>
            )}
            <p className="fine">Saved in your Mac’s Keychain, never in a file. Tearsheet doesn’t use it yet, so it isn’t checked.</p>
          </div>
        </div>
      )}
    </div>
  )
}
