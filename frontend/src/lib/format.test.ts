import { expect, it } from 'vitest'
import { formatDateTime } from './format'

it('shows UTC timestamps as DD/MM/YYYY HH:mm in EAT', () => {
  expect(formatDateTime('2026-12-07T22:30:00Z')).toBe('08/12/2026 01:30')
})
