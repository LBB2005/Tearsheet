import { render } from '@testing-library/react'
import { describe, expect, test } from 'vitest'

import { Spark } from './Spark'

describe('the move line', () => {
  test('needs two points; red when it ends below the report, with the no-move line inside', () => {
    expect(render(<Spark path={[0]} />).container.firstChild).toBeNull()
    const svg = render(<Spark path={[0, 0.03, -0.04]} />).container.querySelector('svg')!
    expect(svg).toHaveClass('down')
    const zero = Number(svg.querySelector('line.zero')!.getAttribute('y1'))
    expect(zero).toBeGreaterThan(3)
    expect(zero).toBeLessThan(23)
  })
  test('a flat line still draws, in neither colour', () => {
    const svg = render(<Spark path={[0, 0]} />).container.querySelector('svg')!
    expect(svg).toHaveClass('flat')
    expect(svg).not.toHaveClass('up')
    expect(svg.querySelector('path')!.getAttribute('d')).not.toContain('NaN')
  })
})
