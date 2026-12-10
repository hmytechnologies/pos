import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { AxiosError, AxiosHeaders } from 'axios'
import { afterEach, beforeAll, expect, it, vi } from 'vitest'
import { api, type Schemas } from '../../lib/api'
import { approvalPayload, approvalProblem, retryAt } from './approvals'
import { ManagerApproval } from './ManagerApproval'

const needed: Schemas['NeededApproval'] = { action: 'discount_above_limit', line: 0, product: 7, qty: '2.500', sale_total: null, price_tier: null }
const discount: Schemas['DiscountIn'] = { kind: 'percent', value: '10', reason: 'Damaged packaging', approval: 'old-token' }
const lines: Schemas['CartLineIn'][] = [{ product: 7, qty: '2.500', discount }]
const problem: Schemas['ApprovalProblem'] = { code: 'approval_required', detail: 'Manager approval needed: discount above limit', approvals: [needed] }

it('binds stock approval to exactly one count or delta, its original expected qty, reason and note', () => {
  const stockNeeded = { ...needed, action: 'stock_adjust' as const }
  const counted: Schemas['AdjustmentSpec'] = { product: 7, counted_qty: '8.000', expected_qty: '10.000', reason: 'count_correction', note: '' }
  const delta: Schemas['AdjustmentSpec'] = { product: 7, delta: '-2.500', reason: 'damage', note: 'Broken packaging.' }
  for (const spec of [counted, delta]) {
    expect(approvalPayload(stockNeeded, [], null, undefined, undefined, spec)).toEqual({ action: 'stock_adjust', adjustment: spec })
  }
  expect(() => approvalPayload(stockNeeded, [])).toThrow(/adjustment changed/)
  for (const invalid of [
    { ...counted, expected_qty: undefined }, { ...counted, delta: '-1' }, { ...counted, counted_qty: '-1' },
    { ...counted, product: 0 }, { ...counted, note: 'x'.repeat(201) }, { ...counted, counted_qty: '1e3' },
    { ...delta, expected_qty: '10' }, { ...delta, delta: '1' }, { ...delta, delta: undefined },
  ]) expect(() => approvalPayload(stockNeeded, [], null, undefined, undefined, invalid)).toThrow(/adjustment changed/)
})

it('binds register variance approval to the exact session, count and note', () => {
  const varianceSpec: Schemas['VarianceSpec'] = { session: 7, counted_cash: '159500.00', note: 'Counted twice; short cash.' }
  const varianceNeeded = { ...needed, action: 'register_variance' as const }
  expect(approvalPayload(varianceNeeded, [], null, undefined, varianceSpec)).toEqual({ action: 'register_variance', variance: varianceSpec })
  expect(() => approvalPayload(varianceNeeded, [])).toThrow(/count changed/)
  for (const invalid of [{ ...varianceSpec, session: 0 }, { ...varianceSpec, counted_cash: '-1' }, { ...varianceSpec, counted_cash: '1e3' },
    { ...varianceSpec, note: ' ' }, { ...varianceSpec, note: 'x'.repeat(501) }]) {
    expect(() => approvalPayload(varianceNeeded, [], null, undefined, invalid)).toThrow(/count changed/)
  }
})
const httpError = (status: number, data: unknown, headers = {}) => new AxiosError('Request failed', 'ERR', undefined, undefined, {
  status, statusText: '', data, headers, config: { headers: new AxiosHeaders() },
})

it('binds void approval to the exact sale and reason without cart fields', () => {
  const voidSpec = { sale: 21, reason: 'Wrong item scanned' }
  expect(approvalPayload({ ...needed, action: 'void_sale' }, [], null, voidSpec)).toEqual({ action: 'void_sale', void: voidSpec })
  expect(() => approvalPayload({ ...needed, action: 'void_sale' }, [])).toThrow(/sale changed/)
})

beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function () { this.setAttribute('open', '') }
  HTMLDialogElement.prototype.close = function () { this.removeAttribute('open') }
})
afterEach(() => { cleanup(); vi.restoreAllMocks() })

function prompt() {
  vi.spyOn(api, 'get').mockResolvedValue({ data: [
    { id: 2, username: 'discount-manager', actions: ['discount_above_limit'] },
    { id: 3, username: 'price-manager', actions: ['price_override'] },
  ] })
  const onApproved = vi.fn()
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })
  render(<QueryClientProvider client={client}><ManagerApproval problem={problem} needed={needed} lines={lines}
    name="Fresh milk" progress="Approve this change to continue." onApproved={onApproved} onCancel={vi.fn()} onInvalid={vi.fn()} /></QueryClientProvider>)
  return onApproved
}

