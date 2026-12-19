// The mac sign steps (electron-builder's mac.sign, chosen in build/signing.cjs). build/adhocSign.cjs
// and build/developerIdSign.cjs are their entry files.
//
// Both skip the engine's data files. The signing library electron-builder uses signs every file
// that looks binary, so it signed about 8,000 of the engine's 16,000 files (.pyc, .dat, .npy...)
// one at a time, each with a timestamp from Apple in a Developer ID build: about an hour. Only the
// engine's programs (Mach-O files: its interpreter, .so and .dylib files, about 180) need a
// signature of their own. Its data files are sealed by the app's signature like any other resource.
// Electron's own files are signed as electron-builder always signed them.
//
// A build without a Developer ID also signs with "-" whatever identity electron-builder found:
// electron-builder searches the keychain for "-" as part of a name before it falls back to ad hoc,
// and once the owner's Developer ID was in their keychain (18 Dec 2026), the hyphen in their name
// matched. Every test and unsigned build was then signed with that Developer ID.
const { closeSync, openSync, readSync } = require('node:fs')
const { dirname, join, sep } = require('node:path')

// The first four bytes of a Mach-O program or library, read big-endian: 32- and 64-bit in either
// byte order, and universal ("fat") files.
const MACHO_MAGIC = new Set([0xfeedface, 0xfeedfacf, 0xcefaedfe, 0xcffaedfe, 0xcafebabe, 0xbebafeca])

// True if the file starts like a Mach-O. A file it can't read (a folder, a missing file) counts as
// one, so it is left to the signing library rather than skipped.
function isMachO(file) {
  let fd
  try {
    fd = openSync(file, 'r')
    const head = Buffer.alloc(4)
    if (readSync(fd, head, 0, 4, 0) < 4) return false
    return MACHO_MAGIC.has(head.readUInt32BE(0))
  } catch {
    return true
  } finally {
    if (fd !== undefined) closeSync(fd)
  }
}

// The signing options with one more ignore rule: a file in the engine that isn't a program.
//
// The rules go to the signing library as one function. osx-sign 1.3.3 keeps an ignore that is a
// single rule but drops a list of rules without a word (its validateOptsIgnore returns nothing for
// an array), and a list here once signed every data file anyway. Each earlier rule is checked the
// way osx-sign checks it: a function is called, anything else is matched as a pattern.
function skipEngineData(opts) {
  const engine = join(opts.app, 'Contents', 'Resources', 'engine') + sep
  const before = opts.ignore === undefined ? [] : [].concat(opts.ignore)
  const skippedBefore = (file) => before.some((rule) => (typeof rule === 'function' ? rule(file) : file.match(rule) !== null))
  return { ...opts, ignore: (file) => skippedBefore(file) || (file.startsWith(engine) && !isMachO(file)) }
}

// @electron/osx-sign, the library electron-builder signs with. It's found from electron-builder's
// own folder, so a copy nested under it is found too.
function osxSign() {
  const builder = dirname(require.resolve('app-builder-lib'))
  return require(require.resolve('@electron/osx-sign', { paths: [builder] }))
}

const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms))

// A build without a Developer ID: ad hoc, with no timestamp.
async function adhocSign(opts, signApp = osxSign().signApp) {
  console.log(`  • signing ad hoc (no Developer ID), engine programs only  file=${opts.app}`)
  await signApp(skipEngineData({ ...opts, identity: '-', identityValidation: false, timestamp: 'none' }))
}

// A Developer ID build: the identity and options electron-builder chose. Tried up to three more
// times, 5, 10 and 15 seconds apart, as electron-builder's own sign step does, because Apple's
// timestamp service sometimes fails a request.
async function developerIdSign(opts, signApp = osxSign().signApp, pause = wait) {
  console.log(`  • signing with the Developer ID, engine programs only  file=${opts.app}`)
  const signed = skipEngineData(opts)
  for (let attempt = 1; ; attempt++) {
    try {
      return await signApp(signed)
    } catch (error) {
      if (attempt > 3) throw error
      console.log(`  • signing failed (${error.message}); trying again`)
      await pause(5000 * attempt)
    }
  }
}

module.exports = { isMachO, skipEngineData, osxSign, adhocSign, developerIdSign }
