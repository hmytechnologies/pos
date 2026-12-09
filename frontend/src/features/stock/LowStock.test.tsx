import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { LowStock } from './LowStock'
import { lowStockQuery } from './api'

vi.mock('@tanstack/react-router', () => ({
  Link: ({ to, search, children, ...props }: { to: string; search: { product: number }; children: React.ReactNode }) => <a href={`${to}?product=${search.product}`} {...props}>{children}</a>,
}))
afterEach(cleanup)

function show(empty = false) {
  const client = new QueryClient({ defaultOptions: { queries: { enabled: false } } })
  client.setQueryData(lowStockQuery(0).queryKey, { count: empty ? 0 : 1, next: null, previous: null, results: empty ? [] : [{
    product: 99, name: 'Soap', sku: 'SOAP-99', qty: '0.000', min_stock: '0.000', unit_code: 'piece',
    allows_fraction: false, is_active: true, last_cost: '100.00', stock_value: '0.00',
  }] })
  render(<QueryClientProvider client={client}><LowStock /></QueryClientProvider>)
}

it('includes zero qty with zero minimum, labels out of stock and prefills the adjustment route without exposing costs', () => {
  show()
  expect(screen.getByText('Out of stock')).toBeDefined()
  expect(screen.getAllByRole('cell', { name: '0' })).toHaveLength(1)
  expect(screen.getByRole('link', { name: 'Adjust Soap' }).getAttribute('href')).toBe('/stock/adjustments?product=99')
  expect(screen.queryByText('100.00')).toBeNull()
  expect(screen.queryByRole('columnheader', { name: 'Last cost' })).toBeNull()
})

it('explains an empty low-stock list', () => {
  show(true)
  expect(screen.getByText('No products at or below minimum')).toBeDefined()
  expect(screen.queryByRole('link', { name: /Adjust/ })).toBeNull()
})
