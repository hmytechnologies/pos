import { expect, it } from 'vitest'
import { formatDate, formatDateTime, formatTZS, parseDate } from './format'

it('shows UTC timestamps as DD/MM/YYYY HH:mm in EAT', () => {
  expect(formatDateTime('2026-12-07T22:30:00Z')).toBe('08/12/2026 01:30')
})

it('reorders a plain API date without shifting its calendar day', () => {
  expect(formatDate('2026-12-08')).toBe('08/12/2026')
  expect(formatDate('2024-02-29')).toBe('29/02/2024')
})

it('formats TZS without decimals and rounds half up for display', () => {
  expect(formatTZS('12500.00')).toBe('TZS 12,500')
  expect(formatTZS('12500.50')).toBe('TZS 12,501')
  expect(formatTZS('12500.49')).toBe('TZS 12,500')
  expect(formatTZS('0.00')).toBe('TZS 0')
  expect(formatTZS('333.33', 2)).toBe('TZS 333.33')
  expect(formatTZS('0.01', 2)).toBe('TZS 0.01')
})

it('reads typed DD/MM/YYYY dates and rejects impossible ones', () => {
  expect(parseDate('09/12/2026')).toBe('2026-12-09')
  expect(parseDate(' 1/2/2026 ')).toBe('2026-02-01')
  expect(parseDate('31/02/2026')).toBeNull()
  expect(parseDate('2026-12-09')).toBeNull()
})
