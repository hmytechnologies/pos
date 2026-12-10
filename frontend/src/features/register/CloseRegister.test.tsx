import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { ToastProvider } from '../../components/Toast'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { AxiosError, AxiosHeaders } from 'axios'
import { afterEach, beforeAll, expect, it, vi } from 'vitest'
import { api, type Schemas } from '../../lib/api'
import { CloseRegister } from './CloseRegister'
import { closedFixture, reportFixture, sessionFixture } from './register.fixture'

const needed: Schemas['NeededApproval'] = { action: 'register_variance', line: null, product: null, qty: null, sale_total: null, price_tier: null }
const httpError = (status: number, data: unknown) => new AxiosError('Request failed', 'ERR', undefined, undefined, {
  status, statusText: '', data, headers: {}, config: { headers: new AxiosHeaders() },
})
beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function () { this.setAttribute('open', '') }
  HTMLDialogElement.prototype.close = function () { this.removeAttribute('open') }
})
afterEach(() => { cleanup(); vi.restoreAllMocks() })

function prompt(variance = '-500.00', needsNote = false, needsApproval = false) {
  const get = vi.spyOn(api, 'get').mockImplementation(async (url, config) => {
    const params = config?.params
    const countedCash = params && typeof params === 'object' && 'counted_cash' in params ? params.counted_cash : undefined
    return { data: url === '/approvers' ? [{ id: 3, username: 'manager', actions: ['register_variance'] }]
      : countedCash === undefined ? reportFixture : { ...reportFixture, counted_cash: countedCash, variance, needs_note: needsNote, needs_approval: needsApproval } }
  })
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 }, mutations: { retry: false } } })
  const onClosed = vi.fn()
  render(<QueryClientProvider client={client}><ToastProvider><CloseRegister session={sessionFixture} onClosed={onClosed} /></ToastProvider></QueryClientProvider>)
  return { get, client, onClosed }
}

async function count(value = '159500') {
  await screen.findByText('TZS 160,000')
  const input = screen.getByLabelText('Counted cash (TZS)')
  fireEvent.change(input, { target: { value } })
  fireEvent.blur(input)
  await screen.findByLabelText('Cash reconciliation')
}

it('shows the server variance, closes and invalidates register, tills and sales', async () => {
  const post = vi.spyOn(api, 'post').mockResolvedValue({ data: closedFixture })
  const { get, client, onClosed } = prompt('-321.00')
  const invalidate = vi.spyOn(client, 'invalidateQueries')
  await count()
  expect(screen.getByText('Variance · Short')).toBeDefined()
  expect(screen.getByText('TZS -321')).toBeDefined()
  expect(screen.queryByLabelText('Variance note (required)')).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Close register' }))
  await waitFor(() => expect(onClosed).toHaveBeenCalledWith(closedFixture))
  expect(post).toHaveBeenCalledWith('/register-sessions/7/close', { counted_cash: '159500', note: '', approval: '' })
  expect(get).toHaveBeenCalledWith('/register-sessions/7/x-report', expect.objectContaining({ params: { counted_cash: '159500' } }))
  for (const queryKey of [['register-session'], ['registers'], ['sales']]) expect(invalidate).toHaveBeenCalledWith({ queryKey })
})

it('requires a note only when the server says so and keeps it within 500 characters', async () => {
  const post = vi.spyOn(api, 'post').mockResolvedValue({ data: closedFixture })
  prompt('-2000.00', true)
  await count('158000')
  expect(screen.getByText(/A note is required/)).toBeDefined()
  fireEvent.click(screen.getByRole('button', { name: 'Close register' }))
  expect(await screen.findByText('Explain why the cash is over or short.', { selector: 'span' })).toBeDefined()
  expect(post).not.toHaveBeenCalled()
  expect(screen.getByLabelText(/Variance note/).getAttribute('maxlength')).toBe('500')
  fireEvent.change(screen.getByLabelText(/Variance note/), { target: { value: '  Counted twice. Cash is short.  ' } })
  fireEvent.click(screen.getByRole('button', { name: 'Close register' }))
  await waitFor(() => expect(post).toHaveBeenCalledWith('/register-sessions/7/close', { counted_cash: '158000', note: 'Counted twice. Cash is short.', approval: '' }))
})

it('does not require a note at the threshold when the server says it is not needed', async () => {
  vi.spyOn(api, 'post').mockResolvedValue({ data: closedFixture })
  const { onClosed } = prompt('-1000.00', false)
  await count('159000')
  expect(screen.queryByLabelText(/Variance note/)).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Close register' }))
  await waitFor(() => expect(onClosed).toHaveBeenCalledOnce())
})

