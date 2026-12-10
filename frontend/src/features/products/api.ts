import { queryOptions, useMutation, useQueryClient } from '@tanstack/react-query'
import { api, type Schemas } from '../../lib/api'
import { useToast } from '../../components/Toast'

// Optional until the photo contract in mwitax/pos#44 lands.
export type Product = Schemas['Product'] & { image?: string | null }
export type ProductFilters = { q: string; status: 'active' | 'inactive' | 'all'; category: string; offset: number }
export const PAGE_SIZE = 50

export const productsQuery = (filters: ProductFilters) => queryOptions({
  queryKey: ['products', 'list', filters],
  queryFn: async () => (await api.get<Schemas['PaginatedProductList']>('/products', {
    params: { ...filters, category: filters.category || undefined, limit: PAGE_SIZE },
  })).data,
})

export const productQuery = (id: number) => queryOptions({
  queryKey: ['products', id],
  queryFn: async () => (await api.get<Product>(`/products/${id}`)).data,
})

export const priceHistoryQuery = (id: number) => queryOptions({
  queryKey: ['products', id, 'price-history'],
  queryFn: async () => (await api.get<Schemas['PriceHistory'][]>(`/products/${id}/price-history`)).data,
})

export const categoriesQuery = queryOptions({
  queryKey: ['categories'],
  queryFn: async () => (await api.get<Schemas['Category'][]>('/categories')).data,
})

export const unitsQuery = queryOptions({
  queryKey: ['units'],
  queryFn: async () => (await api.get<Schemas['Unit'][]>('/units')).data,
})

export function useCreateCategory() {
  const client = useQueryClient()
  const toast = useToast()
  return useMutation({
    mutationFn: async (name: string) => (await api.post<Schemas['Category']>('/categories', { name })).data,
    onSuccess: () => {
      toast('Category created')
      return client.invalidateQueries({ queryKey: categoriesQuery.queryKey })
    },
  })
}

export function useSaveProduct(id?: number) {
  const client = useQueryClient()
  const toast = useToast()
  return useMutation({
    mutationFn: async (body: Schemas['ProductWrite']) => (
      id === undefined ? await api.post<Product>('/products', body) : await api.patch<Product>(`/products/${id}`, body)
    ).data,
    onSuccess: () => {
      toast('Product saved')
      return client.invalidateQueries({ queryKey: ['products'] })
    },
  })
}
