import { expect, it } from 'vitest'
import { rateStatus, todayInEAT } from './labels'

it('uses the EAT calendar date across midnight, not the browser timezone', () => {
  expect(todayInEAT(new Date('2026-12-07T20:59:59Z'))).toBe('2026-12-07')
  expect(todayInEAT(new Date('2026-12-07T21:00:00Z'))).toBe('2026-12-08')
})

it.each([
  ['2026-12-09', null, 'Scheduled'],
  ['2026-12-08', null, 'Current'],
  ['2026-01-01', '2026-12-08', 'Current'],
  ['2026-01-01', '2026-12-07', 'Ended'],
  ['2026-01-01', null, 'Current'],
])('classifies %s to %s as %s with inclusive boundaries', (effective_from, effective_to, expected) => {
  expect(rateStatus({ effective_from, effective_to }, '2026-12-08')).toBe(expected)
})
