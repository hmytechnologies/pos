import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import type { ReactNode } from 'react'
import { afterEach, expect, it, vi } from 'vitest'
import { Dashboard } from './Dashboard'
import { checklistQuery, dashboardQuery } from './api'
import { checklistFixture, dashboardFixture } from './reports.fixture'

const context = vi.hoisted(() => ({ user: { username: 'manager', permissions: ['view_reports'] } }))
vi.mock('@tanstack/react-router', () => ({
  useRouteContext: () => context,
  Link: ({ to, children, className }: { to: string; children: ReactNode; className?: string }) => <a href={to} className={className}>{children}</a>,
}))
afterEach(() => { cleanup(); context.user.permissions = ['view_reports'] })

function show(data = dashboardFixture) {
  const client = new QueryClient({ defaultOptions: { queries: { enabled: false, gcTime: 0 } } })
  client.setQueryData(dashboardQuery().queryKey, data)
  client.setQueryData(checklistQuery.queryKey, checklistFixture)
  render(<QueryClientProvider client={client}><Dashboard /></QueryClientProvider>)
}

it('renders server totals, payment mix, top ranks and EAT date without recomputing net', () => {
  show({ ...dashboardFixture, totals: { ...dashboardFixture.totals, net: '12345.00' } })
  expect(screen.getByRole('heading', { name: 'Today at a glance' })).toBeDefined()
  expect(screen.getByText(/09\/12\/2026.*EAT/)).toBeDefined()
  for (const label of ['Net sales', 'Gross sales', 'Transactions', 'Discounts', 'Voids', 'VAT in net sales']) expect(screen.getByText(label, { exact: true })).toBeDefined()
  expect(screen.getByText('TZS 12,345')).toBeDefined()
  expect(within(screen.getByRole('region', { name: 'Payment mix' })).getByText('8,000')).toBeDefined()
  expect(screen.getByText('Rice')).toBeDefined()
  expect(screen.getByText('3.5')).toBeDefined()
  fireEvent.click(screen.getByRole('button', { name: 'By value' }))
  expect(screen.getByText('Soap')).toBeDefined()
  expect(screen.queryByText('Rice')).toBeNull()
  expect(screen.getByRole('button', { name: 'By value' }).getAttribute('aria-pressed')).toBe('true')
})

it('shows a low-stock count without a stock link for managers without receive_stock', () => {
  show()
  expect(screen.getByText('4')).toBeDefined()
  expect(screen.queryByRole('link', { name: 'View low stock' })).toBeNull()
  expect(screen.queryByRole('link', { name: 'Review setup' })).toBeNull()
})

it('links owners to low stock and their incomplete setup checklist', () => {
  context.user.permissions = ['view_reports', 'manage_settings', 'receive_stock']
  show()
  expect(screen.getByRole('link', { name: 'View low stock' }).getAttribute('href')).toBe('/stock/low-stock')
  expect(screen.getByRole('link', { name: 'Review setup' }).getAttribute('href')).toBe('/settings/setup')
})

it('shows zero amounts and helpful empty product text when today has no sales', () => {
  show({ ...dashboardFixture, top_by_qty: [], top_by_value: [], payment_mix: [], totals: {
    sale_count: 0, transaction_count: 0, void_count: 0, gross: '0.00', discounts: '0.00', voids: '0.00', net: '0.00', vat: '0.00',
  } })
  expect(screen.getAllByText('TZS 0')).toHaveLength(5)
  expect(screen.getByText('No products sold today.')).toBeDefined()
  expect(screen.getByText('No payments in this period.')).toBeDefined()
})
