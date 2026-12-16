import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test, vi } from 'vitest'

import { Tick } from './Tick'

test('a tick flips what it names, by its box or its words', async () => {
  const flip = vi.fn()
  render(<Tick on onFlip={flip}>Volume</Tick>)
  expect(screen.getByRole('checkbox', { name: 'Volume' })).toBeChecked()
  await userEvent.click(screen.getByText('Volume'))
  await userEvent.click(screen.getByRole('checkbox'))
  expect(flip).toHaveBeenCalledTimes(2)
})

test('with nothing behind it, it is off, greyed out, and says why', async () => {
  const flip = vi.fn()
  render(<Tick on off why="No peer prices are stored for this report." onFlip={flip}>Peers</Tick>)
  const box = screen.getByRole('checkbox', { name: 'Peers' })
  expect(box).toBeDisabled()
  expect(box).not.toBeChecked()
  expect(box.closest('label')).toHaveAttribute('title', 'No peer prices are stored for this report.')
  await userEvent.click(screen.getByText('Peers'))
  expect(flip).not.toHaveBeenCalled()
})
