// electron-builder's mac.sign for a build without a Developer ID: a test build, or a release built
// with no certificate in the environment (build/signing.cjs). It signs ad hoc, which Apple silicon
// needs before the renamed app will run. The details are in build/macSign.cjs.
const { adhocSign } = require('./macSign.cjs')

exports.default = (opts) => adhocSign(opts)
