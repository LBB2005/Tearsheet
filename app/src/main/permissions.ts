// The web permissions the window may have (security audit, 19 Nov 2026). Electron grants every
// request a page makes unless told otherwise. The window needs one: writing to the clipboard
// (setup's Copy buttons, navigator.clipboard.writeText). Everything else (camera, microphone,
// location, notifications, USB and other devices, opening other apps, full screen from the page)
// is refused, so even script that somehow ran in a report frame couldn't ask for any of it. The
// Mac notifications and the menu's full screen are the main process's, not the page's.

export const ALLOWED_PERMISSIONS: ReadonlySet<string> = new Set(['clipboard-sanitized-write'])

export function permissionAllowed(permission: string): boolean {
  return ALLOWED_PERMISSIONS.has(permission)
}

interface PermissionSession {
  setPermissionCheckHandler(handler: (webContents: unknown, permission: string) => boolean): void
  setDevicePermissionHandler(handler: () => boolean): void
  setPermissionRequestHandler(handler: (webContents: unknown, permission: string, callback: (granted: boolean) => void) => void): void
}

export function guardPermissions(session: PermissionSession): void {
  session.setPermissionRequestHandler((_webContents, permission, callback) => callback(permissionAllowed(permission)))
  // The questions a page can ask without a request (is reading the clipboard allowed?), and
  // access to USB and other devices: Electron says yes to the first unless told otherwise.
  session.setPermissionCheckHandler((_webContents, permission) => permissionAllowed(permission))
  session.setDevicePermissionHandler(() => false)
}
