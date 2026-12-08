import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { api } from '../../lib/api'
import { categoriesQuery, unitsQuery } from './api'
import { ProductForm } from './ProductForm'

afterEach(() => vi.restoreAllMocks())

function renderForm(error?: unknown) {
  const submit = vi.fn()
  const client = new QueryClient({ defaultOptions: { queries: { enabled: false } } })
  client.setQueryData(categoriesQuery.queryKey, [{ id: 1, name: 'Groceries' }])
  client.setQueryData(unitsQuery.queryKey, [{ id: 1, code: 'pcs', allows_fraction: false }])
  render(<QueryClientProvider client={client}><ProductForm pending={false} error={error} onSubmit={submit} /></QueryClientProvider>)
  return submit
}

it('requires explicit free-price confirmation and sends decimal strings and parsed barcodes', () => {
  const submit = renderForm()
  fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Rice' } })
  fireEvent.change(screen.getByLabelText('SKU'), { target: { value: 'RICE-1' } })
  fireEvent.change(screen.getByLabelText('Unit'), { target: { value: '1' } })
  fireEvent.change(screen.getByLabelText('Barcodes (optional)'), { target: { value: ' 00123, 00456\n00789\n' } })
  fireEvent.change(screen.getByLabelText('Cost (TZS)'), { target: { value: '900.50' } })
  fireEvent.change(screen.getByLabelText('Retail price (TZS)'), { target: { value: '0.00' } })
  const save = screen.getByRole('button', { name: 'Create product' })
  expect(save.hasAttribute('disabled')).toBe(true)
  fireEvent.submit(save.closest('form')!)
  expect(submit).not.toHaveBeenCalled()
  fireEvent.click(screen.getByRole('checkbox', { name: 'Sell this product for free (TZS 0)' }))
  fireEvent.click(save)
  expect(submit).toHaveBeenCalledWith({
    name: 'Rice', sku: 'RICE-1', barcodes: ['00123', '00456', '00789'], unit: 1, category: null,
    retail_price: '0.00', last_cost: '900.50', min_stock: '0', tax_category: 'standard',
    is_active: true, confirm_zero_price: true,
  })
  fireEvent.change(screen.getByLabelText('Retail price (TZS)'), { target: { value: '1000.25' } })
  expect(screen.queryByRole('checkbox', { name: 'Sell this product for free (TZS 0)' })).toBeNull()
  fireEvent.click(save)
  expect(submit).toHaveBeenLastCalledWith(expect.objectContaining({ retail_price: '1000.25', confirm_zero_price: false }))
  fireEvent.change(screen.getByLabelText('Retail price (TZS)'), { target: { value: '0' } })
  expect(save.hasAttribute('disabled')).toBe(true)
})

it('shows the server clashing-product messages on SKU and barcode fields', () => {
  renderForm({ isAxiosError: true, response: { data: { sku: ['SKU already belongs to Rice.'], barcodes: ['Barcode already belongs to Milk.'] } } })
  expect(screen.getByText('SKU already belongs to Rice.')).toBeDefined()
  expect(screen.getByLabelText(/SKU/).getAttribute('aria-invalid')).toBe('true')
  expect(screen.getByText('Barcode already belongs to Milk.')).toBeDefined()
  expect(screen.getByLabelText(/Barcodes/).getAttribute('aria-invalid')).toBe('true')
})

it('creates a category inline and selects it without submitting the product', async () => {
  const post = vi.spyOn(api, 'post').mockResolvedValue({ data: { id: 2, name: 'Household' } })
  const submit = renderForm()
  fireEvent.click(screen.getByRole('button', { name: 'New category' }))
  fireEvent.change(screen.getByLabelText('New category name'), { target: { value: ' Household ' } })
  fireEvent.keyDown(screen.getByLabelText('New category name'), { key: 'Enter' })
  await waitFor(() => expect(post).toHaveBeenCalledWith('/categories', { name: 'Household' }))
  await waitFor(() => expect(screen.queryByLabelText('New category name')).toBeNull())
  expect(submit).not.toHaveBeenCalled()
})

it.each(['0', '0.00', '.00', '-0.00', '+0.0'])('requires confirmation for zero written as %s', (price) => {
  renderForm()
  fireEvent.change(screen.getByLabelText('Retail price (TZS)'), { target: { value: price } })
  expect(screen.getByRole('checkbox', { name: 'Sell this product for free (TZS 0)' })).toBeDefined()
  expect(screen.getByRole('button', { name: 'Create product' }).hasAttribute('disabled')).toBe(true)
})
