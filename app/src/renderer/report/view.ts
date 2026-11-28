// Pure logic for the report page: the toolbar's subtitle, the company's other reports, and which
// render options the frame asks the engine for (the spec's "Pages → 1. Report").

import type { MenuCommand } from '../../main/menu'
import type { ReportSummary } from '../../shared/protocol'
import { localDate, shortDate } from '../nav'

// The text view the frame shows first, and the column that stays beside the open chart.
export type View = 'summary' | 'full'
export type Side = 'numbers' | 'text'

export interface RenderOptions {
  view: View
  column: 'both' | 'numbers' | 'text' | 'auto'
  narrow: boolean
  side: Side
  motion: boolean
}

// Where the report drops from two columns to one, the column the Numbers / Text switch picks. It
// is the report's own CSS that does it (the engine's render.TWO_COLUMNS_MIN, checked against
// this one in columns.test.ts); the toolbar only needs to know when to show the switch.
export const TWO_COLUMNS_MIN = 860

export const oneColumn = (reportWidth: number): boolean => reportWidth < TWO_COLUMNS_MIN

// "Report of Nov 5, 41 claims kept". A report saved before claim counts were stored gives the
// date alone.
export function reportSubtitle(createdAt: string, kept: number | null, now: Date = new Date()): string {
  const date = `Report of ${shortDate(createdAt, now)}`
  if (kept === null) return date
  return `${date}, ${kept} ${kept === 1 ? 'claim' : 'claims'} kept`
}

// The same company's other reports, newest first, for the subtitle's menu. A report whose company
// isn't known has none.
export function otherReports(list: ReportSummary[], cik: number | null, currentId: string): ReportSummary[] {
  if (cik === null) return []
  return list
    .filter((r) => r.cik === cik && r.report_id !== currentId)
    .sort((a, b) => (a.created_at < b.created_at ? 1 : a.created_at > b.created_at ? -1 : 0))
}

// One row of that menu: "Report of Nov 5 · full", or for an updated version "Nov 26 · updated
// (4 of 6 sections)" (dates month first, as the app writes them, on the local day it was written:
// nav.localDate).
export function reportChoice(report: ReportSummary, now: Date = new Date()): { label: string; note: string } {
  const date = localDate(report.created_at, now)
  const label = report.updated
    ? `${date} · updated (${report.updated.rewritten} of ${report.updated.sections} sections)`
    : `Report of ${date} · full`
  return { label, note: report.rating ?? 'No rating' }
}

// What a frame asks the engine for: the layout that follows the frame's own width (column
// "auto"), so opening, closing or resizing the chart, or the window crossing 1,100 px, never
// loads the report again: under TWO_COLUMNS_MIN the report shows one column, by its own CSS, with
// its key-number tiles only when that column is (nearly) the whole page (engine KEY_TILES_MIN;
// Liam's pick, 10 Nov 2026). `narrow` stays in the protocol, always false.
// The text frame plays the report's entrance the first time the report is opened (useReport,
// motion.ts); a numbers frame, loaded when the switch first picks Numbers, never does.
export function renderOptions(o: { view: View; side: Side; motion: boolean }): RenderOptions {
  return { view: o.view, column: 'auto', side: o.side, narrow: false, motion: o.motion }
}

// Which frame is on show: the numbers one only while it sits beside the open chart in a wide
// window (where the switch is), down to one column with Numbers picked, and only once it has
// loaded, so a switch never shows a blank frame and the report never stays on Numbers with no
// switch to leave it.
export function shownSide(side: Side, one: boolean, numbersReady: boolean, beside: boolean): Side {
  return beside && one && side === 'numbers' && numbersReady ? 'numbers' : 'text'
}

// ⌘1 and ⌘2.
export function nextView(command: MenuCommand | string): View | null {
  return command === 'summary' || command === 'full' ? command : null
}

// flag_claim names a claim by its report and its id in that report.
export function flagClaimId(reportId: string, claimId: string): string {
  return `${reportId}:${claimId}`
}
