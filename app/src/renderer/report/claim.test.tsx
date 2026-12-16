// The flag sheet names what is flagged: the claim's sentence, its sources and its section, read
// from the report's own HTML (useReport.ts), in the Summary and in the full report.

import { describe, expect, test } from 'vitest'

import { claimOf } from './useReport'

const claim = (id: string, text: string, sources: string[]) =>
  `<div class="cl"><p>${text}</p><div class="meta">${sources.map((s, i) => `<details class="src"><summary class="chip"><sup>${i + 1}</sup>${s}</summary><div class="quote">“…”</div></details>`).join('')}<a class="flag" href="tearsheet://flag/${id}">Flag</a></div></div>`
const SUMMARY = `<ol class="kp"><li><span class="sec"><span class="no">4.</span> The business <small class="orig">Written 16 Nov</small></span>${claim('c1', 'Revenue grew 6%.', ['10-K, Item 1', '10-K, Item 1', '10-K, Item 7'])}</li></ol>`
const FULL = `<section class="rsec"><h3><span class="no">5.</span> Risks</h3>${claim('c2', 'Prices are volatile.', ['10-K, Item 1A'])}</section>`

describe('claimOf', () => {
  test('a point in the Summary: its sentence, each source once, and its section', () => {
    expect(claimOf(SUMMARY, 'c1')).toEqual({ text: 'Revenue grew 6%.', source: '10-K, Item 1; 10-K, Item 7 · section 4, The business' })
  })

  test('a claim in the full report, under its section’s heading', () => {
    expect(claimOf(FULL, 'c2')).toEqual({ text: 'Prices are volatile.', source: '10-K, Item 1A · section 5, Risks' })
  })

  test('a claim the report hasn’t got, or no report, gives nothing', () => {
    expect(claimOf(SUMMARY, 'c9')).toEqual({ text: null, source: null })
    expect(claimOf(undefined, 'c1')).toEqual({ text: null, source: null })
  })
})
