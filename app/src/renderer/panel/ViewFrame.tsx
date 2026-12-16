// The layout every bigger view shares, in the price chart's own classes (chart/chart.css), so a
// view looks and behaves like the chart beside it: the switch, then the head with the name and the
// close button, the view's own controls, the line that reads things out, and the body.

import type { ReactElement, ReactNode } from 'react'

import type { ViewId } from '../../main/navigation'
import type { ReportNumbers } from '../../shared/protocol'

import './panel.css'

// The panel's shared parts, built once by pages/Report.tsx (PanelHead.tsx).
export interface PanelChrome {
  switcher: ReactNode
  close: ReactNode
}

// What a view's pane is given. Its state lives in the report's ViewMemory, so it comes back as it
// was left when the view opens again while the report is open.
export interface ViewProps<S> {
  chrome: PanelChrome
  // Which view this is, for the one pane that serves many: every Full-report table.
  view: ViewId
  numbers: ReportNumbers
  ticker: string
  item: string | null
  state: S
  setState: (s: S) => void
}

export function ViewFrame({
  chrome,
  title,
  subtitle,
  readout,
  controls,
  children
}: {
  chrome: PanelChrome
  title: string
  subtitle?: string | null
  // What the item pointed at or focused says; the view's own summary otherwise.
  readout?: ReactNode
  // A view with no switches of its own has none.
  controls?: ReactNode
  children: ReactNode
}): ReactElement {
  return (
    <div className="cpin">
      {chrome.switcher}
      <div className="cph">
        <div className="cpbig">
          <b className="cpt">{title}</b>
          {subtitle && <small title={subtitle}>{subtitle}</small>}
        </div>
        {chrome.close}
      </div>
      {controls && <div className="cpctl">{controls}</div>}
      <p className="vread">{readout || <small>Point at anything here to read it out.</small>}</p>
      <div className="vbody">{children}</div>
    </div>
  )
}
