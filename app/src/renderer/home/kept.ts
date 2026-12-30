// The engine's last answers for the New report page, kept while the app is open, so a return to the
// page draws at once what it showed before. The page still asks again each time it opens, and the
// new answer takes the old one's place. Kept by the bridge that gave them, so each test's own bridge
// starts with none.

import type { LineGroups, PredictionSummary } from '../../shared/protocol'

interface Kept {
  groups?: LineGroups
  predictions?: PredictionSummary[]
}

const answers = new WeakMap<object, Kept>()

export function kept(): Kept {
  const had = answers.get(window.tearsheet)
  if (had) return had
  const none: Kept = {}
  answers.set(window.tearsheet, none)
  return none
}
