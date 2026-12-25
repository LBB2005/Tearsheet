import { execFileSync } from 'node:child_process'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'

import { expect, test } from 'vitest'

import { ADVICE_LINE, ADVICE_SHORT, ALWAYS_REDONE, ANALYSTS_UNTESTED, TAKE_LINE } from './wording'

const ROOT = join(__dirname, '..', '..', '..')

test('the app and the engine use the same "not advice" words', () => {
  const py = readFileSync(join(ROOT, 'engine/src/tearsheet/wording.py'), 'utf8')
  expect(py).toContain(`ADVICE_SHORT = "${ADVICE_SHORT}"`)
  expect(ADVICE_LINE.startsWith(ADVICE_SHORT)).toBe(true)
})

test('the app and the engine say the same of Massive’s analyst add-on', () => {
  const py = readFileSync(join(ROOT, 'engine/src/tearsheet/wording.py'), 'utf8')
  expect(py).toContain(`ANALYSTS_UNTESTED = "${ANALYSTS_UNTESTED}"`)
  expect(ANALYSTS_UNTESTED).toBe('Not yet tested with a real paid plan.')
})

test('the app and the engine use the same line under Dig deeper’s AI take', () => {
  const py = readFileSync(join(ROOT, 'engine/src/tearsheet/wording.py'), 'utf8')
  expect(py).toContain(`TAKE_LINE = "${TAKE_LINE}"`)
})

test('the confirm wording matches the engine', () => {
  // The Refresh confirm's line under its sections (shell/refresh.ts), kept in wording.py too.
  const py = readFileSync(join(ROOT, 'engine/src/tearsheet/wording.py'), 'utf8')
  expect(py.match(/^ALWAYS_REDONE = \(?\s*"([^"]+)"/m)?.[1]).toBe(ALWAYS_REDONE)
  expect(ALWAYS_REDONE).toBe('Rating, range, score and valuation are always worked out again from today’s data.')
})

test('no older "not advice" wording, log label or beta wording is left in the app, the engine, the README or the release notes', () => {
  // The two wordings before S6 (docs/launch/launch-readiness.md), and the first one's variants;
  // the prediction log's label before the pass marks, with the setting that turned it; and the
  // beta's first readers, before it was public.
  const old = ['Research data, not investment advice', 'Research to read, not investment advice', 'Reports are general research, not personalised', 'not conclusive', 'conclusive_after', 'few friends']
  let found = ''
  for (const phrase of old) {
    try {
      found += execFileSync('git', ['grep', '-n', '-F', phrase, '--', 'app/src', 'engine/src', 'engine/tests', 'README.md', 'scripts/release', ':!app/src/shared/wording.test.ts'], {
        cwd: ROOT,
        encoding: 'utf8'
      })
    } catch {
      // git grep exits 1 when nothing matches.
    }
  }
  expect(found).toBe('')
})
