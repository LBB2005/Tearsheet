import type { MenuItemConstructorOptions } from 'electron'
import { describe, expect, test } from 'vitest'

import { menuTemplate } from '../../main/menu'
import { SHORTCUTS } from './shortcuts'

// An accelerator as the Mac writes it: "Ctrl+Cmd+S" is ⌃⌘S.
const asWritten = (accelerator: string) => accelerator.replace(/CmdOrCtrl|Cmd/, '⌘').replace('Ctrl', '⌃').replaceAll('+', '')

const accelerators = (items: MenuItemConstructorOptions[]): string[] => items.flatMap((i) => [...(i.accelerator ? [asWritten(String(i.accelerator))] : []), ...(Array.isArray(i.submenu) ? accelerators(i.submenu) : [])])

describe('the list of keyboard shortcuts', () => {
  test('has every shortcut in the Mac’s menus', () => {
    const menus = accelerators(menuTemplate(() => undefined, false))
    const listed = SHORTCUTS.flatMap((g) => g.rows.flatMap((r) => r.keys))
    expect(menus.length).toBeGreaterThan(10)
    for (const key of menus) expect(listed, key).toContain(key)
  })

  test('names each thing once, and gives no key two jobs in one group', () => {
    const does = SHORTCUTS.flatMap((g) => g.rows.map((r) => r.does))
    expect(new Set(does).size).toBe(does.length)
    for (const { title, rows } of SHORTCUTS) {
      const keys = rows.flatMap((r) => r.keys)
      expect(new Set(keys).size, title).toBe(keys.length)
    }
  })
})
