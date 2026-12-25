// The list of every site Tearsheet contacts or opens (docs/addresses.json), checked against the
// app's own source. The engine's half is engine/tests/test_addresses.py.

import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'

import { expect, test } from 'vitest'

import { HOSTS, SIGN_IN_HOSTS } from '../main/external'

const ROOT = join(__dirname, '..', '..', '..')
const read = (path: string) => readFileSync(join(ROOT, path), 'utf8')
const listed = (): Record<string, { groups: string[] }> => JSON.parse(read('docs/addresses.json'))

test('the app names no site that isn’t listed', () => {
  const known = listed()
  const named = new Map<string, string>()
  for (const folder of ['app/src/main', 'app/src/preload', 'app/src/shared'])
    for (const file of readdirSync(join(ROOT, folder), { recursive: true, withFileTypes: true })) {
      // Tests, and the folders of test data (main/probe.fixtures), are not part of the app.
      if (!file.isFile() || /\.test\.tsx?$/.test(file.name) || file.parentPath.includes('.fixtures')) continue
      const path = join(file.parentPath, file.name)
      for (const [, site] of readFileSync(path, 'utf8').matchAll(/https?:\/\/([A-Za-z0-9.-]*[A-Za-z0-9])/g)) named.set(site.toLowerCase(), file.name)
    }
  expect([...named.keys()]).toEqual(expect.arrayContaining(['api.github.com', 'raw.githubusercontent.com', 'claude.ai']))
  expect([...named].filter(([site]) => !(site in known))).toEqual([])
})

test('every site a link may open is listed as opened in the browser', () => {
  const known = listed()
  const missing = [...HOSTS, ...SIGN_IN_HOSTS, 'news sites'].filter((site) => !known[site]?.groups.includes('browser'))
  expect(missing).toEqual([])
})

test('a signed copy looks for updates on GitHub, in this repository, and nowhere else', () => {
  const signing = read('app/build/signing.cjs')
  expect(signing.match(/provider: '[^']+'/g)).toEqual(["provider: 'github'"])
  expect(signing).toContain("const REPO = { owner: 'LBB2005', repo: 'Tearsheet' }")
})

test('the window itself may make no request', () => {
  expect(read('app/src/renderer/index.html')).toContain("connect-src 'none'")
})
