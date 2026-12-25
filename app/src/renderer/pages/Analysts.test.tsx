// The Analyst ratings view in the panel beside the report, as Liam uses it: a part of the
// report's Analyst ratings panel opens it on the matching tab, the tabs and the side filter
// switch it, pointing at a row reads it out, and when analystdb is off it says so quietly and
// can try again. Its answers come from the fake bridge, built from saved real ones.

import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { beforeEach, describe, expect, test } from 'vitest'

import { analysts, MASSIVE_REASONS, massiveAnalysts } from '../test/analysts'
import { openReport, renderApp } from '../test/app'
import { bridge, fail, ok, openView } from '../test/bridge'
import { fullNumbers } from '../test/reportNumbers'
import { sizeReportPage } from '../test/screen'

beforeEach(() => {
  bridge.getReportNumbers.mockImplementation(async (id: string) => ok(fullNumbers(id)))
  bridge.getAnalysts.mockImplementation(async (id: string) => ok(analysts(id)))
})

async function reportOpen() {
  const app = await renderApp()
  sizeReportPage()
  await openReport(app.user)
  return app
}

const pane = async () => within(await screen.findByRole('region', { name: 'Analyst ratings' }))
const vread = () => document.querySelector('.vpane .vread')?.textContent ?? ''
// What the line says while nothing is pointed at.
const REST = 'Point at anything here to read it out.'
const bodyRows = (p: ReturnType<typeof within>) => p.getAllByRole('row').slice(1)

describe('opening the view from the report', () => {
  test('a Buy, Hold or Sell link opens the firms on that side', async () => {
    await reportOpen()
    openView('analysts', 'hold')
    const view = await pane()
    await view.findByText('Morgan Stanley')
    expect(bridge.getAnalysts).toHaveBeenCalledWith('r-aapl-2')
    expect(bodyRows(view)).toHaveLength(6)
    expect(view.getByRole('button', { name: 'Hold 6' })).toHaveAttribute('aria-pressed', 'true')
    expect(view.getByRole('tab', { name: 'Firms 38' })).toHaveAttribute('aria-selected', 'true')
  })

  test('opening another side while it is open switches to it', async () => {
    await reportOpen()
    openView('analysts', 'buy')
    const view = await pane()
    await view.findByText('UBS')
    openView('analysts', 'sell')
    await waitFor(() => expect(view.getByRole('button', { name: 'Sell 0' })).toHaveAttribute('aria-pressed', 'true'))
    expect(view.getByText('No firm rates it Sell.')).toBeInTheDocument()
  })

  test('the tab and side come back when it opens again', async () => {
    const { user } = await reportOpen()
    openView('analysts', 'hold')
    let view = await pane()
    await view.findByText('Morgan Stanley')
    await user.click(view.getByRole('tab', { name: 'Recent changes 20' }))
    openView('economy', null)
    await screen.findByRole('region', { name: 'Economy' })
    openView('analysts', null)
    view = await pane()
    await waitFor(() => expect(view.getByRole('tab', { name: 'Recent changes 20' })).toHaveAttribute('aria-selected', 'true'))
  })
})

describe('the firms', () => {
  test('each firm shows its rating, target, date and track record', async () => {
    await reportOpen()
    openView('analysts', 'firms')
    const view = await pane()
    const ubs = (await view.findByText('UBS')).closest('tr') as HTMLElement
    expect(within(ubs).getAllByRole('cell').map((c) => c.textContent)).toEqual(['UBS', 'Buy', '$700', 'Nov 4', '#38 of 77', '−0.5%'])
    const stonex = view.getByText('StoneX').closest('tr') as HTMLElement
    expect(within(stonex).getByText('not ranked')).toBeInTheDocument()
    expect(within(stonex).getByText('not enough data')).toBeInTheDocument()
    expect(bodyRows(view)).toHaveLength(38)
  })

  test('the side filter shows one side or all of them', async () => {
    const { user } = await reportOpen()
    openView('analysts', 'firms')
    const view = await pane()
    await view.findByText('UBS')
    await user.click(view.getByRole('button', { name: 'Hold 6' }))
    expect(bodyRows(view)).toHaveLength(6)
    await user.click(view.getByRole('button', { name: 'All 38' }))
    expect(bodyRows(view)).toHaveLength(38)
  })

  test('pointing at a firm reads it out', async () => {
    await reportOpen()
    openView('analysts', 'firms')
    const view = await pane()
    const row = (await view.findByText('UBS')).closest('tr') as HTMLElement
    fireEvent.pointerEnter(row)
    expect(vread()).toBe(
      'UBS rates it Buy with a $700.00 target (4 Nov 2026). Track record: #38 of 77 ranked firms; its rating calls averaged −0.5% against the S&P 500.'
    )
    fireEvent.pointerLeave(row.closest('tbody') as HTMLElement)
    expect(vread()).toBe(REST)
    fireEvent.focus(row)
    expect(vread()).toContain('UBS rates it Buy')
    fireEvent.blur(row)
    expect(vread()).toBe(REST)
  })

  test('track records that didn’t load say so', async () => {
    const firms = analysts().firms!.map((f) => ({ ...f, rank: null, rank_text: '—', avg_excess: null, excess_text: '—' }))
    bridge.getAnalysts.mockResolvedValue(ok(analysts('r-aapl-2', { firms, ranked_of: null, tracks_asof_text: null, firms_note: 'Track records didn’t load: analystdb isn’t answering.' })))
    await reportOpen()
    openView('analysts', 'firms')
    const view = await pane()
    expect(await view.findByText('Track records didn’t load: analystdb isn’t answering.')).toBeInTheDocument()
    expect(view.getByText('UBS')).toBeInTheDocument()
  })
})

