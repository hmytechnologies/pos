import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import type { ReactNode } from 'react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { api } from '../../lib/api'
import { saleCashiersQuery } from '../sales/api'
import { Reports } from './Reports'
import { dailySalesQuery, paymentsQuery, reportSearch, salesDetailQuery, type ReportSearch } from './api'
import { paymentsFixture, salesFixture, totalsFixture } from './reports.fixture'

const context = vi.hoisted(() => ({
  search: { tab: 'daily', date_from: '2026-12-09', date_to: '2026-12-09', cashier: '2', offset: 0 },
  user: { permissions: ['view_reports'] },
  navigate: vi.fn(),
}))
vi.mock('@tanstack/react-router', () => ({
  useSearch: () => context.search,
  useRouteContext: () => ({ user: context.user }),
  useNavigate: () => context.navigate,
  Link: ({ to, search, params, children, ...props }: { to: string; search?: Record<string, string | number>; params?: { saleId: number }; children: ReactNode }) => {
    const path = params ? to.replace('$saleId', String(params.saleId)) : to
    const query = search ? `?${new URLSearchParams(Object.entries(search).map(([key, value]) => [key, String(value)]))}` : ''
    return <a href={path + query} {...props}>{children}</a>
  },
}))
beforeEach(() => {
  context.search = { tab: 'daily', date_from: '2026-12-09', date_to: '2026-12-09', cashier: '2', offset: 0 }
  context.user.permissions = ['view_reports']
})
afterEach(() => { cleanup(); vi.restoreAllMocks(); context.navigate.mockReset() })

function show(search = reportSearch(context.search)) {
  context.search = search
  const client = new QueryClient({ defaultOptions: { queries: { enabled: false, gcTime: 0 } } })
  client.setQueryData(saleCashiersQuery.queryKey, [{ id: 2, username: 'cashier' }])
  client.setQueryData(dailySalesQuery(search).queryKey, { days: [{ ...totalsFixture, date: '2026-12-09' }], totals: { ...totalsFixture, net: '12345.00' } })
  client.setQueryData(salesDetailQuery(search).queryKey, salesFixture)
  client.setQueryData(paymentsQuery(search).queryKey, paymentsFixture)
  const tree = <QueryClientProvider client={client}><Reports /></QueryClientProvider>
  const view = render(tree)
  return { client, change: (next: ReportSearch) => { context.search = next; view.rerender(<QueryClientProvider client={client}><Reports /></QueryClientProvider>) } }
}

it('keeps applied dates and cashier in all three report links and displays server period totals', () => {
  show()
  const tabs = within(screen.getByRole('navigation', { name: 'Sales reports' }))
  for (const [name, tab] of [['Daily summary', 'daily'], ['Sales detail', 'sales'], ['Payments', 'payments']]) {
    const url = new URL(tabs.getByRole('link', { name }).getAttribute('href')!, 'http://localhost')
    expect(url.searchParams.get('tab')).toBe(tab)
    expect(url.searchParams.get('date_from')).toBe('2026-12-09')
    expect(url.searchParams.get('cashier')).toBe('2')
    expect(url.searchParams.get('offset')).toBe('0')
  }
  expect(within(screen.getByRole('row', { name: /Period total/ })).getByText('12,345')).toBeDefined()
  expect(screen.queryByRole('link', { name: 'Stock on hand' })).toBeNull()
  expect(screen.getByRole('link', { name: 'Register sessions' }).getAttribute('href')).toBe('/sessions')
})

