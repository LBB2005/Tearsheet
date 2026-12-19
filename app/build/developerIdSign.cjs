// electron-builder's mac.sign for a build signed with a Developer ID (build/signing.cjs). It signs
// with the identity electron-builder chose, skipping the engine's data files. The details are in
// build/macSign.cjs.
const { developerIdSign } = require('./macSign.cjs')

exports.default = (opts) => developerIdSign(opts)
