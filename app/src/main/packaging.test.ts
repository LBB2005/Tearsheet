// The build settings (electron-builder.cjs, build/signing.cjs): signing switches on only from the
// environment, and without it the build is the old ad-hoc one (docs/launch/signing.md).

import { createRequire } from 'node:module'
import { mkdirSync, mkdtempSync, readFileSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

import { afterEach, describe, expect, test, vi } from 'vitest'

const require = createRequire(import.meta.url)
const APP = join(__dirname, '..', '..')
type SignOpts = Record<string, unknown> & { app: string }
type SignApp = (opts: SignOpts) => Promise<void>
const { adhocSign, developerIdSign, isMachO, skipEngineData } = require(join(APP, 'build', 'macSign.cjs')) as {
  adhocSign: (opts: SignOpts, signApp?: SignApp) => Promise<void>
  developerIdSign: (opts: SignOpts, signApp?: SignApp, wait?: (ms: number) => Promise<void>) => Promise<void>
  isMachO: (file: string) => boolean
  skipEngineData: (opts: SignOpts) => SignOpts & { ignore: (file: string) => boolean }
}
const { macSigning, notarizeWith, certificate } = require(join(APP, 'build', 'signing.cjs')) as {
  macSigning: (env: Record<string, string | undefined>) => { signed: boolean; notarize: string | null; why: string; mac: Record<string, unknown>; publish: unknown[] | null }
  notarizeWith: (env: Record<string, string | undefined>) => string | null
  certificate: (env: Record<string, string | undefined>) => string | null
}

const UNSIGNED_MAC = { target: [{ target: 'dir', arch: 'arm64' }], identity: '-', sign: 'build/adhocSign.cjs', hardenedRuntime: false, notarize: false }
const APPLE_ID = { APPLE_ID: 'a@example.com', APPLE_APP_SPECIFIC_PASSWORD: 'abcd-efgh-ijkl-mnop', APPLE_TEAM_ID: 'ABCDE12345' }

describe('signing is off until a certificate is in the environment', () => {
  test('no certificate: ad hoc, no hardened runtime, no notarization, no publish block', () => {
    for (const env of [{}, APPLE_ID, { CSC_LINK: '  ' }, { CSC_KEY_PASSWORD: 'x' }]) {
      const s = macSigning(env)
      expect(s.signed).toBe(false)
      expect(s.mac).toEqual(UNSIGNED_MAC)
      expect(s.publish).toBeNull()
    }
  })

  test('a test build is never signed with a Developer ID', () => {
    const s = macSigning({ TEARSHEET_TEST_BUILD: '1', CSC_LINK: '/certs/id.p12', ...APPLE_ID })
    expect(s.signed).toBe(false)
    expect(s.mac).toEqual(UNSIGNED_MAC)
    expect(s.why).toMatch(/test build/)
  })

  test('a .p12 or a keychain identity signs, with the hardened runtime and the entitlements', () => {
    expect(certificate({ CSC_LINK: '/certs/id.p12' })).toBe('CSC_LINK')
    expect(certificate({ CSC_NAME: 'Example Person (ABCDE12345)' })).toBe('CSC_NAME')
    for (const env of [{ CSC_LINK: '/certs/id.p12', CSC_KEY_PASSWORD: 'x' }, { CSC_NAME: 'Example Person (ABCDE12345)' }]) {
      const s = macSigning(env)
      expect(s.signed).toBe(true)
      expect(s.mac).toMatchObject({ hardenedRuntime: true, entitlements: 'build/entitlements.mac.plist', entitlementsInherit: 'build/entitlements.mac.plist', notarize: false })
      expect(s.mac).not.toHaveProperty('identity')
      expect(s.mac.sign).toBe('build/developerIdSign.cjs')
      expect(s.mac.artifactName).toBe('Tearsheet-${version}-${arch}.${ext}')
      expect(s.mac.target).toEqual([
        { target: 'dmg', arch: 'arm64' },
        { target: 'zip', arch: 'arm64' }
      ])
      expect(s.publish).toEqual([{ provider: 'github', owner: 'LBB2005', repo: 'Tearsheet', releaseType: 'draft' }])
      expect(s.why).toMatch(/not notarized/)
    }
  })

  test('notarization needs one full set of Apple credentials', () => {
    expect(notarizeWith(APPLE_ID)).toBe('apple-id')
    expect(notarizeWith({ APPLE_ID: 'a', APPLE_TEAM_ID: 'b' })).toBeNull()
    expect(notarizeWith({ APPLE_API_KEY: '/k.p8', APPLE_API_KEY_ID: 'K', APPLE_API_ISSUER: 'I' })).toBe('api-key')
    expect(notarizeWith({ APPLE_KEYCHAIN_PROFILE: 'tearsheet' })).toBe('keychain-profile')
    const s = macSigning({ CSC_NAME: 'X', ...APPLE_ID })
    expect(s.mac.notarize).toBe(true)
    expect(s.why).toBe('signed from CSC_NAME, notarized with apple-id')
  })
})

describe('electron-builder.cjs', () => {
  const SIGNING_VARS = ['CSC_LINK', 'CSC_NAME', 'TEARSHEET_TEST_BUILD']
  afterEach(() => vi.unstubAllEnvs())

  test('with no certificate it holds the settings the old electron-builder.yml had', () => {
    for (const name of SIGNING_VARS) vi.stubEnv(name, '')
    const path = join(APP, 'electron-builder.cjs')
    delete require.cache[path]
    const config = require(path)
    expect(config).toMatchObject({ appId: 'com.liamblackshawbrown.tearsheet', productName: 'Tearsheet', directories: { output: 'dist', buildResources: 'build' }, files: ['out/**/*', 'package.json'], afterPack: 'build/afterPack.cjs' })
    expect(config.electronFuses).toEqual({ runAsNode: false, enableNodeOptionsEnvironmentVariable: false, enableNodeCliInspectArguments: false })
    expect(config.mac).toEqual({ icon: 'build/icon.icns', category: 'public.app-category.finance', minimumSystemVersion: '15.0', ...UNSIGNED_MAC })
    expect(config).not.toHaveProperty('publish')
  })

  test('it asks for macOS 15, which the bundled Python libraries need, signed or not', () => {
    for (const env of [{ CSC_LINK: '', CSC_NAME: '' }, { CSC_LINK: '/certs/id.p12', CSC_NAME: '' }]) {
      vi.stubEnv('TEARSHEET_TEST_BUILD', '')
      for (const [name, value] of Object.entries(env)) vi.stubEnv(name, value)
      const path = join(APP, 'electron-builder.cjs')
      delete require.cache[path]
      expect(require(path).mac.minimumSystemVersion).toBe('15.0')
    }
  })

  test('the entitlements are the three an Electron app with a bundled Python needs, and no more', () => {
    const plist = readFileSync(join(APP, 'build', 'entitlements.mac.plist'), 'utf8').replace(/<!--[\s\S]*?-->/g, '')
    const keys = [...plist.matchAll(/<key>([^<]+)<\/key>/g)].map((m) => m[1])
    expect(keys).toEqual(['com.apple.security.cs.allow-jit', 'com.apple.security.cs.allow-unsigned-executable-memory', 'com.apple.security.cs.disable-library-validation'])
    expect(plist).not.toMatch(/app-sandbox|allow-dyld/)
  })
})

// Mach-O's first four bytes: 64-bit, as Apple silicon builds it.
const MACHO = Buffer.from([0xcf, 0xfa, 0xed, 0xfe, 7, 0, 0, 1])

// A Tearsheet.app with an engine holding one program (a .so) and one data file (a .pyc), and one
// data file outside the engine.
function fakeApp() {
  const app = join(mkdtempSync(join(tmpdir(), 'macsign-')), 'Tearsheet.app')
  const lib = join(app, 'Contents', 'Resources', 'engine', 'lib')
  mkdirSync(lib, { recursive: true })
  writeFileSync(join(lib, 'core.so'), MACHO)
  writeFileSync(join(lib, 'core.cpython-312.pyc'), Buffer.from([0xcb, 0x0d, 0x0d, 0x0a, 0, 0, 0, 0]))
  writeFileSync(join(app, 'Contents', 'Resources', 'icon.icns'), Buffer.from('icns\0\0\0\0'))
  return { app, lib }
}

describe('build/macSign.cjs, the sign steps', () => {
  test('isMachO knows a program from a data file', () => {
    const { app, lib } = fakeApp()
    expect(isMachO(join(lib, 'core.so'))).toBe(true)
    expect(isMachO(process.execPath)).toBe(true)
    expect(isMachO(join(lib, 'core.cpython-312.pyc'))).toBe(false)
    writeFileSync(join(lib, 'empty'), '')
    expect(isMachO(join(lib, 'empty'))).toBe(false)
    // Anything it can't read, a folder included, is left to the signing library.
    expect(isMachO(lib)).toBe(true)
    expect(isMachO(join(app, 'missing'))).toBe(true)
  })

  test('only the engine data is skipped; its programs and every other file are signed as before', () => {
    const { app, lib } = fakeApp()
    const builder = (file: string) => file.endsWith('.kext')
    const skipped = skipEngineData({ app, ignore: builder }).ignore
    expect(skipped(join(lib, 'core.cpython-312.pyc'))).toBe(true)
    expect(skipped(join(lib, 'core.so'))).toBe(false)
    expect(skipped(join(app, 'Contents', 'Resources', 'icon.icns'))).toBe(false)
    expect(skipped(join(app, 'Contents', 'Resources', 'engine.kext'))).toBe(true)
    expect(skipEngineData({ app }).ignore(join(lib, 'core.cpython-312.pyc'))).toBe(true)
    expect(skipEngineData({ app }).ignore(join(lib, 'core.so'))).toBe(false)
    // Rules osx-sign takes as text or a pattern still count.
    const patterns = skipEngineData({ app, ignore: ['icon\\.icns$', /\.kext$/] }).ignore
    expect(patterns(join(app, 'Contents', 'Resources', 'icon.icns'))).toBe(true)
    expect(patterns(join(app, 'Contents', 'Resources', 'engine.kext'))).toBe(true)
    expect(patterns(join(lib, 'core.so'))).toBe(false)
  })

  // osx-sign 1.3.3 keeps an ignore that is one rule but drops a list of rules without a word
  // (validateOptsIgnore returns nothing for an array), so a list signed every data file (18 Dec 2026).
  test('the skip rules reach osx-sign as one function, not a list it would drop', () => {
    const { app } = fakeApp()
    expect(typeof skipEngineData({ app, ignore: (file: string) => file.endsWith('.kext') }).ignore).toBe('function')
    expect(typeof skipEngineData({ app }).ignore).toBe('function')
  })

  // electron-builder reads identity "-" as a name to search for first, and a hyphen in a keychain
  // identity's name matched it, so unsigned and test builds signed with a Developer ID (18 Dec 2026).
  test('a build without a Developer ID signs ad hoc, whatever identity electron-builder found', async () => {
    const { app, lib } = fakeApp()
    const calls: SignOpts[] = []
    await adhocSign({ app, platform: 'darwin', type: 'distribution', identity: '0123456789ABCDEF0123456789ABCDEF01234567', identityValidation: false }, async (o) => {
      calls.push(o)
    })
    expect(calls).toHaveLength(1)
    expect(calls[0]).toMatchObject({ app, platform: 'darwin', type: 'distribution', identity: '-', identityValidation: false, timestamp: 'none' })
    expect((calls[0].ignore as (f: string) => boolean)(join(lib, 'core.cpython-312.pyc'))).toBe(true)
  })

  test('a Developer ID build keeps its identity and timestamps, skips the engine data, and retries', async () => {
    const { app, lib } = fakeApp()
    const calls: SignOpts[] = []
    const waits: number[] = []
    let failures = 2
    const signApp = async (o: SignOpts) => {
      calls.push(o)
      if (failures-- > 0) throw new Error('timestamp service unavailable')
    }
    await developerIdSign({ app, identity: 'ABCDEF', identityValidation: false }, signApp, async (ms) => {
      waits.push(ms)
    })
    expect(calls).toHaveLength(3)
    expect(waits).toEqual([5000, 10000])
    expect(calls[2]).toMatchObject({ app, identity: 'ABCDEF', identityValidation: false })
    expect(calls[2]).not.toHaveProperty('timestamp')
    expect((calls[2].ignore as (f: string) => boolean)(join(lib, 'core.cpython-312.pyc'))).toBe(true)
    await expect(developerIdSign({ app }, async () => { throw new Error('no') }, async () => {})).rejects.toThrow('no')
  })

  test('both use the signing library electron-builder signs with', () => {
    const mod = require(join(APP, 'build', 'macSign.cjs')) as { osxSign: () => { signApp: unknown } }
    expect(typeof mod.osxSign().signApp).toBe('function')
    for (const entry of ['adhocSign.cjs', 'developerIdSign.cjs']) {
      expect(typeof (require(join(APP, 'build', entry)) as { default: unknown }).default).toBe('function')
    }
  })
})