it('renders voided sales as text with server net zero, EAT time and links to the sale', () => {
  show(reportSearch({ ...context.search, tab: 'sales' }))
  const sale = screen.getByRole('row', { name: /ZNZ1-000003/ })
  expect(within(sale).getByText('Voided')).toBeDefined()
  expect(within(sale).getByText('09/12/2026 01:30')).toBeDefined()
  expect(sale.querySelector('[data-label="Net (TZS)"]')?.textContent).toBe('0')
  expect(screen.getByRole('link', { name: 'ZNZ1-000003' }).getAttribute('href')).toBe('/sales/3')
  expect(screen.getByRole('heading', { name: 'Totals for all matching sales' })).toBeDefined()
  expect(screen.getByText('TZS 11,000')).toBeDefined()
  fireEvent.click(screen.getByRole('button', { name: 'Next' }))
  expect(context.navigate).toHaveBeenCalledWith({ search: { ...context.search, offset: 50 } })
})

it('renders payment receipts and reversals without inventing a client-side total', () => {
  show(reportSearch({ ...context.search, tab: 'payments' }))
  const cash = screen.getByRole('row', { name: /Cash 3/ })
  for (const value of ['13,000', '5,000', '8,000']) expect(within(cash).getByText(value)).toBeDefined()
  expect(screen.getByText(/Split payments can count/)).toBeDefined()
  expect(screen.queryByText('Period total')).toBeNull()
})

it('validates typed ranges, retains the selected tab, and resets pagination on Apply', () => {
  show(reportSearch({ ...context.search, tab: 'sales', offset: 50 }))
  fireEvent.change(screen.getByLabelText('Date from (DD/MM/YYYY)'), { target: { value: '31/02/2026' } })
  fireEvent.click(screen.getByRole('button', { name: 'Apply filters' }))
  expect(screen.getByText('Enter a date as DD/MM/YYYY.')).toBeDefined()
  expect(context.navigate).not.toHaveBeenCalled()
  fireEvent.change(screen.getByLabelText(/^Date from \(DD\/MM\/YYYY\)/), { target: { value: '08/12/2026' } })
  fireEvent.click(screen.getByRole('button', { name: 'Apply filters' }))
  expect(context.navigate).toHaveBeenCalledWith({ search: { ...context.search, date_from: '2026-12-08', offset: 0 } })
})

it('Today clears stale draft errors and cashier, even when dates were already today', () => {
  show()
  fireEvent.change(screen.getByLabelText('Date from (DD/MM/YYYY)'), { target: { value: '' } })
  fireEvent.click(screen.getByRole('button', { name: 'Apply filters' }))
  fireEvent.click(screen.getByRole('button', { name: 'Today' }))
  expect(screen.queryByText('Enter a date as DD/MM/YYYY.')).toBeNull()
  expect(context.navigate).toHaveBeenCalledWith({ search: reportSearch({}) })
  expect(screen.getByLabelText('Cashier').getAttribute('aria-invalid')).toBe('false')
})

it('does not request a financial report for an invalid bookmarked range', () => {
  const get = vi.spyOn(api, 'get')
  show(reportSearch({ ...context.search, date_from: 'bad-date' }))
  expect(screen.getByText('Apply a valid date range and cashier to load this report.')).toBeDefined()
  expect(get).not.toHaveBeenCalled()
})

it('shows zeros for a no-sale day and retains a server totals row', () => {
  const search = reportSearch(context.search)
  const view = show(search)
  const zero = { sale_count: 0, transaction_count: 0, void_count: 0, gross: '0.00', discounts: '0.00', voids: '0.00', net: '0.00', vat: '0.00' }
  view.client.setQueryData(dailySalesQuery(search).queryKey, { days: [{ ...zero, date: '2026-12-09' }], totals: zero })
  view.change(search)
  expect(within(screen.getByRole('row', { name: /Period total/ })).getAllByText('0')).toHaveLength(8)
})

it('links to existing stock reports only with receive_stock', () => {
  context.user.permissions = ['view_reports', 'receive_stock']
  show()
  expect(screen.getByRole('link', { name: 'Stock on hand' }).getAttribute('href')).toBe('/stock')
  expect(screen.getByRole('link', { name: 'Stock movements' }).getAttribute('href')).toBe('/stock/movements')
})
