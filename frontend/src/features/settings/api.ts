import { queryOptions, useMutation, useQueryClient } from '@tanstack/react-query'
import { api, type Schemas } from '../../lib/api'
import { useToast } from '../../components/Toast'

export type Jurisdiction = Schemas['JurisdictionEnum']
export type TaxRate = Schemas['TaxRate']
export type NewTaxRate = Omit<TaxRate, 'id' | 'effective_to'>

export const profileQuery = queryOptions({
  queryKey: ['store', 'profile'],
  queryFn: async () => (await api.get<Schemas['StoreProfile']>('/store/profile')).data,
})

export const settingsQuery = queryOptions({
  queryKey: ['store', 'settings'],
  queryFn: async () => (await api.get<Schemas['Setting']>('/store/settings')).data,
})

export const paymentMethodsQuery = queryOptions({
  queryKey: ['store', 'payment-methods'],
  queryFn: async () => (await api.get<Schemas['PaymentMethod'][]>('/store/payment-methods')).data,
})

export const taxRatesQuery = (jurisdiction: Jurisdiction) => queryOptions({
  queryKey: ['tax', 'rates', jurisdiction],
  queryFn: async () => (await api.get<TaxRate[]>('/tax/rates', { params: { jurisdiction } })).data,
})

export const fiscalCodesQuery = queryOptions({
  queryKey: ['tax', 'fiscal-codes'],
  queryFn: async () => (await api.get<Schemas['FiscalTaxCode'][]>('/tax/fiscal-codes')).data,
})

export function useUpdateProfile() {
  const queryClient = useQueryClient()
  const toast = useToast()
  return useMutation({
    mutationFn: async (body: Schemas['PatchedStoreProfile']) => (await api.patch<Schemas['StoreProfile']>('/store/profile', body)).data,
    onSuccess: () => {
      toast('Store profile saved')
      return Promise.all([
        queryClient.invalidateQueries({ queryKey: profileQuery.queryKey }),
        queryClient.invalidateQueries({ queryKey: ['tax', 'rates'] }),
      ])
    },
  })
}

export function useUpdateSettings() {
  const queryClient = useQueryClient()
  const toast = useToast()
  return useMutation({
    mutationFn: async (body: Schemas['PatchedSetting']) => (await api.patch<Schemas['Setting']>('/store/settings', body)).data,
    onSuccess: () => {
      toast('Receipt and till settings saved')
      return queryClient.invalidateQueries({ queryKey: settingsQuery.queryKey })
    },
  })
}

export function useUpdatePaymentMethod(id: number) {
  const queryClient = useQueryClient()
  const toast = useToast()
  return useMutation({
    mutationFn: (is_active: boolean) => api.patch(`/store/payment-methods/${id}`, { is_active }),
    onSuccess: (_result, active) => {
      toast(active ? 'Payment method enabled' : 'Payment method disabled')
      return queryClient.invalidateQueries({ queryKey: paymentMethodsQuery.queryKey })
    },
  })
}

export function useCreateTaxRate() {
  const queryClient = useQueryClient()
  const toast = useToast()
  return useMutation({
    mutationFn: (body: NewTaxRate) => api.post('/tax/rates', body),
    onSuccess: () => {
      toast('Tax rate added')
      return queryClient.invalidateQueries({ queryKey: ['tax', 'rates'] })
    },
  })
}

export function useUpdateTaxRate(id: number) {
  const queryClient = useQueryClient()
  const toast = useToast()
  return useMutation({
    mutationFn: (rate: string) => api.patch(`/tax/rates/${id}`, { rate }),
    onSuccess: () => {
      toast('Tax rate updated')
      return queryClient.invalidateQueries({ queryKey: ['tax', 'rates'] })
    },
  })
}

export function useDeleteTaxRate(id: number) {
  const queryClient = useQueryClient()
  const toast = useToast()
  return useMutation({
    mutationFn: () => api.delete(`/tax/rates/${id}`),
    onSuccess: () => {
      toast('Tax rate deleted')
      return queryClient.invalidateQueries({ queryKey: ['tax', 'rates'] })
    },
  })
}
