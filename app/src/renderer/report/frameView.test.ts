import { describe, expect, test, vi } from 'vitest'

import { openOn, postView, viewMessage, viewSaid } from './frameView'

describe('the report’s two views, in one page', () => {
  test('a view is asked for by message', () => {
    const post = vi.fn()
    postView({ contentWindow: { postMessage: post } } as unknown as HTMLIFrameElement, 'full')
    expect(post).toHaveBeenCalledWith({ tearsheetShowView: 'full' }, '*')
    expect(viewMessage('summary')).toEqual({ tearsheetShowView: 'summary' })
    // A frame that has gone is no error.
    expect(() => postView(null, 'full')).not.toThrow()
  })

  test('only the page’s own two words are heard back', () => {
    expect(viewSaid({ tearsheetReportView: 'full' })).toBe('full')
    expect(viewSaid({ tearsheetReportView: 'summary' })).toBe('summary')
    for (const other of [null, undefined, 'full', 3, {}, { tearsheetReportView: 'side' }, { tearsheetReportView: {} }]) expect(viewSaid(other)).toBeNull()
  })

  test('a page rendered on one view can open on the other', () => {
    expect(openOn('<body data-view="summary" class="x"><p>data-view="summary"</p>', 'full')).toBe('<body data-view="full" class="x"><p>data-view="summary"</p>')
    expect(openOn('<body>', 'full')).toBe('<body>')
  })
})
