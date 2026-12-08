import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { HealthBadge } from './HealthBadge'

describe('HealthBadge', () => {
  it.each([
    [undefined, 'Checking…'],
    [true, 'Online'],
    [false, 'Offline'],
  ])('online=%s shows %s', (online, label) => {
    render(<HealthBadge online={online} />)
    expect(screen.getByRole('status').textContent).toBe(label)
  })
})
