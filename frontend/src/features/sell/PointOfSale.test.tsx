import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { AxiosError, type AxiosResponse } from 'axios'
import { api, type Schemas } from '../../lib/api'
import { PointOfSale, QuoteTotals } from './PointOfSale'

const product: Schemas['ProductSearchResult'] = {
  id: 1, name: 'Fresh milk', sku: 'MILK', unit_code: 'piece', allows_fraction: false,
  retail_price: '1150.00', stock_qty: '20.000', barcodes: ['12345678'], tax_category: 'standard',
}
const session: Schemas['RegisterSession'] = {
  id: 1, register: 1, register_code: 'TILL1', register_name: 'Till 1', cashier: 2,
  cashier_username: 'cashier', opening_float: '50000.00', status: 'open', opened_at: '2026-12-08T08:00:00Z', closed_at: null,
}
const quote: Schemas['Quote'] = {
  lines: [{ product: 1, name: 'Fresh milk', sku: 'MILK', unit_code: 'piece', allows_fraction: false,
    qty: '2.000', list_price: '1150.00', unit_price: '1150.00', tax_category: 'standard',
    tax_rate: '15.0000', line_total: '2300.00', line_discount: '0.00', sale_discount_share: '0.00', net_total: '2300.00' }],
  subtotal: '2300.00', sale_discount: '0.00', discount_total: '0.00', vat_total: '300.00', total: '2300.00',
  vat: [{ tax_category: 'standard', rate: '15.0000', gross: '2300.00', vat: '300.00' }],
}

afterEach(() => { cleanup(); vi.restoreAllMocks() })

function renderPOS() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })
  return render(<QueryClientProvider client={client}><PointOfSale session={session} /></QueryClientProvider>)
}

it('renders subtotal, VAT and total directly from a mocked server quote', () => {
  render(<QuoteTotals quote={{ ...quote, total: '4321.00' }} />)
  expect(screen.getByText('TZS 4,321')).toBeDefined()
  expect(screen.getByText('Standard VAT (15%)')).toBeDefined()
  expect(screen.getAllByText('TZS 300')).toHaveLength(2)
  expect(screen.getByRole('button', { name: 'Pay (F9)' }).hasAttribute('disabled')).toBe(true)
})

it('scans, quotes string quantities, and leaves Delete working in quantity inputs', async () => {
  vi.spyOn(api, 'get').mockResolvedValue({ data: product })
  const post = vi.spyOn(api, 'post').mockResolvedValue({ data: quote })
  renderPOS()
  const search = screen.getByLabelText('Scan or search products')
  fireEvent.change(search, { target: { value: '12345678' } })
  fireEvent.submit(search.closest('form')!)
  const quantity = await screen.findByLabelText('Quantity for Fresh milk')
  await waitFor(() => expect(post).toHaveBeenCalledWith('/cart/quote', { lines: [{ product: 1, qty: '1' }] }, expect.anything()))
  fireEvent.keyDown(quantity, { key: 'Delete' })
  expect(screen.getByLabelText('Quantity for Fresh milk')).toBeDefined()
  fireEvent.change(quantity, { target: { value: '2' } })
  await waitFor(() => expect(post).toHaveBeenCalledWith('/cart/quote', { lines: [{ product: 1, qty: '2' }] }, expect.anything()))
  expect(within(screen.getByRole('list', { name: 'Cart' })).getByText('TZS 2,300')).toBeDefined()
  expect(document.activeElement).toBe(search)
})

it('announces an unknown numeric barcode without falling back to name search', async () => {
  const missing = new AxiosError('Not found', undefined, undefined, undefined, { status: 404 } as AxiosResponse)
  const get = vi.spyOn(api, 'get').mockRejectedValue(missing)
  renderPOS()
  const search = screen.getByLabelText('Scan or search products')
  fireEvent.change(search, { target: { value: '99999999' } })
  fireEvent.submit(search.closest('form')!)
  expect(await screen.findByText('Not found: 99999999')).toBeDefined()
  expect(get).toHaveBeenCalledTimes(1)
  expect(document.activeElement).toBe(search)
})
