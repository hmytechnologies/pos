import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { ToastProvider } from '../../components/Toast'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { AxiosError, AxiosHeaders } from 'axios'
import { afterEach, beforeAll, expect, it, vi } from 'vitest'
import { api, type Schemas } from '../../lib/api'
import { VoidSale } from './VoidSale'
import { saleQuery } from './api'

const sale: Schemas['Sale'] = { id: 7, number: 'ZNZ1-000007', status: 'completed', created_at: '2026-12-09T09:00:00+03:00',
  register_session: 1, cashier: 1, cashier_username: 'cashier', buyer_name: '', buyer_id_type: '', buyer_id_number: '',
  price_tier: 'retail', lines: [], subtotal: '1000.00', discount_total: '0.00', vat: [], vat_total: '0.00',
  total: '1000.00', payments: [], change_due: '0.00', fiscal_status: 'pending', void: null }
const needed: Schemas['NeededApproval'] = { action: 'void_sale', line: null, product: null, qty: null, sale_total: null, price_tier: null }
const httpError = (status: number, data: unknown) => new AxiosError('Request failed', 'ERR', undefined, undefined, {
  status, statusText: '', data, headers: {}, config: { headers: new AxiosHeaders() },
})
beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function () { this.setAttribute('open', '') }
  HTMLDialogElement.prototype.close = function () { this.removeAttribute('open') }
})
afterEach(() => { cleanup(); vi.restoreAllMocks() })

function prompt(needsApproval = false) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 }, mutations: { retry: false } } })
  const onComplete = vi.fn()
  const onCancel = vi.fn()
  render(<QueryClientProvider client={client}><ToastProvider><VoidSale sale={sale} needsApproval={needsApproval} onComplete={onComplete} onCancel={onCancel} /></ToastProvider></QueryClientProvider>)
  return { client, onComplete, onCancel }
}

function confirm(needsApproval = false) {
  fireEvent.change(screen.getByLabelText(/^Reason \(required\)/), { target: { value: '  Wrong item scanned  ' } })
  fireEvent.click(screen.getByRole('button', { name: needsApproval ? 'Continue to manager approval' : 'Void sale' }))
}

it('requires a reason, focuses it, submits a direct void and refreshes sale/history', async () => {
  const post = vi.spyOn(api, 'post').mockResolvedValue({ data: { ...sale, status: 'voided' } })
  const { client, onComplete } = prompt()
  const invalidate = vi.spyOn(client, 'invalidateQueries')
  const cache = vi.spyOn(client, 'setQueryData')
  expect(document.activeElement).toBe(screen.getByLabelText('Reason (required)'))
  fireEvent.click(screen.getByRole('button', { name: 'Void sale' }))
  expect(await screen.findByText('Enter a reason for voiding this sale.')).toBeDefined()
  expect(post).not.toHaveBeenCalled()
  confirm()
  await waitFor(() => expect(onComplete).toHaveBeenCalledOnce())
  expect(post).toHaveBeenCalledWith('/sales/7/void', { reason: 'Wrong item scanned', approval: '' })
  expect(cache).toHaveBeenCalledWith(saleQuery(7).queryKey, expect.objectContaining({ status: 'voided' }))
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ['sales'] })
})

it('reuses ManagerApproval and resends the same reason with the PIN approval token', async () => {
  vi.spyOn(api, 'get').mockResolvedValue({ data: [{ id: 2, username: 'manager', actions: ['void_sale'] }] })
  const post = vi.spyOn(api, 'post')
    .mockRejectedValueOnce(httpError(403, { code: 'approval_required', detail: 'Manager approval required.', approvals: [needed] }))
    .mockResolvedValueOnce({ data: { token: 'void-token' } })
    .mockResolvedValueOnce({ data: { ...sale, status: 'voided' } })
  const { onComplete } = prompt(true)
  confirm(true)
  await screen.findByRole('option', { name: 'manager' })
  fireEvent.change(screen.getByLabelText('Approver'), { target: { value: '2' } })
  fireEvent.change(screen.getByLabelText('Manager PIN'), { target: { value: '1234' } })
  fireEvent.click(screen.getByRole('button', { name: 'Approve void' }))
  await waitFor(() => expect(onComplete).toHaveBeenCalledOnce())
  expect(post).toHaveBeenNthCalledWith(2, '/approvals', { action: 'void_sale', void: { sale: 7, reason: 'Wrong item scanned' }, pin: '1234', approver: 2 })
  expect(post).toHaveBeenNthCalledWith(3, '/sales/7/void', { reason: 'Wrong item scanned', approval: 'void-token' })
})

