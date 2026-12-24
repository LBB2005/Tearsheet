import { readFileSync } from 'node:fs'

import { expect, test } from 'vitest'

// The filter column sits beside the list until there isn't the room, then goes above it. It must go
// full width and into columns exactly where it moves: between the two it once sat 270px wide above
// the table with the rest of the row blank (UI sweep, 15 Nov 2026: at 820 by 600 the predictions
// began 1,100px down).
const css = readFileSync(new URL('./log.css', import.meta.url), 'utf8')
// The rules at a container width, up to the brace that closes them at the start of a line.
const at = (query: string) => css.split(query)[1]?.split('\n}')[0] ?? ''

test('the filter column goes full width exactly where it moves above the list', () => {
  expect(css).toMatch(/\n\.logv \.split \{ display: grid; grid-template-columns: 260px minmax\(0, 1fr\); \}/)
  const narrow = at('@container (max-width: 790px) {')
  expect(narrow).toMatch(/\.logv \.split \{ grid-template-columns: minmax\(0, 1fr\); \}/)
  expect(narrow).toMatch(/\.logv \.lside \{[^}]*columns: 3 200px;/)
  // Both happen there and nowhere else, and nothing holds the column to a width of its own.
  expect(css.match(/\.split \{[^}]*grid-template-columns/g)).toHaveLength(2)
  expect(css).not.toMatch(/\.lside \{[^}]*max-width/)
})

// A row's cells and its template's columns have to agree at every width, or the cells wrap onto a
// second line: each narrower step names fewer columns and hides as many cells.
test('every width has as many columns as cells', () => {
  const columns = (block: string, face: string) => {
    const cols = block.match(new RegExp(`\\.logv (?:\\.ltable|\\.moves(?:, \\.logv \\.moves\\.withg)?|\\.${face}) \\{ --cols: ([^;]+);`))?.[1]
    return cols?.replace(/\([^)]*\)/g, '').trim().split(/\s+/).length
  }
  const wide = css.split('/* ---------- narrower')[0]
  const [first, second, third, fourth] = [840, 690, 600, 480].map((w) => at(`@container lmain (max-width: ${w}px) {`))
  expect(columns(wide, 'moves')).toBe(5)
  expect(second).toMatch(/\.c-tn \{ display: none; \}/)
  expect(columns(second, 'moves')).toBe(4)
  expect(fourth).toMatch(/\.moves \.c-made, \.logv \.moves \.c-gr \{ display: none; \}/)
  expect(columns(fourth, 'moves')).toBe(3)

  const checks = (block: string) => block.match(/\.logv \.checks \{ --cols: ([^;]+);/)?.[1].replace(/\([^)]*\)/g, '').trim().split(/\s+/).length
  expect(checks(wide)).toBe(9)
  expect(first).toMatch(/\.c-peer \{ display: none; \}/)
  expect(checks(first)).toBe(8)
  expect(second).toMatch(/\.c-checks \{ display: none; \}/)
  expect(checks(second)).toBe(7)
  expect(third).toMatch(/\.c-range \{ display: none; \}/)
  expect(checks(third)).toBe(6)
})

// Look at the page, 24 Dec 2026: the column is 112px and its lines don't wrap, so the words were cut
// to "Could not be grade".
test('“Could not be graded” wraps in its column in place of being cut', () => {
  expect(css).toMatch(/\.logv \.c-next \.gone \{ white-space: normal; \}/)
  expect(readFileSync(new URL('./List.tsx', import.meta.url), 'utf8')).toContain('<span className="gone">Could not be graded</span>')
})
