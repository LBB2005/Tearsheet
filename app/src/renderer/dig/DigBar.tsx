// Dig deeper's toolbar: the way back to the report, the page's name with the company beside it,
// and at the right the one main action, Write a take. App.tsx places both; the page (pages/Dig.tsx)
// says which report and company are on show, and the take (dig/Take.tsx) what its button can do.

import { Spinner } from '../setup/parts'

// What the toolbar needs from the page.
export interface DigTop {
  ticker: string
  name: string | null
  // The report the page was dug from, once it is known.
  reportId: string | null
}

// The take's state, as its toolbar button needs it.
export interface TakeTool {
  write: () => void
  running: boolean
  // Why a take can't start now, in the engine's words.
  blocked: string | null
}

const BACK = (
  <svg viewBox="0 0 24 24" aria-hidden="true">
    <path d="M20 12H5M11 6l-6 6 6 6" />
  </svg>
)
export const SPARK = (
  <svg viewBox="0 0 24 24" aria-hidden="true">
    <path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z" />
  </svg>
)

export function DigLead({ ticker, name, onReport }: { ticker: string; name: string | null; onReport?: () => void }) {
  return (
    <>
      {onReport && (
        <button className="plain dback" title={`Back to the ${ticker} report`} onClick={onReport}>
          {BACK}
          {ticker} report
        </button>
      )}
      <h1 className="ttl">
        Dig deeper
        <small>{name ?? ticker}</small>
      </h1>
    </>
  )
}

export function TakeButton({ take }: { take: TakeTool }) {
  return (
    <button className="primary dtakeb" onClick={take.write} disabled={take.running || take.blocked !== null} title={take.blocked ?? undefined}>
      {take.running ? <Spinner /> : SPARK}
      {take.running ? 'Writing a take' : 'Write a take'}
    </button>
  )
}