async function enterPin() {
  await screen.findByRole('option', { name: 'discount-manager' })
  fireEvent.change(screen.getByLabelText('Approver'), { target: { value: '2' } })
  fireEvent.change(screen.getByLabelText('Manager PIN'), { target: { value: '1234' } })
  fireEvent.submit(screen.getByRole('button', { name: 'Approve change' }).closest('form')!)
}

it('only offers approvers allowed for the needed action and sends the exact discount values', async () => {
  const post = vi.spyOn(api, 'post').mockResolvedValue({ data: { token: 'new-token' } })
  const approved = prompt()
  expect(screen.getByText(problem.detail)).toBeDefined()
  await enterPin()
  expect(screen.queryByRole('option', { name: 'price-manager' })).toBeNull()
  await waitFor(() => expect(approved).toHaveBeenCalledWith('new-token'))
  expect(post).toHaveBeenCalledWith('/approvals', { pin: '1234', approver: 2, action: 'discount_above_limit', product: 7, qty: '2.500', price_tier: null,
    discount: { kind: 'percent', value: '10', reason: 'Damaged packaging' } })
  expect((screen.getByLabelText('Manager PIN') as HTMLInputElement).value).toBe('')
  expect(screen.getByLabelText('Manager PIN').getAttribute('type')).toBe('password')
  expect(screen.getByLabelText('Manager PIN').getAttribute('autocomplete')).toBe('off')
})

it('forwards the exact server tier for discount and price approvals, including a null sale tier', () => {
  for (const price_tier of ['retail', 'wholesale', null] as const) {
    expect(approvalPayload({ ...needed, price_tier }, lines).price_tier).toBe(price_tier)
    expect(approvalPayload({ ...needed, price_tier, action: 'price_override' }, [{
      ...lines[0], price_override: { unit_price: '1000', reason: 'Match price', approval: '' },
    }]).price_tier).toBe(price_tier)
    expect(approvalPayload({ ...needed, price_tier, line: null }, [], lines[0].discount).price_tier).toBe(price_tier)
  }
})

it('shows a wrong PIN verbatim and allows retry, then shows the Retry-After lockout deadline', async () => {
  const post = vi.spyOn(api, 'post')
    .mockRejectedValueOnce(httpError(403, { detail: 'Incorrect PIN.' }))
    .mockRejectedValueOnce(httpError(429, { detail: 'PIN locked for 15 minutes.' }, { 'retry-after': '900' }))
  prompt()
  await enterPin()
  expect(await screen.findByText('Incorrect PIN.')).toBeDefined()
  expect(screen.getByRole('button', { name: 'Approve change' }).hasAttribute('disabled')).toBe(false)
  await enterPin()
  expect(await screen.findByText('PIN locked for 15 minutes.')).toBeDefined()
  expect(screen.getByRole('status').textContent).toMatch(/Try again after.*\(EAT\)/)
  expect(screen.getByLabelText('Manager PIN').hasAttribute('disabled')).toBe(true)
  expect(screen.getByRole('button', { name: 'Approve change' }).hasAttribute('disabled')).toBe(true)
  expect(post).toHaveBeenCalledTimes(2)
})

it('builds sale and override approvals without leaking existing tokens', () => {
  expect(approvalPayload({ ...needed, line: null, product: null, qty: null, sale_total: '50000.00' }, lines, discount)).toEqual({
    action: 'discount_above_limit', price_tier: null, sale_total: '50000.00', discount: { kind: 'percent', value: '10', reason: 'Damaged packaging' },
  })
  expect(approvalPayload({ ...needed, action: 'price_override' }, [{ ...lines[0], price_override: { unit_price: '9000.00', reason: 'Match price', approval: 'old' } }])).toEqual({
    action: 'price_override', price_tier: null, product: 7, qty: '2.500', price_override: { unit_price: '9000.00', reason: 'Match price' },
  })
  expect(() => approvalPayload(needed, [])).toThrow(/changed/)
  expect(approvalProblem(httpError(403, problem))).toEqual(problem)
  expect(approvalProblem(httpError(403, { detail: 'Forbidden.' }))).toBeNull()
  expect(retryAt(httpError(429, {}, { 'retry-after': 'Wed, 09 Dec 2026 14:00:00 GMT' }))).toBe(Date.parse('2026-12-09T14:00:00Z'))
})
