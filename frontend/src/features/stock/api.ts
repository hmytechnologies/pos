import { queryOptions, useMutation, useQueryClient } from '@tanstack/react-query'
import { api, type Schemas } from '../../lib/api'
import { PAGE_SIZE } from '../products/api'

export type StockFilters = { q: string; include_inactive: boolean; offset: number }
export type MovementFilters = { product: string; type: Schemas['MovementTypeEnum'] | ''; date_from: string; date_to: string; offset: number }

export const stockQuery = (filters: StockFilters) => queryOptions({
  queryKey: ['inventory', 'stock', filters],
  queryFn: async () => (await api.get<Schemas['PaginatedStockList']>('/inventory/stock', {
    params: { ...filters, limit: PAGE_SIZE },
  })).data,
})

export const movementsQuery = (filters: MovementFilters) => queryOptions({
  queryKey: ['inventory', 'movements', filters],
  queryFn: async () => (await api.get<Schemas['PaginatedMovementList']>('/inventory/movements', {
    params: { ...filters, product: filters.product || undefined, type: filters.type || undefined, date_from: filters.date_from || undefined, date_to: filters.date_to || undefined, limit: PAGE_SIZE },
  })).data,
})

export const receiptsQuery = (offset: number) => queryOptions({
  queryKey: ['inventory', 'receipts', { offset }],
  queryFn: async () => (await api.get<Schemas['PaginatedReceiptList']>('/inventory/receipts', {
    params: { offset, limit: PAGE_SIZE },
  })).data,
})

export const receiptQuery = (id: number) => queryOptions({
  queryKey: ['inventory', 'receipt', id],
  queryFn: async () => (await api.get<Schemas['Receipt']>(`/inventory/receipts/${id}`)).data,
})

export function useOpeningStock() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: async (body: Schemas['OpeningStock']) => (await api.post('/inventory/opening-stock', body)).data,
    onSuccess: () => client.invalidateQueries({ queryKey: ['inventory'] }),
  })
}

export function useCreateReceipt() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: async (body: Schemas['ReceiptCreate']) => (await api.post<Schemas['Receipt']>('/inventory/receipts', body)).data,
    onSuccess: () => client.invalidateQueries({ queryKey: ['inventory'] }),
  })
}

export function useConfirmReceipt(id: number) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: async () => (await api.post<Schemas['Receipt']>(`/inventory/receipts/${id}/confirm`)).data,
    onSuccess: () => Promise.all([
      client.invalidateQueries({ queryKey: ['inventory'] }),
      client.invalidateQueries({ queryKey: ['products'] }),
    ]),
  })
}
