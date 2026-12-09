import { queryOptions } from '@tanstack/react-query'
import { api, type Schemas } from '../../lib/api'
import { PAGE_SIZE } from './api'

export const importColumnsQuery = queryOptions({
  queryKey: ['products', 'import', 'columns'],
  queryFn: async () => (await api.get<Schemas['ImportColumn'][]>('/products/import/columns')).data,
})

export function importBody(file: File, allowZero: boolean) {
  const body = new FormData()
  body.append('file', file)
  body.append('confirm_zero_price', String(allowZero))
  return body
}

export function sortImportErrors(errors: Schemas['ImportError'][]) {
  return [...errors].sort((left, right) => left.row - right.row || left.column.localeCompare(right.column))
}

export function importPage<Item>(items: Item[], offset: number) {
  return items.slice(offset, offset + PAGE_SIZE)
}
