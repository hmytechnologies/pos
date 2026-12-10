import { queryOptions } from '@tanstack/react-query'
import { api, type Schemas } from '../../lib/api'
import { formatDateTime, parseDate } from '../../lib/format'
import { formatQty } from '../stock/format'
import { quotedSnapshot, type CartLine } from './cart'

export const heldCartsQuery = queryOptions({
  queryKey: ['held-carts'],
  queryFn: async () => (await api.get<Schemas['HeldCart'][]>('/held-carts')).data,
  retry: false,
})

export function isEarlierEATDay(created: string, now = new Date()): boolean {
  return parseDate(formatDateTime(created).slice(0, 10))! < parseDate(formatDateTime(now.toISOString()).slice(0, 10))!
}

export function heldCartLines(quote: Schemas['Quote']): CartLine[] {
  return quote.lines.map((line) => ({ product: line.product, qty: formatQty(line.qty), snapshot: quotedSnapshot(line) }))
}
