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
    guardPermissions({ setPermissionRequestHandler: (h) => (handler = h), setPermissionCheckHandler: vi.fn(), setDevicePermissionHandler: vi.fn() })
    const answer = vi.fn()
    handler!(null, 'media', answer)
    handler!(null, 'clipboard-sanitized-write', answer)
    expect(answer.mock.calls).toEqual([[false], [true]])
  })

  it('answers the checks a page makes without a request the same way, and gives no device', () => {
    let check: ((wc: unknown, permission: string) => boolean) | null = null
    let device: (() => boolean) | null = null
    guardPermissions({ setPermissionRequestHandler: vi.fn(), setPermissionCheckHandler: (h) => (check = h), setDevicePermissionHandler: (h) => (device = h) })
    expect(check!(null, 'clipboard-sanitized-write')).toBe(true)
    for (const p of ['clipboard-read', 'deprecated-sync-clipboard-read', 'media', 'hid', 'usb']) expect(check!(null, p)).toBe(false)
    expect(device!()).toBe(false)
  })
})
