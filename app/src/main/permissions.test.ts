import { describe, expect, it, vi } from 'vitest'

import { guardPermissions, permissionAllowed } from './permissions'

describe('the window’s web permissions', () => {
  it('allows writing to the clipboard and refuses everything else', () => {
    expect(permissionAllowed('clipboard-sanitized-write')).toBe(true)
    for (const p of ['media', 'geolocation', 'notifications', 'openExternal', 'fullscreen', 'clipboard-read', 'hid', 'serial', 'usb', 'midi', 'display-capture', 'pointerLock', 'unknown']) {
      expect(permissionAllowed(p)).toBe(false)
    }
  })

  it('answers every request on the session through that rule', () => {
    let handler: ((wc: unknown, permission: string, callback: (granted: boolean) => void) => void) | null = null
    guardPermissions({ setPermissionRequestHandler: (h) => (handler = h) })
    const answer = vi.fn()
    handler!(null, 'media', answer)
    handler!(null, 'clipboard-sanitized-write', answer)
    expect(answer.mock.calls).toEqual([[false], [true]])
  })
})