describe('the recent changes', () => {
  test('list the 20 latest, each with what changed', async () => {
    const { user } = await reportOpen()
    openView('analysts', 'firms')
    const view = await pane()
    await view.findByText('UBS')
    await user.click(view.getByRole('tab', { name: 'Recent changes 20' }))
    expect(bodyRows(view)).toHaveLength(20)
    expect(within(bodyRows(view)[0]).getAllByRole('cell').map((c) => c.textContent)).toEqual(['Nov 4', 'UBS', 'Maintained', 'Buy', '$730 → $700'])
    fireEvent.pointerEnter(bodyRows(view)[0])
    expect(vread()).toBe('UBS maintained Buy and cut its target from $730.00 to $700.00 on 4 Nov 2026.')
  })

  test('that didn’t load say so', async () => {
    bridge.getAnalysts.mockResolvedValue(ok(analysts('r-aapl-2', { changes: null, changes_note: 'Recent changes didn’t load: analystdb isn’t answering.' })))
    await reportOpen()
    openView('analysts', 'changes')
    const view = await pane()
    expect(await view.findByText('Recent changes didn’t load: analystdb isn’t answering.')).toBeInTheDocument()
    expect(view.getByRole('tab', { name: 'Recent changes' })).toHaveAttribute('aria-selected', 'true')
  })
})

describe('the trust check', () => {
  test('compares our targets with S&P Global’s', async () => {
    await reportOpen()
    openView('analysts', 'check')
    const view = await pane()
    const hero = await view.findByRole('group', { name: 'Average target against S&P Global' })
    expect(within(hero).getByText('$587.92')).toBeInTheDocument()
    expect(within(hero).getByText('$650.01')).toBeInTheDocument()
    expect(within(hero).getByText('−9.6%')).toBeInTheDocument()
    expect(within(hero).getByText('outside the 3% tolerance')).toBeInTheDocument()
    expect(bodyRows(view)).toHaveLength(8)
    expect(view.getByText('S&P Global, fetched Nov 6', { exact: false })).toBeInTheDocument()
    fireEvent.pointerEnter(bodyRows(view)[0])
    expect(vread()).toBe('Average target: analystdb $587.92, S&P Global $650.01, 9.6% lower; outside the 3% tolerance.')
  })

  test('without S&P Global’s figures says so', async () => {
    bridge.getAnalysts.mockResolvedValue(ok(analysts('r-aapl-2', { check: null, check_note: 'S&P Global has no figures for AMD as of 6 Nov 2026.' })))
    await reportOpen()
    openView('analysts', 'check')
    const view = await pane()
    expect(await view.findByText('S&P Global has no figures for AMD as of 6 Nov 2026.')).toBeInTheDocument()
  })
})

describe('what it always says', () => {
  test('its source, its date and that it is general research, not personalised investment advice', async () => {
    await reportOpen()
    openView('analysts', 'firms')
    const view = await pane()
    await view.findByText('UBS')
    expect(view.getByText('AMD · analystdb, as of Nov 6')).toBeInTheDocument()
    expect(view.getByText(/General research, not personalised investment advice\./)).toBeInTheDocument()
    expect(view.getByText(/Track records as of Nov 7/)).toBeInTheDocument()
  })

  test('a source that missed analystdb’s evening run, and a day rebuilt from history', async () => {
    bridge.getAnalysts.mockResolvedValue(ok(analysts('r-aapl-2', { stale: ['yahoo', 'fmp'], rebuilt: true })))
    await reportOpen()
    openView('analysts', 'firms')
    const view = await pane()
    expect(await view.findByText('Some of this may be out of date: yahoo and fmp missed analystdb’s last evening run.')).toBeInTheDocument()
    expect(view.getByText(/rebuilt from history/)).toBeInTheDocument()
  })
})

