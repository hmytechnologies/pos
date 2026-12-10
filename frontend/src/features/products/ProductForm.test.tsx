import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { ToastProvider } from '../../components/Toast'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { api } from '../../lib/api'
import { categoriesQuery, unitsQuery } from './api'
import { ProductForm } from './ProductForm'
import type { Product } from './api'

const photoProduct: Product = {
  id: 7, name: 'Milk', sku: 'MILK', unit: 1, unit_code: 'pcs', allows_fraction: false,
  category: null, category_name: '', purchase_unit: null, purchase_unit_code: '', conversion_factor: null,
  last_cost: '1000.00', retail_price: '1500.00', wholesale_price: null, min_stock: '0.000',
  tax_category: 'standard', is_active: true, barcodes: [], image: null,
}

afterEach(() => vi.restoreAllMocks())

function renderForm(error?: unknown, product?: Product) {
  const submit = vi.fn()
  const client = new QueryClient({ defaultOptions: { queries: { enabled: false } } })
  client.setQueryData(categoriesQuery.queryKey, [{ id: 1, name: 'Groceries' }])
  client.setQueryData(unitsQuery.queryKey, [{ id: 1, code: 'pcs', allows_fraction: false }, { id: 2, code: 'carton', allows_fraction: false }, { id: 3, code: 'kg', allows_fraction: true }])
  render(<QueryClientProvider client={client}><ToastProvider><ProductForm product={product} pending={false} error={error} onSubmit={submit} /></ToastProvider></QueryClientProvider>)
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
    purchase_unit: null, conversion_factor: null,
    retail_price: '0.00', wholesale_price: null, last_cost: '900.50', min_stock: '0', tax_category: 'standard',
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

it('sends an optional wholesale decimal, clears it to null and exposes server field errors', () => {
  const submit = renderForm({ isAxiosError: true, response: { data: { wholesale_price: ['Ensure this value is greater than or equal to 0.'] } } })
  const wholesale = screen.getByLabelText('Wholesale price (TZS)')
  expect(wholesale.getAttribute('aria-invalid')).toBe('true')
  expect(wholesale.getAttribute('aria-describedby')).toContain('wholesale-price-error')
  expect(screen.getByText('Ensure this value is greater than or equal to 0.')).toBeDefined()
  fireEvent.change(wholesale, { target: { value: ' 900.25 ' } })
  fireEvent.submit(wholesale.closest('form')!)
  expect(submit).toHaveBeenLastCalledWith(expect.objectContaining({ wholesale_price: '900.25' }))
  fireEvent.change(wholesale, { target: { value: '0.00' } })
  fireEvent.submit(wholesale.closest('form')!)
  expect(submit).toHaveBeenLastCalledWith(expect.objectContaining({ wholesale_price: '0.00' }))
  fireEvent.change(wholesale, { target: { value: '' } })
  fireEvent.submit(wholesale.closest('form')!)
  expect(submit).toHaveBeenLastCalledWith(expect.objectContaining({ wholesale_price: null }))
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

it.each(['0', '-2', '24.5', 'abc', '1.0001'])('refuses invalid whole-unit conversion %s before saving', (factor) => {
  const submit = renderForm()
  fireEvent.change(screen.getByLabelText('Unit'), { target: { value: '1' } })
  fireEvent.change(screen.getByLabelText('Purchase unit (optional)'), { target: { value: '2' } })
  fireEvent.change(screen.getByLabelText('Sale units per purchase unit'), { target: { value: factor } })
  fireEvent.submit(screen.getByRole('button', { name: 'Create product' }).closest('form')!)
  expect(submit).not.toHaveBeenCalled()
  const input = screen.getByLabelText(/Sale units per purchase unit/)
  expect(input.getAttribute('aria-invalid')).toBe('true')
  expect(document.getElementById('conversion-factor-error')?.textContent).toBeTruthy()
  expect(input.getAttribute('aria-describedby')).toContain('conversion-factor-error')
})

it('requires paired fields, saves a decimal factor for a fractional sale unit, and clears both together', () => {
  const submit = renderForm()
  fireEvent.change(screen.getByLabelText('Unit'), { target: { value: '3' } })
  fireEvent.change(screen.getByLabelText('Purchase unit (optional)'), { target: { value: '2' } })
  const form = screen.getByRole('button', { name: 'Create product' }).closest('form')!
  fireEvent.submit(form)
  expect(submit).not.toHaveBeenCalled()
  expect(screen.getByText('A purchase unit needs a conversion factor.')).toBeDefined()
  fireEvent.change(screen.getByLabelText(/Sale units per purchase unit/), { target: { value: '2.500' } })
  fireEvent.submit(form)
  expect(submit).toHaveBeenLastCalledWith(expect.objectContaining({ purchase_unit: 2, conversion_factor: '2.500' }))
  fireEvent.change(screen.getByLabelText('Purchase unit (optional)'), { target: { value: '' } })
  fireEvent.submit(form)
  expect(submit).toHaveBeenLastCalledWith(expect.objectContaining({ purchase_unit: null, conversion_factor: null }))
})

it('shows server conversion errors on their associated fields', () => {
  renderForm({ isAxiosError: true, response: { data: { purchase_unit: ['Choose a valid purchase unit.'], conversion_factor: ['The conversion factor must be above 0.'] } } })
  expect(screen.getByLabelText(/Purchase unit \(optional\)/).getAttribute('aria-describedby')).toBe('purchase-unit-error')
  expect(screen.getByLabelText(/Sale units per purchase unit/).getAttribute('aria-describedby')).toContain('conversion-factor-error')
})

it('initializes an edit conversion and explains that changing it keeps old receipts unchanged', () => {
  const product: Product = {
    id: 7, name: 'Milk', sku: 'M16-MILK', unit: 1, unit_code: 'pcs', allows_fraction: false,
    category: null, category_name: '', purchase_unit: 2, purchase_unit_code: 'carton', conversion_factor: '24.000',
    last_cost: '1000.00', retail_price: '1500.00', wholesale_price: null, min_stock: '0.000',
    tax_category: 'standard', is_active: true, barcodes: [], image: null,
  }
  const submit = renderForm(undefined, product)
  expect(screen.getByDisplayValue('24.000')).toBeDefined()
  fireEvent.change(screen.getByLabelText('Sale units per purchase unit'), { target: { value: '12' } })
  expect(screen.getByText(/Past receipts keep their original conversion factor/)).toBeDefined()
  fireEvent.submit(screen.getByRole('button', { name: 'Save changes' }).closest('form')!)
  expect(submit).toHaveBeenCalledWith(expect.objectContaining({ conversion_factor: '12', purchase_unit: 2 }))
})

it.each([
  { file: new File(['not an image'], 'photo.svg', { type: 'image/svg+xml' }), message: 'Choose a JPEG, PNG or WebP photo.' },
  { file: new File([new Uint8Array(2 * 1024 * 1024 + 1)], 'large.jpg', { type: 'image/jpeg' }), message: 'Photo must be 2 MB or smaller.' },
])('rejects invalid photo uploads inline before sending: $message', async ({ file, message }) => {
  const put = vi.spyOn(api, 'put')
  renderForm(undefined, photoProduct)
  fireEvent.change(screen.getByLabelText('Product photo'), { target: { files: [file] } })
  expect(await screen.findByRole('alert')).toHaveProperty('textContent', message)
  expect(put).not.toHaveBeenCalled()
  expect(screen.getByLabelText('Product photo').getAttribute('aria-invalid')).toBe('true')
})

it('removes a photo with the dedicated endpoint without saving product details', async () => {
  const remove = vi.spyOn(api, 'delete').mockResolvedValue({ data: { ...photoProduct, image: null } })
  const submit = renderForm(undefined, { ...photoProduct, image: '/media/products/milk.jpg' })
  expect(screen.getByAltText('Milk').getAttribute('src')).toBe('/media/products/milk.jpg')
  expect(screen.getByRole('button', { name: 'Replace' })).toBeDefined()
  fireEvent.click(screen.getByRole('button', { name: 'Remove' }))
  await waitFor(() => expect(remove).toHaveBeenCalledWith('/products/7/image'))
  expect(submit).not.toHaveBeenCalled()
})

it('shows unavailable photo API errors inline', async () => {
  vi.spyOn(api, 'delete').mockRejectedValue({ isAxiosError: true, response: { status: 404, data: { detail: 'Photo endpoint not available yet.' } } })
  renderForm(undefined, { ...photoProduct, image: '/media/products/milk.jpg' })
  fireEvent.click(screen.getByRole('button', { name: 'Remove' }))
  expect(await screen.findByText('Photo endpoint not available yet.')).toBeDefined()
})
