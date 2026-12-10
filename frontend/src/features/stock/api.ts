import { queryOptions, useMutation, useQueryClient } from '@tanstack/react-query'
import { api, type Schemas } from '../../lib/api'
import { PAGE_SIZE } from '../products/api'
import { useToast } from '../../components/Toast'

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

export const adjustmentStockQuery = (product: number) => queryOptions({
  queryKey: ['inventory', 'adjustment-stock', product],
  queryFn: async () => {
    const selected = (await api.get<Schemas['Product']>(`/products/${product}`)).data
    let offset = 0
    while (true) {
      const page = (await api.get<Schemas['PaginatedStockList']>('/inventory/stock', {
        params: { q: selected.sku, offset, limit: PAGE_SIZE },
      })).data
      const row = page.results.find((row) => row.product === product)
      if (row) return row
      offset += PAGE_SIZE
      if (offset >= page.count || !page.results.length) throw new Error('This active product could not be found in stock. Choose another product or retry.')
    }
  },
})

export const adjustmentsQuery = (offset: number) => queryOptions({
  queryKey: ['inventory', 'adjustments', { offset }],
  queryFn: async () => (await api.get<Schemas['PaginatedAdjustmentList']>('/inventory/adjustments', {
    params: { offset, limit: PAGE_SIZE },
  })).data,
})

export const lowStockQuery = (offset: number) => queryOptions({
  queryKey: ['inventory', 'low-stock', { offset }],
  queryFn: async () => (await api.get<Schemas['PaginatedLowStockList']>('/inventory/low-stock', {
    params: { offset, limit: PAGE_SIZE },
  })).data,
})

export function useCreateAdjustment() {
  const client = useQueryClient()
  const toast = useToast()
  return useMutation({
    mutationFn: async (body: Schemas['AdjustmentCreate']) => (await api.post<Schemas['Adjustment']>('/inventory/adjustments', body)).data,
    retry: false,
    onSuccess: () => {
      toast('Stock adjustment recorded')
      return Promise.all([
        client.invalidateQueries({ queryKey: ['inventory'] }),
        client.invalidateQueries({ queryKey: ['stock'] }),
      ])
    },
  })
}

export function useOpeningStock() {
  const client = useQueryClient()
  const toast = useToast()
  return useMutation({
    mutationFn: async (body: Schemas['OpeningStock']) => (await api.post('/inventory/opening-stock', body)).data,
    onSuccess: () => {
      toast('Opening stock recorded')
      return client.invalidateQueries({ queryKey: ['inventory'] })
    },
  })
}

export function useCreateReceipt() {
  const client = useQueryClient()
  const toast = useToast()
  return useMutation({
    mutationFn: async (body: Schemas['ReceiptCreate']) => (await api.post<Schemas['Receipt']>('/inventory/receipts', body)).data,
    onSuccess: () => {
      toast('Receipt draft saved')
      return client.invalidateQueries({ queryKey: ['inventory'] })
    },
  })
}

export function useConfirmReceipt(id: number) {
  const client = useQueryClient()
  const toast = useToast()
  return useMutation({
    mutationFn: async () => (await api.post<Schemas['Receipt']>(`/inventory/receipts/${id}/confirm`)).data,
    onSuccess: () => {
      toast('Receipt confirmed')
      return Promise.all([
        client.invalidateQueries({ queryKey: ['inventory'] }),
        client.invalidateQueries({ queryKey: ['products'] }),
      ])
    },
  })
}
