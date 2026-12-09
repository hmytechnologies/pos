import { expect, it } from 'vitest'
import { PAGE_SIZE } from '../products/api'
import { EMPTY_FILTERS, historyFilters, salesParams } from './api'

it('builds inclusive EAT dates and all history filters for the API', () => {
  const { filters, errors } = historyFilters({ ...EMPTY_FILTERS, date_from: '01/12/2026', date_to: '09/12/2026', number: ' ZNZ1 ', cashier: '3', status: 'voided', min_total: '0', max_total: '5000.50', offset: 50 })
  expect(errors).toEqual({})
  expect(salesParams(filters)).toEqual({ date_from: '2026-12-01', date_to: '2026-12-09', number: 'ZNZ1', cashier: 3, status: 'voided', min_total: '0', max_total: '5000.50', offset: 0, limit: PAGE_SIZE })
  expect(salesParams(EMPTY_FILTERS)).toMatchObject({ cashier: undefined, number: undefined, status: undefined, date_from: undefined, min_total: undefined })
})

it('rejects invalid dates, reversed ranges and malformed amounts before querying', () => {
  expect(historyFilters({ ...EMPTY_FILTERS, date_from: '31/02/2026' }).errors).toHaveProperty('date_from')
  expect(historyFilters({ ...EMPTY_FILTERS, date_from: '10/12/2026', date_to: '09/12/2026' }).errors).toHaveProperty('date_to')
  expect(historyFilters({ ...EMPTY_FILTERS, min_total: '2', max_total: '1' }).errors).toHaveProperty('max_total')
  for (const min_total of ['-1', 'abc', '1.234', '1e3']) expect(historyFilters({ ...EMPTY_FILTERS, min_total }).errors).toHaveProperty('min_total')
})
