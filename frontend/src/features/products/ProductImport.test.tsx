import type { ReactNode } from 'react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { ToastProvider } from '../../components/Toast'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { AxiosError, AxiosHeaders } from 'axios'
import { afterEach, expect, it, vi } from 'vitest'
import { api, type Schemas } from '../../lib/api'
import { ProductImport } from './ProductImport'

vi.mock('@tanstack/react-router', () => ({
  Link: ({ children, to, params, ...props }: { children: ReactNode; to: string; params?: { productId: number }; className?: string; 'aria-label'?: string }) =>
    <a href={params ? to.replace('$productId', String(params.productId)) : to} {...props}>{children}</a>,
}))
afterEach(() => { cleanup(); vi.restoreAllMocks() })

const row: Schemas['ImportRow'] = {
  row: 2, sku: 'M13-RICE', name: 'Rice', barcodes: ['0012345'], category: 'Groceries',
  unit: 'kg', retail_price: '2500.00', cost: '2000.00', tax_category: 'standard',
  min_stock: '2.000', opening_qty: '10.500',
}
const preview: Schemas['ImportPreview'] = {
  total_rows: 2, valid_count: 1, skipped_count: 1, new_categories: ['Groceries'],
  rows: [row], errors: [{ row: 3, column: 'unit', message: 'Unknown unit: bag.' }],
}
const result: Schemas['ImportResult'] = {
  total_rows: 2, created_count: 1, skipped_count: 1, opening_movements: 1,
  new_categories: ['Groceries'], products: [{ row: 2, id: 71, sku: 'M13-RICE' }],
  errors: preview.errors,
}
const httpError = (status: number, data: unknown) => new AxiosError('Request failed', 'ERR', undefined, undefined, {
  status, statusText: '', data, headers: {}, config: { headers: new AxiosHeaders() },
})

function setup() {
  vi.spyOn(api, 'get').mockResolvedValue({ data: [
    { name: 'sku', label: 'SKU', required: true, description: 'Unique product code.', example: 'M13-RICE' },
    { name: 'unit', label: 'Unit', required: true, description: 'Sale unit.', example: 'piece' },
  ] })
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 }, mutations: { retry: false } } })
  render(<QueryClientProvider client={client}><ToastProvider><ProductImport /></ToastProvider></QueryClientProvider>)
  return client
}

function upload(file = new File(['sku,name\nM13-RICE,Rice'], 'products.csv', { type: 'text/csv' })) {
  fireEvent.change(screen.getByLabelText('Excel or CSV file'), { target: { files: [file] } })
  fireEvent.click(screen.getByRole('button', { name: 'Preview file' }))
  return file
}

it('keeps the native file picker mounted so it displays the selected filename', () => {
  setup()
  const picker = screen.getByLabelText('Excel or CSV file')
  const file = new File(['sku,name'], 'selected.csv', { type: 'text/csv' })
  fireEvent.change(picker, { target: { files: [file] } })
  expect(screen.getByLabelText('Excel or CSV file')).toBe(picker)
  expect(screen.getByText('Selected: selected.csv')).toBeDefined()
})

it('previews errors and valid rows, confirms the same File, shows the result and refreshes affected queries', async () => {
  const post = vi.spyOn(api, 'post').mockResolvedValueOnce({ data: preview }).mockResolvedValueOnce({ data: result })
  const client = setup()
  const invalidate = vi.spyOn(client, 'invalidateQueries')
  expect(screen.getByRole('button', { name: 'Download Excel template' })).toBeDefined()
  await screen.findByText('Unique product code.')
  const file = upload()
  await screen.findByRole('heading', { name: 'Valid products (1)' })
  expect(within(screen.getByRole('region', { name: 'Row errors' })).getByText('Unknown unit: bag.')).toBeDefined()
  expect(within(screen.getByRole('region', { name: 'Row errors' })).getByText('Unit')).toBeDefined()
  expect(within(screen.getByRole('region', { name: 'Template columns' })).getByText('SKU')).toBeDefined()
  expect(within(screen.getByRole('region', { name: 'Valid products' })).getByText('Rice')).toBeDefined()
  expect(screen.getByText('0012345')).toBeDefined()
  expect(post).toHaveBeenCalledOnce()
  fireEvent.click(screen.getByRole('button', { name: 'Import 1 product' }))
  await screen.findByText('Import complete: 1 product created')
  expect(post.mock.calls.map((call) => call[0])).toEqual(['/products/import/preview', '/products/import/confirm'])
  for (const call of post.mock.calls) {
    const body = call[1] as FormData
    expect(body.get('file')).toBe(file)
    expect(body.get('confirm_zero_price')).toBe('false')
  }
  expect(screen.getByRole('link', { name: 'Open product M13-RICE' }).getAttribute('href')).toBe('/products/71')
  expect(screen.getByText('1 opening stock movements recorded. 1 rows skipped.')).toBeDefined()
  for (const key of ['products', 'categories', 'inventory', 'stock']) {
    expect(invalidate).toHaveBeenCalledWith({ queryKey: [key] })
  }
  fireEvent.click(screen.getByRole('button', { name: 'Import another file' }))
  expect(screen.getByLabelText('Excel or CSV file')).toBeDefined()
  expect(screen.queryByRole('button', { name: 'Import 1 product' })).toBeNull()
})

