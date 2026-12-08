import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeAll, beforeEach, expect, it, vi } from 'vitest'
import { AxiosError, type AxiosResponse } from 'axios'
import { api, type Schemas } from '../../lib/api'
import { PointOfSale, QuoteTotals } from './PointOfSale'
import { prepareCheckout } from './pendingCheckout'
import { receiptFixture } from '../receipts/receipt.fixture'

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
const sale: Schemas['Sale'] = {
  ...quote, lines: [], id: 1, number: 'ZNZ1-000001', status: 'completed', created_at: '2026-12-08T08:00:00Z',
  cashier: 2, cashier_username: 'cashier', register_session: 1, fiscal_status: 'not_configured', change_due: '2700.00',
  payments: [{ method: 'cash', tendered: '5000.00', amount: '2300.00', change_given: '2700.00', reference: '', manually_recorded: false }],
}

beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function () { this.setAttribute('open', '') }
  HTMLDialogElement.prototype.close = function () { this.removeAttribute('open') }
})

beforeEach(() => {
  vi.spyOn(window, 'print').mockImplementation(() => {})
  vi.spyOn(api, 'get').mockImplementation(async (url) => ({ data: url.endsWith('/receipt') ? receiptFixture : product }))
})

afterEach(() => { cleanup(); sessionStorage.clear(); vi.restoreAllMocks() })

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

it('disables Pay for an empty cart', () => {
  renderPOS()
  expect(screen.getByRole('button', { name: 'Pay (F9)' }).hasAttribute('disabled')).toBe(true)
})

it('automatically prints once, offers manual printing, and preserves New sale focus', async () => {
  vi.spyOn(api, 'post').mockImplementation(async (url) => ({ data: url === '/cart/quote' ? quote : sale }))
  renderPOS()
  await scanAndPay()
  await waitFor(() => expect(window.print).toHaveBeenCalledTimes(1))
  const newSale = screen.getByRole('button', { name: 'New sale (Enter)' })
  expect(document.activeElement).toBe(newSale)
  expect(screen.getByRole('link', { name: 'Reprint (COPY)' }).getAttribute('href')).toBe('/receipts/1?copy=1')
  fireEvent.click(screen.getByRole('button', { name: 'Print receipt' }))
  expect(window.print).toHaveBeenCalledTimes(2)
  expect(document.activeElement).toBe(newSale)
  fireEvent.click(newSale)
  expect(document.activeElement).toBe(screen.getByLabelText('Scan or search products'))
  expect(document.querySelector('.receipt-print-only')).toBeNull()
})

async function scanAndPay() {
  const search = screen.getByLabelText('Scan or search products')
  fireEvent.change(search, { target: { value: '12345678' } })
  fireEvent.submit(search.closest('form')!)
  await waitFor(() => expect(screen.getByRole('button', { name: 'Pay (F9)' }).hasAttribute('disabled')).toBe(false))
  fireEvent.keyDown(search, { key: 'F9' })
  const cash = screen.getByLabelText('Cash received (TZS)')
  expect(document.activeElement).toBe(cash)
  fireEvent.change(cash, { target: { value: '5000' } })
  fireEvent.submit(cash.closest('form')!)
}

it('keeps the cart after connection loss and retries the same idempotency key and payload', async () => {
  const requests: Schemas['CheckoutRequest'][] = []
  vi.spyOn(api, 'post').mockImplementation(async (url, body) => {
    if (url === '/cart/quote') return { data: quote }
    requests.push(body as Schemas['CheckoutRequest'])
    if (requests.length === 1) throw new AxiosError('Network Error')
    return { data: sale }
  })
  renderPOS()
  await scanAndPay()
  expect(await screen.findByText('Connection lost. The sale was not completed. Check the connection and press Retry.')).toBeDefined()
  expect(screen.getByLabelText('Quantity for Fresh milk')).toBeDefined()
  const stored = sessionStorage.getItem('pos.checkout')
  expect(stored).toContain(requests[0].idempotency_key)
  fireEvent.click(screen.getByRole('button', { name: 'Retry' }))
  expect(await screen.findByRole('heading', { name: 'Sale complete' })).toBeDefined()
  expect(requests).toHaveLength(2)
  expect(requests[1]).toEqual(requests[0])
  expect(screen.getByText('TZS 2,700')).toBeDefined()
  expect(sessionStorage.getItem('pos.checkout')).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'New sale (Enter)' }))
  expect(screen.getByText('Your cart is empty')).toBeDefined()
  expect(document.activeElement).toBe(screen.getByLabelText('Scan or search products'))
})

