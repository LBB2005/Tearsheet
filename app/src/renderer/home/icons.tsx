// The New report page's small line icons, drawn like the sidebar's (shell/Sidebar.tsx ICONS).

const icon = (d: string) => (
  <svg className="ic" viewBox="0 0 24 24" aria-hidden="true">
    <path d={d} />
  </svg>
)

export const HOME_ICONS = {
  play: icon('M8 5l11 7-11 7z'),
  moon: icon('M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5z'),
  refresh: icon('M20 11a8 8 0 0 0-14.6-4.5L4 8M4 4v4h4M4 13a8 8 0 0 0 14.6 4.5L20 16M20 20v-4h-4'),
  eye: icon('M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12zM12 9a3 3 0 1 0 0 6a3 3 0 0 0 0-6z'),
  grid: icon('M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z'),
  spark: icon('M12 3l1.8 5.4L19 10l-5.2 1.6L12 17l-1.8-5.4L5 10l5.2-1.6z'),
  list: icon('M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01'),
  clock: icon('M12 4a8 8 0 1 0 0 16a8 8 0 0 0 0-16zM12 8v4.5l3 1.8'),
  all: icon('M12 3l9 5-9 5-9-5zM3 12.5l9 5 9-5M3 17l9 5 9-5'),
  down: icon('M6 9l6 6 6-6'),
  left: icon('M15 6l-6 6 6 6'),
  right: icon('M9 6l6 6-6 6'),
  plus: icon('M12 5v14M5 12h14'),
  search: icon('M11 4a7 7 0 1 0 0 14a7 7 0 0 0 0-14zM20 20l-3.5-3.5'),
  x: icon('M6 6l12 12M18 6L6 18')
}
