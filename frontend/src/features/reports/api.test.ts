import { QueryClient } from '@tanstack/react-query'
import { afterEach, expect, it, vi } from 'vitest'
import { api } from '../../lib/api'
import { checklistQuery, dailySalesQuery, dashboardQuery, paymentsQuery, reportDraft, reportFilters, reportParams, reportSearch, salesDetailQuery, todayEAT } from './api'

afterEach(() => vi.restoreAllMocks())

it('defaults both dates to today in EAT, even before midnight UTC', () => {
  const now = new Date('2026-12-08T22:30:00Z')
  expect(todayEAT(now)).toBe('2026-12-09')
  expect(reportSearch({}, now)).toEqual({ tab: 'daily', date_from: '2026-12-09', date_to: '2026-12-09', cashier: '', offset: 0 })
  expect(todayEAT(new Date('2026-12-08T20:59:59Z'))).toBe('2026-12-08')
})

it('parses real typed dates, validates the range and resets pagination', () => {
  expect(reportFilters({ date_from: ' 8/12/2026 ', date_to: '09/12/2026', cashier: '2' })).toEqual({
    filters: { date_from: '2026-12-08', date_to: '2026-12-09', cashier: '2', offset: 0 }, errors: {},
  })
  expect(reportFilters({ date_from: '31/02/2026', date_to: '', cashier: '2.1' }).errors).toEqual({
    date_from: 'Enter a date as DD/MM/YYYY.', date_to: 'Enter a date as DD/MM/YYYY.', cashier: 'Choose a valid cashier.',
  })
  expect(reportFilters({ date_from: '10/12/2026', date_to: '09/12/2026', cashier: '' }).errors.date_to).toBe('End date must be on or after the start date.')
  expect(reportFilters({ date_from: '29/02/2028', date_to: '29/02/2028', cashier: '' }).errors).toEqual({})
})

it('preserves bookmarked filters and invalid date/cashier text for visible validation, not a wider query', () => {
  const search = reportSearch({ tab: 'sales', date_from: '2026-12-08', date_to: '2026-12-09', cashier: 5, offset: '50' })
  expect(search).toEqual({ tab: 'sales', date_from: '2026-12-08', date_to: '2026-12-09', cashier: '5', offset: 50 })
  expect(reportDraft(search)).toEqual({ date_from: '08/12/2026', date_to: '09/12/2026', cashier: '5' })
  expect(reportSearch({ date_from: '08/12/2026', date_to: '09/12/2026' }).date_from).toBe('2026-12-08')
  for (const offset of [-1, 'not-a-number', 0.5, Number.MAX_SAFE_INTEGER + 1]) expect(reportSearch({ offset }).offset).toBe(0)
  const invalid = reportSearch({ tab: 'unknown', date_from: 'not-a-date', cashier: 'abc' })
  expect(invalid.tab).toBe('daily')
  expect(reportFilters(reportDraft(invalid)).errors).toHaveProperty('date_from')
  expect(reportFilters(reportDraft(invalid)).errors).toHaveProperty('cashier')
})

it('omits the cashier when unfiltered and sends pagination only to sales detail', async () => {
  const get = vi.spyOn(api, 'get').mockResolvedValue({ data: {} })
  const filters = { date_from: '2026-12-08', date_to: '2026-12-09', cashier: '5', offset: 50 }
  expect(reportParams({ ...filters, cashier: '' })).toEqual({ date_from: filters.date_from, date_to: filters.date_to, cashier: undefined })
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })
  await client.fetchQuery(dailySalesQuery(filters))
  await client.fetchQuery(salesDetailQuery(filters))
  await client.fetchQuery(paymentsQuery(filters))
  await client.fetchQuery(dashboardQuery('2026-12-09'))
  await client.fetchQuery(checklistQuery)
  expect(get).toHaveBeenCalledWith('/reports/daily-sales', { params: { date_from: '2026-12-08', date_to: '2026-12-09', cashier: 5 } })
  expect(get).toHaveBeenCalledWith('/reports/sales-detail', { params: { date_from: '2026-12-08', date_to: '2026-12-09', cashier: 5, limit: 50, offset: 50 } })
  expect(get).toHaveBeenCalledWith('/reports/payments', { params: { date_from: '2026-12-08', date_to: '2026-12-09', cashier: 5 } })
  expect(get).toHaveBeenCalledWith('/reports/dashboard')
  expect(get).toHaveBeenCalledWith('/setup-checklist')
  client.clear()
})
