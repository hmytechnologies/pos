import { QueryClient } from '@tanstack/react-query'
import { afterEach, expect, it, vi } from 'vitest'
import { api } from '../../lib/api'
import { PAGE_SIZE } from '../products/api'
import { adjustmentStockQuery, adjustmentsQuery, lowStockQuery } from './api'

afterEach(() => vi.restoreAllMocks())

it('finds the selected product by its unique SKU across stock pages, never another matching SKU', async () => {
  const get = vi.spyOn(api, 'get')
    .mockResolvedValueOnce({ data: { sku: 'RICE-1' } })
    .mockResolvedValueOnce({ data: { count: 51, results: [{ product: 2, sku: 'RICE-10', qty: '3.000' }] } })
    .mockResolvedValueOnce({ data: { count: 51, results: [{ product: 1, sku: 'RICE-1', qty: '7.000' }] } })
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  expect(await client.fetchQuery(adjustmentStockQuery(1))).toMatchObject({ product: 1, qty: '7.000' })
  expect(get).toHaveBeenNthCalledWith(2, '/inventory/stock', { params: { q: 'RICE-1', offset: 0, limit: PAGE_SIZE } })
  expect(get).toHaveBeenNthCalledWith(3, '/inventory/stock', { params: { q: 'RICE-1', offset: PAGE_SIZE, limit: PAGE_SIZE } })
})

it('does not invent a zero balance when a selected product has no active stock row', async () => {
  vi.spyOn(api, 'get').mockResolvedValueOnce({ data: { sku: 'RICE-1' } }).mockResolvedValueOnce({ data: { count: 0, results: [] } })
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  await expect(client.fetchQuery(adjustmentStockQuery(1))).rejects.toThrow(/could not be found/)
})

it('uses the standard page size for low stock and recent adjustments', async () => {
  const get = vi.spyOn(api, 'get').mockResolvedValue({ data: { count: 0, results: [] } })
  const client = new QueryClient()
  await client.fetchQuery(lowStockQuery(PAGE_SIZE))
  await client.fetchQuery(adjustmentsQuery(PAGE_SIZE))
  expect(get).toHaveBeenCalledWith('/inventory/low-stock', { params: { offset: PAGE_SIZE, limit: PAGE_SIZE } })
  expect(get).toHaveBeenCalledWith('/inventory/adjustments', { params: { offset: PAGE_SIZE, limit: PAGE_SIZE } })
})
