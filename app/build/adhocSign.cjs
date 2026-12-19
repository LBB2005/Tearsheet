// electron-builder's mac.sign step for a build without a Developer ID (build/signing.cjs): a test
// build, or a release built with no certificate in the environment. It signs the app ad hoc, which
// Apple silicon needs before the renamed app will run.
//
// electron-builder signs ad hoc by itself when mac.identity is "-", but first it searches the
// keychain using "-" as part of a name, and any identity whose name has a hyphen matches. Once the
// owner's Developer ID was in his keychain (18 Dec 2026), his hyphenated name matched. Every test
// and unsigned build then signed with that Developer ID, with a timestamp from Apple for each of
// about 5,600 files, which took about an hour. Whatever identity electron-builder found, this
// signs with "-" and asks for no timestamp.
const { dirname } = require('node:path')

// @electron/osx-sign, the library electron-builder signs with. It's found from electron-builder's
// own folder, so a copy nested under it is found too.
function osxSign() {
  const builder = dirname(require.resolve('app-builder-lib'))
  return require(require.resolve('@electron/osx-sign', { paths: [builder] }))
}

async function adhocSign(opts, signApp = osxSign().signApp) {
  console.log(`  • signing ad hoc (no Developer ID)  file=${opts.app}`)
  await signApp({ ...opts, identity: '-', identityValidation: false, timestamp: 'none' })
}

exports.osxSign = osxSign
exports.adhocSign = adhocSign
exports.default = (opts) => adhocSign(opts)
