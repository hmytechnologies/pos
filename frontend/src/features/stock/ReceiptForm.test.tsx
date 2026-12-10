import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { ToastProvider } from '../../components/Toast'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { api } from '../../lib/api'
import { productsQuery } from '../products/api'
import { ReceiptForm } from './ReceiptForm'

vi.mock('@tanstack/react-router', () => ({
  Link: ({ children }: { children: React.ReactNode }) => <span>{children}</span>,
  useNavigate: () => vi.fn(),
}))

afterEach(() => vi.restoreAllMocks())

function renderForm(purchase = false) {
  const client = new QueryClient({ defaultOptions: { queries: { enabled: false }, mutations: { retry: false } } })
  client.setQueryData(productsQuery({ q: '', status: 'active', category: '', offset: 0 }).queryKey, {
    count: 1, next: null, previous: null,
    results: [{
      id: 1, name: 'Rice', sku: 'RICE-1', unit_code: 'piece', unit: 1, allows_fraction: false,
      category: null, category_name: '', retail_price: '1500.00', wholesale_price: null, last_cost: '900.00',
      purchase_unit: purchase ? 2 : null, purchase_unit_code: purchase ? 'carton' : '', conversion_factor: purchase ? '3.000' : null,
      min_stock: '0.000', tax_category: 'standard', is_active: true, barcodes: [], image: null,
    }],
  })
  render(<QueryClientProvider client={client}><ToastProvider><ReceiptForm /></ToastProvider></QueryClientProvider>)
  fireEvent.change(screen.getByLabelText('Supplier name'), { target: { value: ' Supplier ' } })
  fireEvent.change(screen.getByRole('combobox', { name: 'Product (line 1)' }), { target: { value: '1' } })
  fireEvent.change(screen.getByLabelText('Quantity (piece, line 1)'), { target: { value: '1.255' } })
  fireEvent.change(screen.getByLabelText('Unit cost (TZS/piece, line 1)'), { target: { value: '900.50' } })
}

it('saves decimal strings as a draft and can add and remove delivery lines', async () => {
  const post = vi.spyOn(api, 'post').mockResolvedValue({ data: { id: 1 } })
  renderForm()
  fireEvent.click(screen.getByRole('button', { name: 'Add line' }))
  expect(screen.getByRole('combobox', { name: 'Product (line 2)' })).toBeDefined()
  fireEvent.click(screen.getByRole('button', { name: 'Remove line 2' }))
  expect(screen.queryByRole('combobox', { name: 'Product (line 2)' })).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Save draft' }))
  await waitFor(() => expect(post).toHaveBeenCalledWith('/inventory/receipts', {
    supplier_name: 'Supplier', reference: '', lines: [{ product: 1, qty: '1.255', unit_cost: '900.50', in_purchase_unit: false }],
  }))
})

it('shows a server fractional-piece error inline on quantity', async () => {
  vi.spyOn(api, 'post').mockRejectedValue({ isAxiosError: true, response: { data: { qty: ['piece requires whole quantities.'] } } })
  renderForm()
  fireEvent.click(screen.getByRole('button', { name: 'Save draft' }))
  await waitFor(() => expect(screen.getByText('piece requires whole quantities.')).toBeDefined())
  expect(screen.getByLabelText(/Quantity \(piece, line 1\)/).getAttribute('aria-invalid')).toBe('true')
})

it('shows nested receipt line errors on the corresponding fields', async () => {
  vi.spyOn(api, 'post').mockRejectedValue({ isAxiosError: true, response: { data: { lines: [{ unit_cost: ['Ensure this value is greater than or equal to 0.'] }] } } })
  renderForm()
  fireEvent.click(screen.getByRole('button', { name: 'Save draft' }))
  await waitFor(() => expect(screen.getByText('Ensure this value is greater than or equal to 0.')).toBeDefined())
  expect(screen.getByLabelText(/Unit cost \(TZS\/piece, line 1\)/).getAttribute('aria-invalid')).toBe('true')
})

it('keeps existing sale-unit receiving for products without a purchase unit', () => {
  renderForm()
  expect(screen.queryByRole('radio')).toBeNull()
  expect(screen.queryByRole('status', { name: 'Stock preview (line 1)' })).toBeNull()
})

it('names the chosen unit, previews exact costs, and sends purchase-unit quantities', async () => {
  const post = vi.spyOn(api, 'post').mockResolvedValue({ data: { id: 7 } })
  renderForm(true)
  fireEvent.click(screen.getByRole('radio', { name: 'carton (purchase)' }))
  expect(screen.getByLabelText('Quantity (carton, line 1)').getAttribute('value')).toBe('')
  expect(screen.getByLabelText('Unit cost (TZS/carton, line 1)').getAttribute('value')).toBe('')
  fireEvent.change(screen.getByLabelText('Quantity (carton, line 1)'), { target: { value: '3' } })
  fireEvent.change(screen.getByLabelText('Unit cost (TZS/carton, line 1)'), { target: { value: '1000' } })
  expect(screen.getByText('+9 piece')).toBeDefined()
  expect(screen.getByText('TZS 333.33')).toBeDefined()
  fireEvent.click(screen.getByRole('button', { name: 'Save draft' }))
  await waitFor(() => expect(post).toHaveBeenCalledWith('/inventory/receipts', {
    supplier_name: 'Supplier', reference: '', lines: [{ product: 1, qty: '3', unit_cost: '1000', in_purchase_unit: true }],
  }))
})

it('switches back to sale units without silently reinterpreting a carton quantity or cost', () => {
  renderForm(true)
  fireEvent.click(screen.getByRole('radio', { name: 'carton (purchase)' }))
  fireEvent.change(screen.getByLabelText('Quantity (carton, line 1)'), { target: { value: '3' } })
  fireEvent.change(screen.getByLabelText('Unit cost (TZS/carton, line 1)'), { target: { value: '1000' } })
  fireEvent.click(screen.getByRole('radio', { name: 'piece (sale)' }))
  expect(screen.getByLabelText('Quantity (piece, line 1)').getAttribute('value')).toBe('')
  expect(screen.getByLabelText('Unit cost (TZS/piece, line 1)').getAttribute('value')).toBe('')
  fireEvent.change(screen.getByLabelText('Quantity (piece, line 1)'), { target: { value: '6' } })
  fireEvent.change(screen.getByLabelText('Unit cost (TZS/piece, line 1)'), { target: { value: '12.50' } })
  expect(screen.getByText('+6 piece')).toBeDefined()
  expect(screen.getByText('TZS 12.50')).toBeDefined()
})

it('associates a purchase-unit server error with the unit choices', async () => {
  vi.spyOn(api, 'post').mockRejectedValue({ isAxiosError: true, response: { data: { lines: [{ in_purchase_unit: ['This product no longer has a purchase conversion.'] }] } } })
  renderForm(true)
  fireEvent.click(screen.getByRole('button', { name: 'Save draft' }))
  await waitFor(() => expect(screen.getByText('This product no longer has a purchase conversion.')).toBeDefined())
  expect(screen.getByRole('group', { name: 'Receiving unit (line 1)' }).getAttribute('aria-describedby')).toBe('receipt-unit-error-0')
})