describe('Massive’s view', () => {
  const summary = (p: ReturnType<typeof within>) => p.getAllByRole('row').map((r: HTMLElement) => r.textContent)
  const NO_KEY = 'Add your Massive key in Settings to see analyst ratings.'

  test('has a summary of its figures and the reasons for what it leaves out, in two tabs', async () => {
    bridge.getAnalysts.mockResolvedValue(ok(massiveAnalysts()))
    await reportOpen()
    openView('analysts', null)
    const view = await pane()
    await view.findByText('Analysts counted')
    expect(view.getAllByRole('tab').map((t) => t.textContent)).toEqual(['Summary', 'Recent changes 2'])
    expect(view.getByRole('tab', { name: 'Summary' })).toHaveAttribute('aria-selected', 'true')
    expect(view.getByRole('tabpanel', { name: 'Summary' })).toBeInTheDocument()
    expect(summary(view)).toEqual([
      'Analysts counted21',
      'Buy12',
      'Hold7',
      'Sell2',
      'Average target$140.00 from 19 analysts',
      'High target$180.00',
      'Low target$95.00'
    ])
    for (const reason of MASSIVE_REASONS) expect(view.getByText(reason)).toBeInTheDocument()
    expect(view.getByText('ZZZT · Massive, as of Dec 18')).toBeInTheDocument()
    expect(view.queryByText(/analystdb/)).toBeNull()
  })

  test('says it is not tested with a real paid plan, in both tabs', async () => {
    bridge.getAnalysts.mockResolvedValue(ok(massiveAnalysts()))
    const { user } = await reportOpen()
    openView('analysts', null)
    const view = await pane()
    const foot = 'Source: Massive. Not yet tested with a real paid plan. General research, not personalised investment advice.'
    expect(await view.findByText(foot)).toBeInTheDocument()
    await user.click(view.getByRole('tab', { name: 'Recent changes 2' }))
    expect(view.getByText(foot)).toBeInTheDocument()
  })

  test('pointing at a figure reads it out', async () => {
    bridge.getAnalysts.mockResolvedValue(ok(massiveAnalysts()))
    await reportOpen()
    openView('analysts', null)
    const view = await pane()
    const row = (await view.findByText('Average target')).closest('tr') as HTMLElement
    fireEvent.pointerEnter(row)
    expect(vread()).toBe('The average price target is $140.00, from 19 analysts.')
    fireEvent.pointerLeave(row.closest('tbody') as HTMLElement)
    expect(vread()).toBe(REST)
  })

  test('a figure Massive didn’t give reads "not given", not 0', async () => {
    const rows = massiveAnalysts().summary!.map((r) => (r.label === 'Hold' ? { ...r, text: 'not given', readout: 'Massive gave no figure for this.' } : r))
    bridge.getAnalysts.mockResolvedValue(ok(massiveAnalysts({ summary: rows })))
    await reportOpen()
    openView('analysts', null)
    const view = await pane()
    await view.findByText('Analysts counted')
    expect(summary(view)[2]).toBe('Holdnot given')
  })

  test('after a stock split it shows the line for it first, and no target', async () => {
    const line = 'Price targets are not shown. This company split its stock on 1 Sep 2026, and Tearsheet cannot tell which share units Massive’s targets are in.'
    bridge.getAnalysts.mockResolvedValue(ok(massiveAnalysts({ summary: massiveAnalysts().summary!.slice(0, 4), summary_notes: [line, ...MASSIVE_REASONS] })))
    await reportOpen()
    openView('analysts', null)
    const view = await pane()
    const said = await view.findByText(line)
    expect(said.compareDocumentPosition(view.getByText(MASSIVE_REASONS[0])) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(view.queryByRole('cell', { name: /target/ })).toBeNull()
  })

  test('lists the recent changes with the line about old targets above them', async () => {
    const line = 'Targets set before the split on 1 Sep 2026 are not shown. They may be in the old share units.'
    bridge.getAnalysts.mockResolvedValue(ok(massiveAnalysts({ changes_line: line })))
    const { user } = await reportOpen()
    openView('analysts', null)
    const view = await pane()
    await user.click(await view.findByRole('tab', { name: 'Recent changes 2' }))
    expect(view.getAllByRole('columnheader').map((c) => c.textContent)).toEqual(['Date', 'Firm', 'Change', 'Rating', 'Target'])
    expect(bodyRows(view).map((r: HTMLElement) => within(r).getAllByRole('cell').map((c) => c.textContent))).toEqual([
      ['Dec 15', 'Example Firm One', 'Upgrade', 'Hold → Buy', '$120 → $140'],
      ['Dec 2', 'Example Firm Two', 'Reinstates', 'Neutral', '—']
    ])
    expect(view.getByText(line).compareDocumentPosition(view.getByRole('table')) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  test('without its changes says so on that tab', async () => {
    bridge.getAnalysts.mockResolvedValue(ok(massiveAnalysts({ changes: null, changes_note: 'Massive didn’t answer for the recent changes.' })))
    const { user } = await reportOpen()
    openView('analysts', null)
    const view = await pane()
    await user.click(await view.findByRole('tab', { name: 'Recent changes' }))
    expect(view.getByText('Massive didn’t answer for the recent changes.')).toBeInTheDocument()
  })

  test.each(['firms', 'check', 'buy'])('arriving while the helper’s own tab is chosen (%s) shows the summary', async (item) => {
    bridge.getAnalysts.mockResolvedValue(ok(massiveAnalysts()))
    await reportOpen()
    openView('analysts', item)
    const view = await pane()
    expect(await view.findByText('Analysts counted')).toBeInTheDocument()
    expect(view.getByRole('tab', { name: 'Summary' })).toHaveAttribute('aria-selected', 'true')
  })

  test('with no key it asks for one, with nothing to try again', async () => {
    bridge.getAnalysts.mockResolvedValue(ok(massiveAnalysts({ state: 'off', note: NO_KEY, summary: null, summary_notes: [], changes: null })))
    await reportOpen()
    openView('analysts', null)
    const view = await pane()
    expect(await view.findByText(NO_KEY)).toBeInTheDocument()
    expect(view.queryByRole('button', { name: 'Try again' })).toBeNull()
  })
})

describe('when analystdb can’t answer', () => {
  test('the view says so quietly and can try again', async () => {
    bridge.getAnalysts.mockResolvedValueOnce(ok(analysts('r-aapl-2', { ...quiet('down'), note: 'Analyst ratings: analystdb isn’t answering.' })))
    const { user } = await reportOpen()
    openView('analysts', 'buy')
    const view = await pane()
    expect(await view.findByText('Analyst ratings: analystdb isn’t answering.')).toBeInTheDocument()
    expect(view.queryByRole('tab')).toBeNull()
    await user.click(view.getByRole('button', { name: 'Try again' }))
    expect(await view.findByText('UBS')).toBeInTheDocument()
    expect(bridge.getAnalysts).toHaveBeenCalledTimes(2)
  })

  test('a company analystdb has nothing for says so', async () => {
    bridge.getAnalysts.mockResolvedValue(ok(analysts('r-aapl-2', { ...quiet('missing'), note: 'Analyst ratings: analystdb has none for AMD as of 6 Nov 2026.' })))
    await reportOpen()
    openView('analysts', 'firms')
    const view = await pane()
    expect(await view.findByText('Analyst ratings: analystdb has none for AMD as of 6 Nov 2026.')).toBeInTheDocument()
  })

  test('with no source chosen it says so, with nothing to try again', async () => {
    bridge.getAnalysts.mockResolvedValue(ok(analysts('r-aapl-2', { ...quiet('off'), note: 'Analyst ratings are off. Choose a source in Settings.' })))
    await reportOpen()
    openView('analysts', 'firms')
    const view = await pane()
    expect(await view.findByText('Analyst ratings are off. Choose a source in Settings.')).toBeInTheDocument()
    expect(view.queryByRole('button', { name: 'Try again' })).toBeNull()
    expect(view.queryByRole('tab')).toBeNull()
  })

  test('an engine that doesn’t answer gives the usual message', async () => {
    bridge.getAnalysts.mockResolvedValueOnce(fail('The engine stopped.'))
    const { user } = await reportOpen()
    openView('analysts', 'firms')
    const view = await pane()
    const alert = await view.findByRole('alert')
    expect(alert).toHaveTextContent('This view didn’t load. The engine stopped.')
    await user.click(within(alert).getByRole('button', { name: 'Try again' }))
    expect(await view.findByText('UBS')).toBeInTheDocument()
  })

  test('a call that throws gives the usual message too', async () => {
    bridge.getAnalysts.mockRejectedValueOnce(new Error('IPC closed'))
    await reportOpen()
    openView('analysts', 'firms')
    const view = await pane()
    expect(await view.findByRole('alert')).toHaveTextContent('This view didn’t load. IPC closed')
  })
})

function quiet(state: 'down' | 'missing' | 'off') {
  return { state, sides: null, target: null, n_firms: null, firms: null, changes: null, check: null, ranked_of: null, tracks_asof_text: null } as const
}
