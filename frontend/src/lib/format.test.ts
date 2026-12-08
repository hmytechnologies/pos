import { expect, it } from 'vitest'
import { formatDate, formatDateTime } from './format'

it('shows UTC timestamps as DD/MM/YYYY HH:mm in EAT', () => {
  expect(formatDateTime('2026-12-07T22:30:00Z')).toBe('08/12/2026 01:30')
})

it('reorders a plain API date without shifting its calendar day', () => {
  expect(formatDate('2026-12-08')).toBe('08/12/2026')
  expect(formatDate('2024-02-29')).toBe('29/02/2024')
})
