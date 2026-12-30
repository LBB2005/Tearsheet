// The app's keyboard shortcuts, as Settings → About and help lists them (the profile menu's
// "Keyboard shortcuts" lands there). A change to a key is made in its own place and then here:
// shortcuts.test.ts holds this list to the main process's menus (main/menu.ts).

export interface Shortcut {
  does: string
  // Each set of keys that does it, as the Mac writes them: ["⌘["], ["⌘]"].
  keys: string[]
}

export const SHORTCUTS: { title: string; rows: Shortcut[] }[] = [
  {
    title: 'Anywhere',
    rows: [
      { does: 'New report', keys: ['⌘N'] },
      { does: 'Type a ticker', keys: ['⌘K'] },
      { does: 'Ask, in a new chat', keys: ['⌘E'] },
      { does: 'Watchlist', keys: ['⌘J'] },
      { does: 'Prediction log', keys: ['⌘L'] },
      { does: 'Settings, and back again', keys: ['⌘,'] },
      { does: 'Previous or next company', keys: ['⌘[', '⌘]'] },
      { does: 'Show or hide the sidebar', keys: ['⌃⌘S'] },
      { does: 'Find on the page', keys: ['⌘F'] },
      { does: 'Next or previous match', keys: ['↩', '⇧↩'] },
      { does: 'Close a menu or a sheet', keys: ['Esc'] },
      { does: 'Close the window', keys: ['⌘W'] }
    ]
  },
  {
    title: 'On a report',
    rows: [
      { does: 'Summary', keys: ['⌘1'] },
      { does: 'Full report', keys: ['⌘2'] },
      { does: 'Open or close the chart', keys: ['⌘3'] },
      { does: 'Save a flag', keys: ['⌘↩'] }
    ]
  },
  {
    title: 'New report',
    rows: [
      { does: 'Pick when to run', keys: ['⌥1', '⌥2', '⌥3'] },
      { does: 'Start', keys: ['⌘↩'] }
    ]
  },
  {
    title: 'The list of reports',
    rows: [
      { does: 'Move up or down', keys: ['↑', '↓'] },
      { does: 'Select more than one', keys: ['⌘ click', '⇧ click'] },
      { does: 'Select all', keys: ['⌘A'] },
      { does: 'Open a company’s menu', keys: ['⇧F10'] },
      { does: 'Delete what’s selected', keys: ['⌘⌫'] }
    ]
  }
]
