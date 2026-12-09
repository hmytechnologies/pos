import { queryOptions } from '@tanstack/react-query'
import { api, type Schemas } from '../../lib/api'
import { formatDate, formatDateTime, parseDate } from '../../lib/format'
import { PAGE_SIZE } from '../products/api'

export type ReportTab = 'daily' | 'sales' | 'payments'
export type ReportFilters = { date_from: string; date_to: string; cashier: string; offset: number }
export type ReportSearch = ReportFilters & { tab: ReportTab }

export function todayEAT(now = new Date()): string {
  return parseDate(formatDateTime(now.toISOString()).slice(0, 10))!
}

export function reportSearch(search: Record<string, unknown>, now = new Date()): ReportSearch {
  const today = todayEAT(now)
  const offset = Number(search.offset)
  return {
    tab: search.tab === 'sales' || search.tab === 'payments' ? search.tab : 'daily',
    date_from: typeof search.date_from === 'string' ? parseDate(search.date_from) ?? search.date_from : today,
    date_to: typeof search.date_to === 'string' ? parseDate(search.date_to) ?? search.date_to : today,
    cashier: typeof search.cashier === 'string' || typeof search.cashier === 'number' ? String(search.cashier) : '',
    offset: Number.isSafeInteger(offset) && offset >= 0 ? offset : 0,
  }
}

export function reportDraft(filters: ReportFilters) {
  const display = (date: string) => /^\d{4}-\d{2}-\d{2}$/.test(date) ? formatDate(date) : date
  return { date_from: display(filters.date_from), date_to: display(filters.date_to), cashier: filters.cashier }
}

export function reportFilters(draft: { date_from: string; date_to: string; cashier: string }) {
  const errors: Record<string, string> = {}
  const filters: ReportFilters = { date_from: '', date_to: '', cashier: draft.cashier.trim(), offset: 0 }
  for (const field of ['date_from', 'date_to'] as const) {
    filters[field] = parseDate(draft[field].trim()) ?? ''
    if (!filters[field]) errors[field] = 'Enter a date as DD/MM/YYYY.'
  }
  if (filters.date_from && filters.date_to && filters.date_from > filters.date_to) errors.date_to = 'End date must be on or after the start date.'
  if (filters.cashier && (!/^[1-9]\d*$/.test(filters.cashier) || !Number.isSafeInteger(Number(filters.cashier)))) errors.cashier = 'Choose a valid cashier.'
  return { filters, errors }
}

export function reportParams(filters: ReportFilters) {
  return { date_from: filters.date_from, date_to: filters.date_to, cashier: filters.cashier ? Number(filters.cashier) : undefined }
}

export const dashboardQuery = (date = todayEAT()) => queryOptions({
  queryKey: ['reports', 'dashboard', date],
  queryFn: async () => (await api.get<Schemas['Dashboard']>('/reports/dashboard')).data,
})

export const dailySalesQuery = (filters: ReportFilters) => queryOptions({
  queryKey: ['reports', 'daily', reportParams(filters)],
  queryFn: async () => (await api.get<Schemas['DailySummary']>('/reports/daily-sales', { params: reportParams(filters) })).data,
})

export const salesDetailQuery = (filters: ReportFilters) => queryOptions({
  queryKey: ['reports', 'sales', reportParams(filters), filters.offset],
  queryFn: async () => (await api.get<Schemas['SalesDetailPage']>('/reports/sales-detail', {
    params: { ...reportParams(filters), limit: PAGE_SIZE, offset: filters.offset },
  })).data,
})

export const paymentsQuery = (filters: ReportFilters) => queryOptions({
  queryKey: ['reports', 'payments', reportParams(filters)],
  queryFn: async () => (await api.get<Schemas['PaymentMethodTotal'][]>('/reports/payments', { params: reportParams(filters) })).data,
})

export const checklistQuery = queryOptions({
  queryKey: ['setup-checklist'],
  queryFn: async () => (await api.get<Schemas['SetupChecklist']>('/setup-checklist')).data,
})