it('shows a 400 whole-file error from apiErrors without offering confirmation', async () => {
  vi.spyOn(api, 'post').mockRejectedValue(httpError(400, { file: ['The CSV exceeds 5 MB.'] }))
  setup()
  upload()
  expect(await screen.findByRole('alert')).toHaveProperty('textContent', 'The CSV exceeds 5 MB.')
  expect(screen.queryByRole('button', { name: /^Import \d/ })).toBeNull()
  expect(screen.getByRole('button', { name: 'Preview file' }).hasAttribute('disabled')).toBe(false)
})

it('downloads an authenticated blob with the required filename regardless of the server header', async () => {
  setup()
  const blob = new Blob(['sku,name\nM13-RICE,Rice'], { type: 'text/csv' })
  vi.mocked(api.get).mockResolvedValueOnce({ data: blob })
  const create = vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:template')
  const revoke = vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {})
  let downloaded: { filename: string; url: string } | undefined
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) {
    downloaded = { filename: this.download, url: this.href }
  })
  fireEvent.click(screen.getByRole('button', { name: 'Download Excel template' }))
  await waitFor(() => expect(create).toHaveBeenCalledWith(blob))
  expect(api.get).toHaveBeenCalledWith('/products/import/template', { responseType: 'blob' })
  expect(downloaded?.filename).toBe('products-template.xlsx')
  expect(downloaded?.url).toBe('blob:template')
  expect(revoke).toHaveBeenCalledWith('blob:template')
})

it('rechecks zero prices with the same file, discards the old preview and confirms the checked choice', async () => {
  let complete!: (value: { data: Schemas['ImportPreview'] }) => void
  const post = vi.spyOn(api, 'post').mockResolvedValueOnce({ data: preview })
    .mockImplementationOnce(() => new Promise((resolve) => { complete = resolve }))
    .mockResolvedValueOnce({ data: { ...result, opening_movements: 0 } })
  const client = setup()
  const invalidate = vi.spyOn(client, 'invalidateQueries')
  const file = upload()
  await screen.findByRole('button', { name: 'Import 1 product' })
  fireEvent.click(screen.getByRole('checkbox', { name: 'Allow zero retail prices' }))
  await waitFor(() => expect(post).toHaveBeenCalledTimes(2))
  expect(screen.queryByRole('button', { name: 'Import 1 product' })).toBeNull()
  expect(screen.getByRole('checkbox').hasAttribute('disabled')).toBe(true)
  expect((post.mock.calls[1][1] as FormData).get('file')).toBe(file)
  expect((post.mock.calls[1][1] as FormData).get('confirm_zero_price')).toBe('true')
  complete({ data: preview })
  fireEvent.click(await screen.findByRole('button', { name: 'Import 1 product' }))
  await screen.findByText('Import complete: 1 product created')
  expect((post.mock.calls[2][1] as FormData).get('confirm_zero_price')).toBe('true')
  expect(invalidate).not.toHaveBeenCalledWith({ queryKey: ['stock'] })
  expect(invalidate).not.toHaveBeenCalledWith({ queryKey: ['inventory'] })
})

