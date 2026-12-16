// `import face from './x.woff2?inline'` gives the font as a data: address, for the report's frame,
// which has no files beside it (src/renderer/appearance/report.ts). Vite does this itself in a build
// but not in the dev server or the tests, so this does it the same way in all three.

import { readFileSync } from 'node:fs'

import type { Plugin } from 'vite'

const FONT = /\.woff2\?inline$/

export const inlineFonts: Plugin = {
  name: 'tearsheet-inline-fonts',
  enforce: 'pre',
  load(id) {
    if (!FONT.test(id)) return null
    return `export default ${JSON.stringify(`data:font/woff2;base64,${readFileSync(id.replace(/\?inline$/, '')).toString('base64')}`)}`
  }
}
