import { queryOptions } from '@tanstack/react-query'
import { api, type Schemas } from '../../lib/api'

export const healthQuery = queryOptions({
  queryKey: ['health'],
  queryFn: async () => (await api.get<Schemas['Health']>('/health')).data,
})
