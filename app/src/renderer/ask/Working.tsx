// While a question is being answered: the steps so far, each with its time, over the outline of an
// answer. Once the answer's first line is there the outline goes, and only the step under way
// stays above it.

import { useEffect, useState } from 'react'

import { doneWords, took, type Turn } from './turns'

const WORD_BARS = ['94%', '88%', '56%']
const ROW_BARS = ['46%', '62%', '38%', '54%']

export function Working({ turn }: { turn: Turn }) {
  const [now, setNow] = useState(Date.now)
  useEffect(() => {
    const clock = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(clock)
  }, [])
  const begun = turn.lines.some(Boolean)
  const steps = begun ? turn.steps.slice(-1) : turn.steps
  // Figures are on their way once it reads or downloads, so a table's outline is fair.
  const data = turn.steps.some((s) => s.name === 'look' || s.name === 'download')
  const bar = (n: number, width: string) => <i style={{ '--n': n, width } as React.CSSProperties} />
  return (
    <>
      <ol className="asteps" aria-live="polite" aria-relevant="additions">
        {steps.map((s) => (
          <li key={s.name} className={s.end === null ? 'doing' : undefined}>
            <span className="sign" aria-hidden="true">
              {s.end === null ? (
                <>
                  <i />
                  <i />
                  <i />
                </>
              ) : (
                <svg viewBox="0 0 24 24">
                  <path d="M5 12.5l4.5 4.5L19 7.5" />
                </svg>
              )}
            </span>
            <span>{s.end === null ? s.words : doneWords(s)}</span>
            <time aria-hidden="true">{took((s.end ?? Math.max(now, s.at)) - s.at)}</time>
          </li>
        ))}
      </ol>
      {!begun && (
        <div className={data ? 'aghost data' : 'aghost'} aria-hidden="true">
          <div className="words">{WORD_BARS.map((w, n) => <span key={n}>{bar(n, w)}</span>)}</div>
          <div className="rows">
            {ROW_BARS.map((w, r) => (
              <div key={r}>
                {bar(r + 3, w)}
                {bar(r + 3, '58%')}
                {bar(r + 3, '72%')}
                {bar(r + 3, '50%')}
              </div>
            ))}
          </div>
        </div>
      )}
    </>
  )
}