it('reuses ManagerApproval after a 403 and resends the same count and note with the token', async () => {
  const post = vi.spyOn(api, 'post')
    .mockRejectedValueOnce(httpError(403, { code: 'approval_required', detail: 'Manager approval required for this variance.', approvals: [needed] }))
    .mockResolvedValueOnce({ data: { token: 'variance-token' } })
    .mockResolvedValueOnce({ data: closedFixture })
  const { onClosed } = prompt('-2000.00', true, true)
  await count('158000')
  fireEvent.change(screen.getByLabelText(/Variance note/), { target: { value: 'Counted twice; cash short.' } })
  fireEvent.click(screen.getByRole('button', { name: 'Close register' }))
  await screen.findByRole('option', { name: 'manager' })
  fireEvent.change(screen.getByLabelText('Approver'), { target: { value: '3' } })
  fireEvent.change(screen.getByLabelText('Manager PIN'), { target: { value: '1234' } })
  fireEvent.click(screen.getByRole('button', { name: 'Approve and close register' }))
  await waitFor(() => expect(onClosed).toHaveBeenCalledOnce())
  expect(post).toHaveBeenNthCalledWith(2, '/approvals', { action: 'register_variance', variance: { session: 7, counted_cash: '158000', note: 'Counted twice; cash short.' }, pin: '1234', approver: 3 })
  expect(post).toHaveBeenNthCalledWith(3, '/register-sessions/7/close', { counted_cash: '158000', note: 'Counted twice; cash short.', approval: 'variance-token' })
})

it('shows a stale approval message and asks for a fresh PIN instead of dropping the count', async () => {
  const post = vi.spyOn(api, 'post')
    .mockRejectedValueOnce(httpError(403, { code: 'approval_required', detail: 'Approval needed.', approvals: [needed] }))
    .mockResolvedValueOnce({ data: { token: 'stale-token' } })
    .mockRejectedValueOnce(httpError(403, { code: 'approval_invalid', detail: 'Expected cash changed. Ask for approval again.', approvals: [needed] }))
  prompt('-2000.00', true, true)
  await count('158000')
  fireEvent.change(screen.getByLabelText(/Variance note/), { target: { value: 'Cash short.' } })
  fireEvent.click(screen.getByRole('button', { name: 'Close register' }))
  await screen.findByRole('option', { name: 'manager' })
  fireEvent.change(screen.getByLabelText('Approver'), { target: { value: '3' } })
  fireEvent.change(screen.getByLabelText('Manager PIN'), { target: { value: '1234' } })
  fireEvent.click(screen.getByRole('button', { name: 'Approve and close register' }))
  expect(await screen.findByText('Expected cash changed. Ask for approval again.')).toBeDefined()
  expect(post).toHaveBeenCalledTimes(3)
  expect((screen.getByLabelText('Manager PIN') as HTMLInputElement).value).toBe('')
  fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
  expect((screen.getByLabelText('Counted cash (TZS)') as HTMLInputElement).value).toBe('158000')
})

it('shows server field errors inline and an already-closed conflict verbatim', async () => {
  const post = vi.spyOn(api, 'post').mockRejectedValueOnce(httpError(400, { counted_cash: ['Count rejected by server.'] }))
    .mockRejectedValueOnce(httpError(409, { detail: 'This session is already closed.' }))
  prompt()
  await count()
  fireEvent.click(screen.getByRole('button', { name: 'Close register' }))
  expect(await screen.findByText('Count rejected by server.')).toBeDefined()
  fireEvent.click(screen.getByRole('button', { name: 'Close register' }))
  expect(await screen.findByText('This session is already closed.')).toBeDefined()
  expect(post).toHaveBeenCalledTimes(2)
})

it('rejects malformed counts and does not close if the count check fails', async () => {
  const post = vi.spyOn(api, 'post')
  const { get } = prompt()
  await screen.findByText('TZS 160,000')
  fireEvent.change(screen.getByLabelText('Counted cash (TZS)'), { target: { value: '1e3' } })
  fireEvent.click(screen.getByRole('button', { name: 'Close register' }))
  expect(await screen.findByText(/Enter a non-negative amount/)).toBeDefined()
  expect(post).not.toHaveBeenCalled()
  get.mockRejectedValueOnce(httpError(409, { detail: 'Register closed on another device.' }))
  fireEvent.change(screen.getByLabelText(/^Counted cash \(TZS\)/), { target: { value: '0' } })
  fireEvent.click(screen.getByRole('button', { name: 'Close register' }))
  expect(await screen.findByText('Register closed on another device.')).toBeDefined()
  expect(post).not.toHaveBeenCalled()
})