it('shows conflict details verbatim and keeps the reason for correction', async () => {
  vi.spyOn(api, 'post').mockRejectedValue(httpError(409, { detail: 'Open the register before voiding a sale.' }))
  prompt()
  confirm()
  expect(await screen.findByText('Open the register before voiding a sale.')).toBeDefined()
  expect((screen.getByLabelText('Reason (required)') as HTMLTextAreaElement).value).toBe('  Wrong item scanned  ')
})

it('asks for a fresh PIN when a void approval is refused and keeps the exact reason', async () => {
  vi.spyOn(api, 'get').mockResolvedValue({ data: [{ id: 2, username: 'manager', actions: ['void_sale'] }] })
  const post = vi.spyOn(api, 'post')
    .mockRejectedValueOnce(httpError(403, { code: 'approval_required', detail: 'Manager approval required.', approvals: [needed] }))
    .mockResolvedValueOnce({ data: { token: 'expired-token' } })
    .mockRejectedValueOnce(httpError(403, { code: 'approval_invalid', detail: 'Approval expired. Ask a manager to approve again.', approvals: [needed] }))
    .mockResolvedValueOnce({ data: { token: 'fresh-token' } })
    .mockResolvedValueOnce({ data: { ...sale, status: 'voided' } })
  const { onComplete } = prompt(true)
  confirm(true)
  await screen.findByRole('option', { name: 'manager' })
  fireEvent.change(screen.getByLabelText('Approver'), { target: { value: '2' } })
  fireEvent.change(screen.getByLabelText('Manager PIN'), { target: { value: '1234' } })
  fireEvent.click(screen.getByRole('button', { name: 'Approve void' }))
  expect(await screen.findByText('Approval expired. Ask a manager to approve again.')).toBeDefined()
  expect((screen.getByLabelText('Manager PIN') as HTMLInputElement).value).toBe('')
  fireEvent.change(screen.getByLabelText('Approver'), { target: { value: '2' } })
  fireEvent.change(screen.getByLabelText('Manager PIN'), { target: { value: '1234' } })
  fireEvent.click(screen.getByRole('button', { name: 'Approve void' }))
  await waitFor(() => expect(onComplete).toHaveBeenCalledOnce())
  expect(post).toHaveBeenLastCalledWith('/sales/7/void', { reason: 'Wrong item scanned', approval: 'fresh-token' })
})

it('blocks cancellation and duplicate submits while the void request is pending', async () => {
  let complete!: (value: { data: Schemas['Sale'] }) => void
  const post = vi.spyOn(api, 'post').mockImplementation(() => new Promise((resolve) => { complete = resolve }))
  const { onCancel, onComplete } = prompt()
  confirm()
  await waitFor(() => expect(post).toHaveBeenCalledOnce())
  fireEvent(screen.getByRole('dialog'), new Event('cancel', { cancelable: true }))
  expect(onCancel).not.toHaveBeenCalled()
  fireEvent.submit(screen.getByRole('dialog').querySelector('form')!)
  expect(post).toHaveBeenCalledOnce()
  complete({ data: sale })
  await waitFor(() => expect(onComplete).toHaveBeenCalledOnce())
})

it('keeps the PIN prompt busy until the approved void finishes', async () => {
  vi.spyOn(api, 'get').mockResolvedValue({ data: [{ id: 2, username: 'manager', actions: ['void_sale'] }] })
  let complete!: (value: { data: Schemas['Sale'] }) => void
  const post = vi.spyOn(api, 'post')
    .mockRejectedValueOnce(httpError(403, { code: 'approval_required', detail: 'Manager approval required.', approvals: [needed] }))
    .mockResolvedValueOnce({ data: { token: 'void-token' } })
    .mockImplementationOnce(() => new Promise((resolve) => { complete = resolve }))
  const { onComplete } = prompt(true)
  confirm(true)
  await screen.findByRole('option', { name: 'manager' })
  fireEvent.change(screen.getByLabelText('Approver'), { target: { value: '2' } })
  fireEvent.change(screen.getByLabelText('Manager PIN'), { target: { value: '1234' } })
  fireEvent.click(screen.getByRole('button', { name: 'Approve void' }))
  await waitFor(() => expect(post).toHaveBeenCalledTimes(3))
  expect(screen.getByRole('button', { name: 'Approving...' }).hasAttribute('disabled')).toBe(true)
  expect(screen.getByRole('button', { name: 'Cancel' }).hasAttribute('disabled')).toBe(true)
  complete({ data: sale })
  await waitFor(() => expect(onComplete).toHaveBeenCalledOnce())
})
