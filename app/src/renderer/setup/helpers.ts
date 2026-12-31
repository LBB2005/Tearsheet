// Small helpers for the data keys (first-run design item 32): the services' names, what a failed
// check says, the local shape check that runs before a key is sent, and the masked key shown after
// a paste. Setup's key card and Settings → Data keys share them.

export type KeyService = 'massive' | 'fred'

export const SERVICE_NAME: Record<KeyService, string> = { massive: 'Massive', fred: 'FRED' }

// Text the engine wouldn't take for a key, so nothing was sent.
export const NOT_A_KEY = 'That doesn’t look like a key. Copy the key itself, then paste it again.'

// What a failed key check says. A rejected key and a service that can't be reached get two
// different messages; anything else gets a fixed one. The engine's own text is never shown, so
// the window can't show a key even if an error ever echoed one.
export function keyProblem(service: KeyService, code: string | undefined, _message?: string): string {
  const name = SERVICE_NAME[service]
  if (code === 'KEY_REJECTED') return `${name} didn’t accept that key. Check that you copied all of it.`
  if (code === 'KEY_MALFORMED') return NOT_A_KEY
  if (code === 'SERVICE_UNREACHABLE') return `Couldn’t reach ${name} just now. Try again in a minute.`
  if (code === 'KEY_NOT_SAVED') return `The key works, but your Mac’s Keychain didn’t save it. Unlock the Keychain, then paste it again.`
  if (code === 'KEY_LOST') return 'Your Mac’s Keychain didn’t save the key, and your old one may be gone too. Unlock the Keychain, then paste a key again.'
  return 'Something went wrong checking the key. Try again.'
}

// The failures after which a key that was there is certainly still there. Anything else (the engine
// stopped halfway) can't promise it.
const KEPT: readonly (string | undefined)[] = ['KEY_REJECTED', 'KEY_MALFORMED', 'SERVICE_UNREACHABLE', 'KEY_NOT_SAVED']
export const oldKeyKept = (code: string | undefined): boolean => KEPT.includes(code)
export const OLD_KEY_KEPT = ' Your old key hasn’t changed.'

// The local check before a key is sent: a pasted Terminal line, a link, a home folder path or an
// email is refused here, so it never reaches the service. Anything else goes to the service's own
// check (Open Questions: what a Massive key looks like). Null when the shape is fine.
export function keyShape(text: string): string | null {
  const key = text.trim()
  if (!key) return 'Paste your key first.'
  if (/\s/.test(key) || /^(curl|http|~)/i.test(key) || key.includes('@')) {
    return 'That looks like a Terminal line, a link or an email, not a key. Copy the key itself, then paste again.'
  }
  return null
}

// A key as the screen shows it after a paste: only its last four characters.
export function maskKey(text: string): string {
  const key = text.trim()
  return key.length > 4 ? `•••• ${key.slice(-4)}` : '••••'
}
