import { queryOptions, useMutation } from '@tanstack/react-query'
import { api, type Schemas } from '../../lib/api'

export const saleReceiptQuery = (id: number) => queryOptions({
  queryKey: ['sale-receipt', id],
  queryFn: async ({ signal }) => (await api.get<Schemas['SaleReceipt']>(`/sales/${id}/receipt`, { signal })).data,
  retry: false,
})

export function useReprintReceipt() {
  return useMutation({
    mutationFn: async (id: number) => (await api.post<Schemas['SaleReceipt']>(`/sales/${id}/receipt/reprint`)).data,
    retry: false,
  })
}
