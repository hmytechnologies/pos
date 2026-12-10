import { queryOptions, useMutation, useQueryClient } from '@tanstack/react-query'
import { api, type Schemas } from '../../lib/api'
import { parseDate } from '../../lib/format'
import { PAGE_SIZE } from '../products/api'
import { useToast } from '../../components/Toast'

export type SalesFilters = {
  date_from: string; date_to: string; cashier: string; number: string
  status: Schemas['SaleStatusEnum'] | ''; min_total: string; max_total: string; offset: number
}
export const EMPTY_FILTERS: SalesFilters = { date_from: '', date_to: '', cashier: '', number: '', status: '', min_total: '', max_total: '', offset: 0 }

export function historyFilters(draft: SalesFilters) {
  const errors: Record<string, string> = {}
  const filters = { ...draft, number: draft.number.trim(), offset: 0 }
  for (const field of ['date_from', 'date_to'] as const) {
    filters[field] = draft[field].trim() ? parseDate(draft[field].trim()) ?? '' : ''
    if (draft[field].trim() && !filters[field]) errors[field] = 'Enter a date as DD/MM/YYYY.'
  }
  if (filters.date_from && filters.date_to && filters.date_from > filters.date_to) errors.date_to = 'End date must be on or after the start date.'
  for (const field of ['min_total', 'max_total'] as const) {
    filters[field] = draft[field].trim()
    if (filters[field] && !/^\d{1,12}(?:\.\d{1,2})?$/.test(filters[field])) errors[field] = 'Enter a positive amount in TZS, with up to 2 decimal places.'
  }
  if (!errors.min_total && !errors.max_total && filters.min_total && filters.max_total && Number(filters.min_total) > Number(filters.max_total)) errors.max_total = 'Maximum must be at least the minimum.'
  return { filters, errors }
}

export function salesParams(filters: SalesFilters) {
  return { ...filters, date_from: filters.date_from || undefined, date_to: filters.date_to || undefined,
    cashier: filters.cashier ? Number(filters.cashier) : undefined, number: filters.number || undefined,
    status: filters.status || undefined, min_total: filters.min_total || undefined, max_total: filters.max_total || undefined, limit: PAGE_SIZE }
}

export const salesQuery = (filters: SalesFilters) => queryOptions({
  queryKey: ['sales', 'history', filters],
  queryFn: async () => (await api.get<Schemas['PaginatedSaleList']>('/sales', { params: salesParams(filters) })).data,
})
export const saleCashiersQuery = queryOptions({
  queryKey: ['sales', 'cashiers'],
  queryFn: async () => (await api.get<Schemas['SaleCashier'][]>('/sales/cashiers')).data,
})
export const saleQuery = (id: number) => queryOptions({
  queryKey: ['sales', id],
  queryFn: async () => (await api.get<Schemas['Sale']>(`/sales/${id}`)).data,
})

export function useVoidSale(id: number) {
  const client = useQueryClient()
  const toast = useToast()
  return useMutation({
    mutationFn: async (body: Schemas['VoidRequest']) => (await api.post<Schemas['Sale']>(`/sales/${id}/void`, body)).data,
    onSuccess: async (sale) => {
      toast('Sale voided')
      client.setQueryData(saleQuery(id).queryKey, sale)
      await Promise.all([
        client.invalidateQueries({ queryKey: ['sales'] }),
        client.invalidateQueries({ queryKey: ['sale-receipt', id] }),
        client.invalidateQueries({ queryKey: ['inventory'] }),
        client.invalidateQueries({ queryKey: ['register-session'] }),
      ])
    },
  })
}
