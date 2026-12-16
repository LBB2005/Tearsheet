// A checkbox with its name beside it, for what a chart or a bigger view can show: the price chart's
// 12-month range, Peers, S&P 500 and Volume (chart/ChartPane.tsx), and the views' own (views/).
// With nothing behind it, it is greyed out and says why.

import type { ReactNode } from 'react'

export function Tick({ on, off = false, why, onFlip, children }: { on: boolean; off?: boolean; why?: string; onFlip: () => void; children: ReactNode }) {
  return (
    <label className={on && !off ? 'tg on' : 'tg'} title={off ? why : undefined}>
      <input type="checkbox" checked={on && !off} disabled={off} onChange={() => !off && onFlip()} />
      <span>{children}</span>
    </label>
  )
}
