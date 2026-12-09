import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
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

function renderForm() {
  const client = new QueryClient({ defaultOptions: { queries: { enabled: false }, mutations: { retry: false } } })
  client.setQueryData(productsQuery({ q: '', status: 'active', category: '', offset: 0 }).queryKey, {
    count: 1, next: null, previous: null,
    results: [{
      id: 1, name: 'Rice', sku: 'RICE-1', unit_code: 'piece', unit: 1, allows_fraction: false,
      category: null, category_name: '', retail_price: '1500.00', wholesale_price: null, last_cost: '900.00',
      purchase_unit: null, purchase_unit_code: '', conversion_factor: '1.000',
      min_stock: '0.000', tax_category: 'standard', is_active: true, barcodes: [],
    }],
  })
  render(<QueryClientProvider client={client}><ReceiptForm /></QueryClientProvider>)
  fireEvent.change(screen.getByLabelText('Supplier name'), { target: { value: ' Supplier ' } })
  fireEvent.change(screen.getByRole('combobox', { name: 'Product (line 1)' }), { target: { value: '1' } })
  fireEvent.change(screen.getByLabelText('Quantity (line 1)'), { target: { value: '1.255' } })
  fireEvent.change(screen.getByLabelText('Unit cost (TZS, line 1)'), { target: { value: '900.50' } })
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
  expect(screen.getByLabelText(/Quantity \(line 1\)/).getAttribute('aria-invalid')).toBe('true')
})

it('shows nested receipt line errors on the corresponding fields', async () => {
  vi.spyOn(api, 'post').mockRejectedValue({ isAxiosError: true, response: { data: { lines: [{ unit_cost: ['Ensure this value is greater than or equal to 0.'] }] } } })
  renderForm()
  fireEvent.click(screen.getByRole('button', { name: 'Save draft' }))
  await waitFor(() => expect(screen.getByText('Ensure this value is greater than or equal to 0.')).toBeDefined())
  expect(screen.getByLabelText(/Unit cost \(TZS, line 1\)/).getAttribute('aria-invalid')).toBe('true')
})