it('resumes an interrupted payment after reload without reconstructing or changing its payload', async () => {
  const pending = prepareCheckout(1, [{ product: 1, qty: '2' }], '5000', '2300.00')
  const post = vi.spyOn(api, 'post').mockResolvedValue({ data: sale })
  renderPOS()
  expect(screen.getByRole('heading', { name: 'Finish the last payment' })).toBeDefined()
  fireEvent.click(screen.getByRole('button', { name: 'Retry' }))
  expect(await screen.findByText('ZNZ1-000001')).toBeDefined()
  expect(post).toHaveBeenCalledWith('/sales/checkout', expect.objectContaining({ idempotency_key: pending.key, lines: pending.lines }))
})

it('names products in nested stock errors and lets the cashier correct the cart', async () => {
  vi.spyOn(api, 'post').mockImplementation(async (url) => {
    if (url === '/cart/quote') return { data: quote }
    throw new AxiosError('Bad request', undefined, undefined, undefined, {
      status: 400, data: { lines: { '0': { qty: ['Not enough stock. Available: 0.'] } } },
    } as AxiosResponse)
  })
  renderPOS()
  await scanAndPay()
  expect(await screen.findByText('Fresh milk: Not enough stock. Available: 0.')).toBeDefined()
  expect(sessionStorage.getItem('pos.checkout')).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Cancel (Esc)' }))
  expect(document.activeElement).toBe(screen.getByLabelText('Scan or search products'))
})

it('re-quotes a price conflict and uses the new total and a new key only after cashier confirmation', async () => {
  const requests: Schemas['CheckoutRequest'][] = []
  let repriced = false
  vi.spyOn(api, 'post').mockImplementation(async (url, body) => {
    if (url === '/cart/quote') return { data: repriced ? { ...quote, total: '2500.00' } : quote }
    requests.push(body as Schemas['CheckoutRequest'])
    if (!repriced) {
      repriced = true
      throw new AxiosError('Conflict', undefined, undefined, undefined, { status: 409, data: { detail: 'Prices changed. Please quote the cart again.' } } as AxiosResponse)
    }
    return { data: sale }
  })
  renderPOS()
  await scanAndPay()
  expect(await screen.findByText('Prices changed. Please quote the cart again.')).toBeDefined()
  const dialog = screen.getByRole('dialog')
  expect(await within(dialog).findByText('TZS 2,500')).toBeDefined()
  fireEvent.click(screen.getByRole('button', { name: 'Complete sale (Enter)' }))
  await screen.findByRole('heading', { name: 'Sale complete' })
  expect(requests[1].expected_total).toBe('2500.00')
  expect(requests[1].idempotency_key).not.toBe(requests[0].idempotency_key)
})

it('does not submit a stale total when a conflict re-quote fails', async () => {
  let conflict = false
  vi.spyOn(api, 'post').mockImplementation(async (url) => {
    if (url === '/cart/quote') {
      if (conflict) throw new AxiosError('Network Error')
      return { data: quote }
    }
    conflict = true
    throw new AxiosError('Conflict', undefined, undefined, undefined, { status: 409, data: { detail: 'Prices changed.' } } as AxiosResponse)
  })
  renderPOS()
  await scanAndPay()
  expect(await screen.findByText('Could not refresh the total. Cancel this payment and retry the quote.')).toBeDefined()
  expect(screen.getByRole('button', { name: 'Complete sale (Enter)' }).hasAttribute('disabled')).toBe(true)
  fireEvent.click(screen.getByRole('button', { name: 'Cancel (Esc)' }))
  expect(screen.getByRole('button', { name: 'Pay (F9)' }).hasAttribute('disabled')).toBe(true)
})
