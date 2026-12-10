import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { ToastProvider } from '../../components/Toast'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { AxiosError, AxiosHeaders } from 'axios'
import { afterEach, beforeAll, expect, it, vi } from 'vitest'
import { api, type Schemas } from '../../lib/api'
import { Adjustments } from './Adjustments'
import { adjustmentStockQuery } from './api'

const stock: Schemas['StockRow'] = { product: 7, sku: 'RICE-7', name: 'Rice', unit_code: 'kg', allows_fraction: true,
  is_active: true, min_stock: '5.000', qty: '20.000' }
const adjustment: Schemas['Adjustment'] = { id: 1, product: 7, sku: 'RICE-7', product_name: 'Rice', reason: 'count_correction', note: 'Counted twice.',
  counted_qty: '19.000', expected_qty: '20.000', qty_before: '18.000', qty_after: '17.000', qty_delta: '-1.000',
  username: 'stock-keeper', approver_username: 'manager', created_at: '2026-12-09T15:00:00Z' }
const needed: Schemas['NeededApproval'] = { action: 'stock_adjust', line: null, product: null, qty: null, sale_total: null, price_tier: null }
const httpError = (status: number, data: unknown) => new AxiosError('Request failed', 'ERR', undefined, undefined, {
  status, statusText: '', data, headers: {}, config: { headers: new AxiosHeaders() },
})

beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function () { this.setAttribute('open', '') }
  HTMLDialogElement.prototype.close = function () { this.removeAttribute('open') }
})
afterEach(() => { cleanup(); vi.restoreAllMocks() })

function show(needsApproval = false, allowsFraction = true, cachedQty?: string) {
  let current = stock.qty
  const get = vi.spyOn(api, 'get').mockImplementation(async (url) => {
    if (url === '/approvers') return { data: [{ id: 2, username: 'manager', actions: ['stock_adjust'] }] }
    if (url === '/products/7') return { data: { id: 7, name: stock.name, sku: stock.sku, unit_code: stock.unit_code } }
    return { data: { count: url === '/inventory/adjustments' ? 0 : 1, next: null, previous: null,
      results: url === '/inventory/adjustments' ? [] : url === '/products' ? [] : [{ ...stock, qty: current, allows_fraction: allowsFraction }] } }
  })
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 }, mutations: { retry: false } } })
  if (cachedQty) client.setQueryData(adjustmentStockQuery(7).queryKey, { ...stock, qty: cachedQty })
  render(<QueryClientProvider client={client}><ToastProvider><Adjustments initialProduct={7} needsApproval={needsApproval} /></ToastProvider></QueryClientProvider>)
  return { client, get, setStock: (qty: string) => { current = qty } }
}

async function fill(quantity = '19.000', reason = 'count_correction') {
  fireEvent.change(await screen.findByLabelText('Counted quantity (kg)'), { target: { value: quantity } })
  fireEvent.change(screen.getByLabelText('Reason (required)'), { target: { value: reason } })
  fireEvent.change(screen.getByLabelText('Note (optional)'), { target: { value: ' Counted twice. ' } })
}

async function approve() {
  await screen.findByRole('option', { name: 'manager' })
  fireEvent.change(screen.getByLabelText('Approver'), { target: { value: '2' } })
  fireEvent.change(screen.getByLabelText('Manager PIN'), { target: { value: '1234' } })
  fireEvent.click(screen.getByRole('button', { name: 'Approve adjustment' }))
}

it('starts from a freshly loaded balance, not a cached balance, and keeps the product while searching', async () => {
  show(false, true, '100.000')
  await fill()
  expect(screen.getByText('At count start').nextElementSibling?.textContent).toBe('20 kg')
  fireEvent.change(screen.getByLabelText('Search product'), { target: { value: 'rice' } })
  await waitFor(() => expect((screen.getByLabelText('Search product') as HTMLInputElement).value).toBe('rice'))
  expect((screen.getByLabelText('Product') as HTMLSelectElement).value).toBe('7')
  expect((screen.getByLabelText('Counted quantity (kg)') as HTMLInputElement).value).toBe('19.000')
})

it('keeps expected_qty at count start after refetch and reuses the exact spec through PIN approval and resend', async () => {
  const post = vi.spyOn(api, 'post')
    .mockRejectedValueOnce(httpError(403, { code: 'approval_required', detail: 'Manager approval required.', approvals: [needed] }))
    .mockResolvedValueOnce({ data: { token: 'adjustment-token' } })
    .mockResolvedValueOnce({ data: adjustment })
  const { client, setStock } = show(true)
  const invalidate = vi.spyOn(client, 'invalidateQueries')
  await fill()
  expect(within(screen.getByRole('combobox', { name: 'Product' })).getByRole('option', { name: 'Rice / RICE-7 / kg' })).toBeDefined()
  setStock('18.000')
  await client.invalidateQueries({ queryKey: adjustmentStockQuery(7).queryKey })
  await waitFor(() => expect(screen.getByText('18 kg')).toBeDefined())
  expect(screen.getByText('At count start').nextElementSibling?.textContent).toBe('20 kg')
  expect(screen.getByRole('status').textContent).toBe('17 kg')
  fireEvent.click(screen.getByRole('button', { name: 'Continue to manager PIN' }))
  await approve()
  expect(await screen.findByText(/Adjustment recorded for Rice: 18 to 17/)).toBeDefined()
  const spec = { product: 7, counted_qty: '19.000', expected_qty: '20.000', reason: 'count_correction', note: 'Counted twice.' }
  expect(post).toHaveBeenNthCalledWith(1, '/inventory/adjustments', { ...spec, approval: '' })
  expect(post).toHaveBeenNthCalledWith(2, '/approvals', { action: 'stock_adjust', adjustment: spec, pin: '1234', approver: 2 })
  expect(post).toHaveBeenNthCalledWith(3, '/inventory/adjustments', { ...spec, approval: 'adjustment-token' })
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ['inventory'] })
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ['stock'] })
  expect(screen.queryByLabelText('Counted quantity (kg)')).toBeNull()
  expect((screen.getByLabelText('Product') as HTMLSelectElement).value).toBe('')
})

