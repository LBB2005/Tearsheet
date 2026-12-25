// The fixed "not advice" line, the same everywhere the app shows it (docs/launch/launch-readiness.md,
// S6). The engine keeps the same words in engine/src/tearsheet/wording.py for the report and the
// downloads; wording.test.ts checks the two match.

export const ADVICE_SHORT = 'General research, not personalised investment advice.'
export const ADVICE_LINE = `${ADVICE_SHORT} Check the sources and make your own decisions.`

// Said wherever Massive's analyst add-on is described, until someone whose Massive plan has it has
// seen the side view work (engine wording.py).
export const ANALYSTS_UNTESTED = 'Not yet tested with a real paid plan.'

// Under Dig deeper's AI take, in its Next move box: the Buy price is code's (engine wording.py).
export const TAKE_LINE = 'The Buy price is the report’s, worked out by code. The AI never sets a price.'

// The Refresh confirm (shell/refresh.ts), under its sections: an updated version rewrites only the
// ticked sections, and code redoes the rest (engine wording.py).
export const ALWAYS_REDONE = 'Rating, range, score and valuation are always worked out again from today’s data.'
// Under the per-company list when several companies are refreshed: each update finds what is out
// of date when its turn in the line comes, which may be more than the confirm found.
export const EACH_AT_ITS_TURN = 'Each one rewrites what’s out of date when its turn comes.'
// The Refresh confirm for several companies when the engine's check finds every one up to date
// (nothing out of date, and no official slot open, so an update would change nothing): the
// confirm offers full reports only.
export const allUpToDate = (n: number): string => `${n === 2 ? 'Both' : `All ${n}`} are up to date, so there’s nothing to update.`
