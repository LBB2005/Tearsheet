import { readFileSync } from 'node:fs'

import { describe, expect, test } from 'vitest'

// The setup screen's horizon (setup.css; pages/Setup.tsx gives it its two boxes). What the look
// promises, kept here so a later edit can't quietly drop it: words never pass over the line, the
// picture is the look's own colours with its accent under each glow, and the three cards stand in
// a row only where there is the room.
const css = readFileSync(new URL('./setup.css', import.meta.url), 'utf8')
// One rule's declarations, by its whole selector at the start of a line.
const rule = (selector: string) => css.split(`\n${selector} {`)[1]?.split('}')[0] ?? ''

describe('the horizon', () => {
  test('only the question’s box scrolls, and the ground under it never does', () => {
    expect(rule('.setup .screen')).toMatch(/overflow: auto;/)
    expect(rule('.setup .ground')).not.toBe('')
    expect(rule('.setup .ground')).not.toMatch(/overflow/)
    // The ground gives up its spare room before the question scrolls, never the other way round.
    expect(rule('.setup .screen')).toMatch(/flex: 1 1 auto;/)
    expect(rule('.setup .ground')).toMatch(/flex: 0 \d{4,} /)
  })

  test('the sky and the ground are drawn in the look’s glows, with its accent under them', () => {
    for (const picture of [rule('.setup::before'), rule('.setup .ground::before')]) {
      for (const name of ['--accent-rgb', '--g1', '--g2', '--glow']) expect(picture).toContain(`var(${name})`)
    }
    // The ground itself is the look's base colour, so the foot's words read as they do elsewhere.
    expect(rule('.setup .ground::before')).toContain('var(--base)')
  })

  test('the three cards stand in a row where there is room, and are a list where there isn’t', () => {
    expect(rule('.setup .pick')).toMatch(/display: grid;/)
    expect(rule('.setup .pick')).not.toMatch(/grid-template-columns/)
    const row = css.split('\n@media (min-width: 800px) {')[1]?.split('\n}')[0] ?? ''
    expect(row).toMatch(/\.setup \.ask > \.pick \{[^}]*grid-template-columns: repeat\(3, minmax\(0, 1fr\)\);/)
  })

  test('nothing here moves for someone who asked for less motion', () => {
    const still = css.split('@media (prefers-reduced-motion: reduce) {')[1]?.split('\n}')[0] ?? ''
    expect(still).toMatch(/\.setup \*[^{]*\{[^}]*transition: none/)
  })
})
