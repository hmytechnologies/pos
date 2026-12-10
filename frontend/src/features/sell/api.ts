import { keepPreviousData, queryOptions, useMutation, useQueryClient } from '@tanstack/react-query'
import { isAxiosError } from 'axios'
import { api, type Schemas } from '../../lib/api'
import type { PriceTier, SellProduct } from './cart'
import { useToast } from '../../components/Toast'

export const CATALOG_LIMIT = 100

export const catalogQuery = (q: string, category: string) => queryOptions({
  queryKey: ['sell', 'catalog', q, category],
  queryFn: async ({ signal }) => (await api.get<SellProduct[]>('/products/search', {
    params: { q, category: category || undefined, limit: CATALOG_LIMIT }, signal,
  })).data,
  retry: false,
})

export const currentSessionQuery = queryOptions({
  queryKey: ['register-session', 'current'],
  queryFn: async () => {
    try {
      return (await api.get<Schemas['RegisterSession']>('/register-sessions/current')).data
    } catch (error) {
      if (isAxiosError(error) && error.response?.status === 404) return null
      throw error
    }
  },
  retry: false,
})

export const registersQuery = queryOptions({
  queryKey: ['registers'],
  queryFn: async () => (await api.get<Schemas['Register'][]>('/registers')).data,
})

export function useOpenRegister() {
  const client = useQueryClient()
  const toast = useToast()
  return useMutation({
    mutationFn: async (body: Schemas['SessionOpen']) => (await api.post<Schemas['RegisterSession']>('/register-sessions', body)).data,
    onSuccess: (session) => {
      toast('Register opened')
      client.setQueryData(currentSessionQuery.queryKey, session)
    },
    onSettled: () => Promise.all([
      client.invalidateQueries({ queryKey: currentSessionQuery.queryKey }),
      client.invalidateQueries({ queryKey: registersQuery.queryKey }),
    ]),
  })
}

export const quoteQuery = (lines: Schemas['CartLineIn'][], sale_discount?: Schemas['DiscountIn'] | null, price_tier: PriceTier = 'retail') => queryOptions({
  queryKey: ['cart', 'quote', lines, sale_discount, price_tier],
  queryFn: async ({ signal }) => (await api.post<Schemas['Quote']>('/cart/quote', { lines, price_tier, ...(sale_discount ? { sale_discount } : {}) }, { signal })).data,
  placeholderData: keepPreviousData,
  retry: false,
})

export function useCheckout() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: async (body: Schemas['CheckoutRequest']) => (await api.post<Schemas['Sale']>('/sales/checkout', body)).data,
    retry: false,
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ['sales'] })
      void client.invalidateQueries({ queryKey: ['stock'] })
      void client.invalidateQueries({ queryKey: ['inventory', 'stock'] })
    },
  })
}