it('requires a reason and refuses fractional piece counts before a request', async () => {
  const post = vi.spyOn(api, 'post')
  show(false, false)
  fireEvent.change(await screen.findByLabelText('Counted quantity (kg)'), { target: { value: '2' } })
  fireEvent.click(screen.getByRole('button', { name: 'Record adjustment' }))
  expect(await screen.findByText('Choose a reason for this adjustment.')).toBeDefined()
  expect(post).not.toHaveBeenCalled()
  await fill('1.5')
  fireEvent.click(screen.getByRole('button', { name: 'Record adjustment' }))
  expect(await screen.findByText('This product requires whole numbers.')).toBeDefined()
  expect(post).not.toHaveBeenCalled()
})

it('submits a delta and shows the negative-stock field error from the server verbatim', async () => {
  const post = vi.spyOn(api, 'post').mockRejectedValue(httpError(400, { delta: ['This adjustment would make stock negative.'] }))
  show()
  await screen.findByLabelText('Counted quantity (kg)')
  fireEvent.click(screen.getByLabelText('Change by (delta)'))
  fireEvent.change(screen.getByLabelText('Change by (kg)'), { target: { value: '-21' } })
  fireEvent.change(screen.getByLabelText('Reason (required)'), { target: { value: 'damage' } })
  fireEvent.click(screen.getByRole('button', { name: 'Record adjustment' }))
  expect(await screen.findByText('This adjustment would make stock negative.')).toBeDefined()
  expect(post).toHaveBeenCalledWith('/inventory/adjustments', { product: 7, delta: '-21', reason: 'damage', note: '', approval: '' })
  expect((screen.getByRole('textbox', { name: /^Change by \(kg\)/ }) as HTMLInputElement).value).toBe('-21')
})

it('asks for a fresh PIN after approval_invalid and does not change the submitted count', async () => {
  const post = vi.spyOn(api, 'post')
    .mockRejectedValueOnce(httpError(403, { code: 'approval_required', detail: 'Approval required.', approvals: [needed] }))
    .mockResolvedValueOnce({ data: { token: 'expired' } })
    .mockRejectedValueOnce(httpError(403, { code: 'approval_invalid', detail: 'Approval expired. Ask again.', approvals: [needed] }))
    .mockResolvedValueOnce({ data: { token: 'fresh' } })
    .mockResolvedValueOnce({ data: adjustment })
  show(true)
  await fill()
  fireEvent.click(screen.getByRole('button', { name: 'Continue to manager PIN' }))
  await approve()
  expect(await screen.findByText('Approval expired. Ask again.')).toBeDefined()
  expect((screen.getByLabelText('Manager PIN') as HTMLInputElement).value).toBe('')
  await approve()
  await screen.findByText(/Adjustment recorded for Rice/)
  expect(post).toHaveBeenLastCalledWith('/inventory/adjustments', { product: 7, counted_qty: '19.000', expected_qty: '20.000',
    reason: 'count_correction', note: 'Counted twice.', approval: 'fresh' })
})

it('blocks duplicate submits and cancellation until the approved adjustment finishes', async () => {
  let complete!: (value: { data: Schemas['Adjustment'] }) => void
  const post = vi.spyOn(api, 'post')
    .mockRejectedValueOnce(httpError(403, { code: 'approval_required', detail: 'Approval required.', approvals: [needed] }))
    .mockResolvedValueOnce({ data: { token: 'token' } })
    .mockImplementationOnce(() => new Promise((resolve) => { complete = resolve }))
  show(true)
  await fill()
  fireEvent.click(screen.getByRole('button', { name: 'Continue to manager PIN' }))
  await approve()
  await waitFor(() => expect(post).toHaveBeenCalledTimes(3))
  expect(screen.getByRole('button', { name: 'Approving...' }).hasAttribute('disabled')).toBe(true)
  fireEvent(screen.getByRole('dialog'), new Event('cancel', { cancelable: true }))
  expect(screen.getByRole('dialog')).toBeDefined()
  fireEvent.submit(screen.getByRole('dialog').querySelector('form')!)
  expect(post).toHaveBeenCalledTimes(3)
  complete({ data: adjustment })
  await screen.findByText(/Adjustment recorded for Rice/)
})
