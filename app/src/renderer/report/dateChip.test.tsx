import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'

import { reportDateLabel } from './ReportBar'
import { reportSubtitle } from './view'

const NOW = new Date(2026, 10, 28, 12)

// 10:02 pm on 27 Nov here is already 28 Nov in UTC west of Greenwich; 0:30 am on 27 Nov is still
// 26 Nov in UTC east of it. Either way the report was written on 27 Nov.
const LATE = new Date(2026, 10, 27, 22, 2).toISOString()
const EARLY = new Date(2026, 10, 27, 0, 30).toISOString()

describe('the top bar’s date chip', () => {
  it('shows the local day of the timestamp, in the subtitle and the menu label alike', () => {
    for (const at of [LATE, EARLY]) {
      expect(reportSubtitle(at, 12, NOW)).toBe('Report of Nov 27, 12 claims kept')
      expect(renderToStaticMarkup(reportDateLabel(at, NOW))).toMatch(/Nov 27$/)
    }
  })

  it('leaves a bare date (the sidebar’s report date) as it is', () => {
    expect(reportSubtitle('2026-11-05', null, NOW)).toBe('Report of Nov 5')
    expect(renderToStaticMarkup(reportDateLabel('2026-11-05', NOW))).toMatch(/Nov 5$/)
  })
})
