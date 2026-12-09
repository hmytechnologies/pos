import { expect, it } from 'vitest'
import { PAGE_SIZE } from '../products/api'
import { EMPTY_FILTERS, sessionFilters, sessionParams } from './api'
import { varianceLabel } from './Report'

it('builds all history params with inclusive EAT dates and resets pagination', () => {
  const { filters, errors } = sessionFilters({ ...EMPTY_FILTERS, date_from: ' 01/12/2026 ', date_to: '09/12/2026', cashier: '3', register: '2', status: 'closed', offset: 50 })
  expect(errors).toEqual({})
  expect(sessionParams(filters)).toEqual({ date_from: '2026-12-01', date_to: '2026-12-09', cashier: 3, register: 2, status: 'closed', offset: 0, limit: PAGE_SIZE })
  expect(sessionParams(EMPTY_FILTERS)).toEqual({ date_from: undefined, date_to: undefined, cashier: undefined, register: undefined, status: undefined, offset: 0, limit: PAGE_SIZE })
  expect(sessionParams({ ...EMPTY_FILTERS, offset: PAGE_SIZE, status: 'open' })).toMatchObject({ offset: PAGE_SIZE, status: 'open' })
})

it('rejects impossible and reversed dates without sending filters', () => {
  expect(sessionFilters({ ...EMPTY_FILTERS, date_from: '31/02/2026' }).errors).toHaveProperty('date_from')
  expect(sessionFilters({ ...EMPTY_FILTERS, date_to: '2026-12-09' }).errors).toHaveProperty('date_to')
  expect(sessionFilters({ ...EMPTY_FILTERS, date_from: '10/12/2026', date_to: '09/12/2026' }).errors).toHaveProperty('date_to')
})

it('labels short, over and balanced without using colour or calculating variance', () => {
  expect(varianceLabel('-500.00')).toBe('Short')
  expect(varianceLabel('500.00')).toBe('Over')
  expect(varianceLabel('0.00')).toBe('Balanced')
})
