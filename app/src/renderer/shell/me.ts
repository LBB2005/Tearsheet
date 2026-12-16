// The profile row at the sidebar's foot (shell/Profile.tsx): a name and one of ten pictures. Both
// are only for this window, kept in its own storage on this Mac (profile.name, profile.picture),
// and go nowhere else. Until a name is typed, the row shows the Mac account's first name, which the
// main process reads once (main/ipc.ts tearsheet:macName).

import { useEffect, useSyncExternalStore } from 'react'

export interface Profile {
  // Typed on the picture's sheet; empty shows the Mac account's first name.
  name: string
  picture: number
}

export const PICTURES: { name: string; note: string }[] = [
  { name: 'Glass orb', note: 'A lit glass bead' },
  { name: 'Ring', note: 'Soft gradient edge' },
  { name: 'Aurora', note: 'Pastel light blend' },
  { name: 'Frost', note: 'Frosted squircle' },
  { name: 'Orbit', note: 'A dot circles slowly' },
  { name: 'Line', note: 'Hairline outline' },
  { name: 'Holo', note: 'Pale iridescent' },
  { name: 'Eclipse', note: 'Blue crescent edge' },
  { name: 'Halo', note: 'Solid blue, soft glow' },
  { name: 'Chip', note: 'Monogram key' }
]
export const PICTURE_DEFAULT = 3
export const PROFILE_NAME_MAX = 40
const NAME_KEY = 'profile.name'
const PICTURE_KEY = 'profile.picture'

const read = (key: string): string | null => {
  try {
    return globalThis.localStorage?.getItem(key) ?? null
  } catch {
    return null
  }
}
const write = (key: string, value: string) => {
  try {
    if (value) globalThis.localStorage?.setItem(key, value)
    else globalThis.localStorage?.removeItem(key)
  } catch {
    // Not kept; it still shows until the window reloads.
  }
}

// Plain text on one line: no control characters, and no longer than the row could ever show.
export function cleanProfileName(text: string): string {
  return text.replace(/[\u0000-\u001f\u007f-\u009f​-‏‪-‮⁦-⁩]/g, '').slice(0, PROFILE_NAME_MAX)
}

export function loadProfile(): Profile {
  const n = Number(read(PICTURE_KEY))
  return { name: cleanProfileName(read(NAME_KEY) ?? '').trim(), picture: Number.isInteger(n) && n >= 1 && n <= PICTURES.length ? n : PICTURE_DEFAULT }
}

// The letters on the picture: the first letter, or the first two names' on the monogram key.
export function initials(name: string, two = false): string {
  const words = name.trim().split(/[\s-]+/).filter(Boolean)
  const letters = words.map((w) => [...w][0].toUpperCase())
  return (two ? letters.slice(0, 2) : letters.slice(0, 1)).join('') || 'T'
}

export const firstName = (full: string): string => full.trim().split(/\s+/)[0] ?? ''

interface Now {
  profile: Profile
  macName: string
}
let now: Now = { profile: loadProfile(), macName: '' }
const listeners = new Set<() => void>()
const tell = (next: Now) => {
  now = next
  for (const fn of listeners) fn()
}

export function setProfile(next: Profile): void {
  const profile = { name: cleanProfileName(next.name), picture: next.picture }
  write(NAME_KEY, profile.name.trim())
  write(PICTURE_KEY, String(profile.picture))
  tell({ ...now, profile })
}

let asked = false
// Read again, as at start-up (tests).
export function reloadProfile(): void {
  asked = false
  tell({ profile: loadProfile(), macName: '' })
}

const subscribe = (fn: () => void) => {
  listeners.add(fn)
  return () => {
    listeners.delete(fn)
  }
}

// `shown` is the name the row shows; `full` the one the two-letter picture reads its letters from.
export function useProfile(): { profile: Profile; macName: string; shown: string; full: string } {
  const { profile, macName } = useSyncExternalStore(subscribe, () => now)
  useEffect(() => {
    if (asked) return
    asked = true
    window.tearsheet.macName().then(
      (name) => typeof name === 'string' && tell({ ...now, macName: cleanProfileName(name).trim() }),
      () => undefined
    )
  }, [])
  const typed = profile.name.trim()
  return { profile, macName, shown: typed || firstName(macName) || 'You', full: typed || macName || 'You' }
}