it('replaces a preview when a different file is chosen and blocks duplicate confirmation while busy', async () => {
  let complete!: (value: { data: Schemas['ImportResult'] }) => void
  const post = vi.spyOn(api, 'post').mockResolvedValueOnce({ data: preview }).mockResolvedValueOnce({ data: preview })
    .mockImplementationOnce(() => new Promise((resolve) => { complete = resolve }))
  setup()
  upload()
  fireEvent.click(await screen.findByRole('button', { name: 'Choose another file' }))
  expect(screen.queryByRole('button', { name: 'Import 1 product' })).toBeNull()
  const nextFile = upload(new File(['sku,name\nM13-NEW,Other'], 'next.csv', { type: 'text/csv' }))
  const confirm = await screen.findByRole('button', { name: 'Import 1 product' })
  fireEvent.click(confirm)
  await screen.findByRole('button', { name: 'Importing products...' })
  fireEvent.click(confirm)
  expect(screen.getByRole('button', { name: 'Choose another file' }).hasAttribute('disabled')).toBe(true)
  await waitFor(() => expect(post).toHaveBeenCalledTimes(3))
  expect((post.mock.calls[2][1] as FormData).get('file')).toBe(nextFile)
  complete({ data: result })
  await screen.findByText('Import complete: 1 product created')
})

it('requires a fresh preview after a concurrent SKU/barcode conflict', async () => {
  const post = vi.spyOn(api, 'post').mockResolvedValueOnce({ data: preview })
    .mockRejectedValueOnce(httpError(409, { detail: 'SKU already exists.' }))
    .mockResolvedValueOnce({ data: { ...preview, valid_count: 0, rows: [] } })
  setup()
  const file = upload()
  fireEvent.click(await screen.findByRole('button', { name: 'Import 1 product' }))
  expect(await screen.findByRole('alert')).toHaveProperty('textContent', expect.stringContaining('Retry the preview'))
  expect(screen.queryByRole('button', { name: 'Import 1 product' })).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Retry preview' }))
  const confirm = await screen.findByRole('button', { name: 'Import 0 products' })
  expect(confirm.hasAttribute('disabled')).toBe(true)
  expect((post.mock.calls[2][1] as FormData).get('file')).toBe(file)
})

it('caps all large tables at 50 rows and pages valid products, errors and created links independently', async () => {
  const rows = Array.from({ length: 5000 }, (_, index) => ({ ...row, row: index + 2, sku: `M13-${index}`, name: `Product ${index}` }))
  const errors = Array.from({ length: 5000 }, (_, index) => ({ row: index + 5002, column: 'sku', message: `Duplicate ${index}` }))
  vi.spyOn(api, 'post').mockResolvedValueOnce({ data: { ...preview, total_rows: 10000, valid_count: 5000, skipped_count: 5000, rows, errors } })
    .mockResolvedValueOnce({ data: { ...result, created_count: 5000, products: rows.map((item, index) => ({ row: item.row, id: index + 1, sku: item.sku })), errors } })
  setup()
  upload()
  const valid = await screen.findByRole('region', { name: 'Valid products' })
  const skipped = screen.getByRole('region', { name: 'Row errors' })
  expect(within(valid).getAllByRole('row')).toHaveLength(51)
  expect(within(skipped).getAllByRole('row')).toHaveLength(51)
  fireEvent.click(within(valid.closest('section')!).getByRole('button', { name: 'Next' }))
  expect(within(valid).getByText('Product 50')).toBeDefined()
  expect(within(valid).queryByText('Product 0')).toBeNull()
  expect(within(skipped).getByText('Duplicate 0')).toBeDefined()
  fireEvent.click(within(skipped.closest('section')!).getByRole('button', { name: 'Next' }))
  expect(within(skipped).getByText('Duplicate 50')).toBeDefined()
  fireEvent.click(screen.getByRole('button', { name: 'Import 5000 products' }))
  const created = await screen.findByRole('region', { name: 'Created products' })
  expect(within(created).getAllByRole('link')).toHaveLength(50)
  fireEvent.click(within(created.closest('section')!).getByRole('button', { name: 'Next' }))
  expect(within(created).getByText('M13-50')).toBeDefined()
})

it('accepts a dropped file and reports multiple-file drops without replacing the selection', async () => {
  const post = vi.spyOn(api, 'post').mockResolvedValue({ data: preview })
  setup()
  const file = new File(['sku,name'], 'dropped.csv', { type: 'text/csv' })
  const dropzone = screen.getByLabelText('Excel or CSV file').closest('.import-file')!
  fireEvent.drop(dropzone, { dataTransfer: { files: [file, file] } })
  expect(screen.getByRole('alert').textContent).toBe('Choose one file at a time.')
  fireEvent.drop(dropzone, { dataTransfer: { files: [file] } })
  fireEvent.click(screen.getByRole('button', { name: 'Preview file' }))
  await screen.findByRole('button', { name: 'Import 1 product' })
  expect((post.mock.calls[0][1] as FormData).get('file')).toBe(file)
})
