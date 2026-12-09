import { queryOptions } from '@tanstack/react-query'
import { api, type Schemas } from '../../lib/api'
import { parseDate } from '../../lib/format'
import { PAGE_SIZE } from '../products/api'

export type SessionFilters = {
  date_from: string; date_to: string; cashier: string; register: string
  status: Schemas['SessionStatusEnum'] | ''; offset: number
}
export const EMPTY_FILTERS: SessionFilters = { date_from: '', date_to: '', cashier: '', register: '', status: '', offset: 0 }

export function sessionFilters(draft: SessionFilters) {
  const errors: Record<string, string> = {}
  const filters = { ...draft, offset: 0 }
  for (const field of ['date_from', 'date_to'] as const) {
    filters[field] = draft[field].trim() ? parseDate(draft[field].trim()) ?? '' : ''
    if (draft[field].trim() && !filters[field]) errors[field] = 'Enter a date as DD/MM/YYYY.'
  }
  if (filters.date_from && filters.date_to && filters.date_from > filters.date_to) errors.date_to = 'End date must be on or after the start date.'
  return { filters, errors }
}

export function sessionParams(filters: SessionFilters) {
  return { ...filters, date_from: filters.date_from || undefined, date_to: filters.date_to || undefined,
    cashier: filters.cashier ? Number(filters.cashier) : undefined, register: filters.register ? Number(filters.register) : undefined,
    status: filters.status || undefined, limit: PAGE_SIZE }
}

export const sessionsQuery = (filters: SessionFilters) => queryOptions({
  queryKey: ['register-session', 'history', filters],
  queryFn: async () => (await api.get<Schemas['PaginatedRegisterSessionList']>('/register-sessions', { params: sessionParams(filters) })).data,
})

export const sessionQuery = (id: number) => queryOptions({
  queryKey: ['register-session', id],
  queryFn: async () => (await api.get<Schemas['RegisterSessionDetail']>(`/register-sessions/${id}`)).data,
})

export const xReportQuery = (id: number, countedCash?: string) => queryOptions({
  queryKey: ['register-session', id, 'x-report', countedCash],
  queryFn: async ({ signal }) => (await api.get<Schemas['XReport']>(`/register-sessions/${id}/x-report`,
    { params: { counted_cash: countedCash }, signal })).data,
  retry: false,
})
