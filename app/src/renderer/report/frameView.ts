// The report's Summary and Full report, switched from the toolbar (pages/Report.tsx ReportTools) or
// by ⌘1 and ⌘2. Both views are in the one page the engine makes, so a switch never loads it again:
// the app asks the frame's one script (engine render.FRAME_SCRIPT) by message, and the numbers
// column beside the text stays where it was. The page says back which view it is on, as it loads
// and when one of its own links ("Read the section") moves to the other.

import type { View } from './view'

export const viewMessage = (view: View) => ({ tearsheetShowView: view })

// The view a frame's page says it is on, or null for any other message.
export function viewSaid(data: unknown): View | null {
  const said = data && typeof data === 'object' ? (data as { tearsheetReportView?: unknown }).tearsheetReportView : null
  return said === 'summary' || said === 'full' ? said : null
}

// Asks one frame's page for a view. Its page is a sandboxed srcdoc with no origin of its own, so it
// can't be named; the script there takes a message from this window only, and these two words only.
export function postView(frame: HTMLIFrameElement | null, view: View): void {
  frame?.contentWindow?.postMessage(viewMessage(view), '*')
}

// The page as it should first draw: on the view asked for, when the engine rendered the other.
export function openOn(html: string, view: View): string {
  return html.replace(/<body data-view="(?:summary|full)"/, `<body data-view="${view}"`)
}
