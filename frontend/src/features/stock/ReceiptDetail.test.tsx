import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { ToastProvider } from '../../components/Toast'
import { render, screen } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import { receiptQuery } from './api'
import { ReceiptDetail } from './ReceiptDetail'

vi.mock('@tanstack/react-router', () => ({
  Link: ({ children }: { children: React.ReactNode }) => <span>{children}</span>,
}))

it('uses the receipt snapshot quantities, unit, factor and two-decimal sale cost', () => {
  const client = new QueryClient({ defaultOptions: { queries: { enabled: false } } })
  client.setQueryData(receiptQuery(7).queryKey, {
    id: 7, status: 'confirmed', supplier_name: 'Supplier', reference: 'M16',
    username: 'owner', created_at: '2026-12-10T01:00:00Z', confirmed_at: '2026-12-10T02:00:00Z',
    lines: [{
      product: 1, name: 'Milk', sku: 'M16-MILK', qty: '3.000', unit_cost: '1000.00',
      in_purchase_unit: true, unit_code: 'carton', factor: '3.000', sale_qty: '9.000', sale_unit_cost: '333.33',
    }],
  })
  render(<QueryClientProvider client={client}><ToastProvider><ReceiptDetail id={7} /></ToastProvider></QueryClientProvider>)
  expect(screen.getByText('3 carton')).toBeDefined()
  expect(screen.getByText('9 sale units')).toBeDefined()
  expect(screen.getByText('1 carton = 3 sale units')).toBeDefined()
  expect(screen.getByText('TZS 1,000.00 / carton')).toBeDefined()
  expect(screen.getByText('TZS 333.33')).toBeDefined()
})
