import { createRef } from 'react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { AxiosError, type AxiosResponse } from 'axios'
import { afterEach, beforeAll, beforeEach, expect, it, vi } from 'vitest'
import { api, type Schemas } from '../../lib/api'
import { HeldSales } from './HeldSales'
import { heldFixture, heldProduct, resumedFixture } from './held.fixture'
import { prepareCheckout } from './pendingCheckout'
import type { CartLine } from './cart'
import { cartLines } from './cart'
import { quoteQuery } from './api'

const cashier: Schemas['SessionUser'] = { id: 2, username: 'cashier', permissions: [], role: 'cashier', has_pin: false }
const cart: CartLine[] = [{ product: 1, qty: '2', snapshot: heldProduct }]

beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function () { this.setAttribute('open', '') }
  HTMLDialogElement.prototype.close = function () { this.removeAttribute('open') }
})

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'] })
  vi.setSystemTime(new Date('2026-12-10T08:00:00Z'))
  vi.spyOn(api, 'get').mockImplementation(async (url) => ({ data: url === '/held-carts' ? [heldFixture] : [heldProduct] }))
})

afterEach(() => { cleanup(); vi.useRealTimers(); vi.restoreAllMocks(); sessionStorage.clear() })

function show(overrides: Partial<Parameters<typeof HeldSales>[0]> = {}) {
  const callbacks = { onBusy: vi.fn(), onHeld: vi.fn(), onResumed: vi.fn(), onNotice: vi.fn(), focusSearch: vi.fn() }
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })
  const props = { cart: [], saleDiscount: null, priceTier: 'retail' as const, user: cashier, session: 1, blocked: false,
    holdRef: createRef<HTMLButtonElement>(), ...callbacks, ...overrides }
  render(<QueryClientProvider client={client}><HeldSales {...props} /></QueryClientProvider>)
  return { ...callbacks, props, client }
}

function conflict(detail: string, status = 409) {
  return new AxiosError('Conflict', undefined, undefined, undefined, { status, data: { detail } } as AxiosResponse)
}

async function openList() {
  fireEvent.click(screen.getByRole('button', { name: /^Held sales/ }))
  return screen.findByRole('button', { name: 'Resume held sale 7' })
}

it('disables holding an empty cart and does not fetch until the list is opened', () => {
  show()
  expect(screen.getByRole('button', { name: 'Hold sale (F8)' }).hasAttribute('disabled')).toBe(true)
  expect(api.get).not.toHaveBeenCalled()
})

it('holds only products and quantities, locks mutations and clears only after success', async () => {
  let finish!: (value: { data: Schemas['HeldCart'] }) => void
  const post = vi.spyOn(api, 'post').mockImplementation(() => new Promise((resolve) => { finish = resolve }))
  const callbacks = show({ cart })
  const button = screen.getByRole('button', { name: 'Hold sale (F8)' })
  fireEvent.click(button)
  fireEvent.click(button)
  expect(post).toHaveBeenCalledTimes(1)
  expect(post).toHaveBeenCalledWith('/held-carts', { lines: [{ product: 1, qty: '2' }], price_tier: 'retail' })
  expect(callbacks.onHeld).not.toHaveBeenCalled()
  expect(callbacks.onBusy).toHaveBeenCalledWith(true)
  finish({ data: heldFixture })
  await waitFor(() => expect(callbacks.onHeld).toHaveBeenCalledWith(heldFixture))
  expect(callbacks.onBusy).toHaveBeenLastCalledWith(false)
})

it('asks before dropping adjustments, cancellation makes no request and restores focus', async () => {
  const post = vi.spyOn(api, 'post').mockResolvedValue({ data: heldFixture })
  show({ cart: [{ ...cart[0], price_override: { unit_price: '1000.00', reason: 'Match price', approval: '' } }],
    saleDiscount: { kind: 'percent', value: '5', reason: 'Promotion', approval: '' } })
  const hold = screen.getByRole('button', { name: 'Hold sale (F8)' })
  fireEvent.click(hold)
  const dialog = screen.getByRole('dialog', { name: 'Hold without adjustments?' })
  expect(within(dialog).getByText(/Only products and quantities/)).toBeDefined()
  const close = vi.spyOn(HTMLDialogElement.prototype, 'close')
  const focus = vi.spyOn(hold, 'focus')
  fireEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }))
  expect(document.activeElement).toBe(hold)
  expect(focus.mock.invocationCallOrder[0]).toBeGreaterThan(close.mock.invocationCallOrder[0])
  expect(post).not.toHaveBeenCalled()
  fireEvent.click(hold)
  fireEvent.click(screen.getByRole('button', { name: 'Hold without adjustments' }))
  await waitFor(() => expect(post).toHaveBeenCalledWith('/held-carts', { lines: [{ product: 1, qty: '2' }], price_tier: 'retail' }))
})

it('keeps the cart on hold errors and displays server detail', async () => {
  vi.spyOn(api, 'post').mockRejectedValue(conflict('No tax rate is set for standard. Ask the owner to set it.'))
  const callbacks = show({ cart })
  fireEvent.click(screen.getByRole('button', { name: 'Hold sale (F8)' }))
  expect(await screen.findByRole('alert')).toHaveProperty('textContent', 'No tax rate is set for standard. Ask the owner to set it.')
  expect(callbacks.onHeld).not.toHaveBeenCalled()
  expect(callbacks.onBusy).toHaveBeenLastCalledWith(false)
})

it('holds the active wholesale tier and caches a resumed quote under that tier', async () => {
  const resumed = { ...resumedFixture, quote: { ...resumedFixture.quote, price_tier: 'wholesale' as const } }
  const post = vi.spyOn(api, 'post').mockImplementation(async (url) => ({ data: url === '/held-carts' ? { ...heldFixture, price_tier: 'wholesale' } : resumed }))
  const callbacks = show({ cart, priceTier: 'wholesale' })
  fireEvent.click(screen.getByRole('button', { name: 'Hold sale (F8)' }))
  await waitFor(() => expect(callbacks.onHeld).toHaveBeenCalled())
  expect(post).toHaveBeenCalledWith('/held-carts', { lines: [{ product: 1, qty: '2' }], price_tier: 'wholesale' })
  cleanup()
  const empty = show({ priceTier: 'retail' })
  empty.client.setQueryDefaults(['cart', 'quote'], { gcTime: Infinity })
  fireEvent.click(await openList())
  await waitFor(() => expect(empty.onResumed).toHaveBeenCalled())
  expect(empty.client.getQueryData(quoteQuery(cartLines(cart), null, 'wholesale').queryKey)).toEqual(resumed.quote)
  expect(empty.client.getQueryData(quoteQuery(cartLines(cart), null, 'retail').queryKey)).toBeUndefined()
})

it('shows EAT time, cashier, line count and held total, including earlier days', async () => {
  show()
  await openList()
  expect(screen.getByText('09/12/2026 01:30 EAT')).toBeDefined()
  expect(screen.getByText('cashier')).toBeDefined()
  expect(screen.getByText('1 item')).toBeDefined()
  expect(screen.getByText('TZS 2,300')).toBeDefined()
  expect(screen.getByText('Earlier day')).toBeDefined()
  expect(screen.queryByRole('button', { name: 'Delete held sale 7' })).toBeNull()
})

it('does not expose another cashier cart without resume_held', async () => {
  vi.mocked(api.get).mockResolvedValue({ data: [{ ...heldFixture, user: 99 }] })
  show()
  fireEvent.click(screen.getByRole('button', { name: /^Held sales/ }))
  expect(await screen.findByText('No held sales')).toBeDefined()
  expect(screen.queryByRole('button', { name: /Resume held sale/ })).toBeNull()
})

it('allows resume_held users to see other cashiers and resumes with current quote', async () => {
  vi.mocked(api.get).mockImplementation(async (url) => ({ data: url === '/held-carts' ? [{ ...heldFixture, user: 99 }] : [heldProduct] }))
  const post = vi.spyOn(api, 'post').mockResolvedValue({ data: resumedFixture })
  const callbacks = show({ user: { ...cashier, permissions: ['resume_held'] } })
  fireEvent.click(await openList())
  await waitFor(() => expect(callbacks.onResumed).toHaveBeenCalledWith([{ ...cart[0], snapshot: { ...heldProduct, wholesale_price: undefined } }], resumedFixture))
  expect(post).toHaveBeenCalledWith('/held-carts/7/resume')
  expect(screen.getByRole('button', { name: /^Held sales/ }).getAttribute('aria-expanded')).toBe('false')
})

it('never replaces an occupied cart and explains the safe alternative', async () => {
  const post = vi.spyOn(api, 'post')
  show({ cart })
  const resume = await openList()
  expect(resume.hasAttribute('disabled')).toBe(true)
  expect(screen.getByText(/Finish or hold the current sale/)).toBeDefined()
  fireEvent.click(resume)
  expect(post).not.toHaveBeenCalled()
})

it('blocks hold and resume during a pending checkout, including a stored attempt', async () => {
  const post = vi.spyOn(api, 'post')
  prepareCheckout(1, [{ product: 1, qty: '2' }], [{ method: 'cash', tendered: '2800', reference: '' }], '2800')
  show({ cart })
  fireEvent.click(screen.getByRole('button', { name: 'Hold sale (F8)' }))
  fireEvent.click(await openList())
  expect(post).not.toHaveBeenCalled()
  expect(sessionStorage.getItem('pos.checkout')).not.toBeNull()
})

it('does not consume a held sale when a stored checkout appears while the list is open', async () => {
  const post = vi.spyOn(api, 'post')
  show()
  const resume = await openList()
  prepareCheckout(1, [{ product: 1, qty: '2' }], [{ method: 'cash', tendered: '2800', reference: '' }], '2800')
  fireEvent.click(resume)
  expect(post).not.toHaveBeenCalled()
  expect(sessionStorage.getItem('pos.checkout')).not.toBeNull()
})

it('disables both actions while checkout recovery is active', async () => {
  show({ blocked: true, cart })
  expect(screen.getByRole('button', { name: 'Hold sale (F8)' }).hasAttribute('disabled')).toBe(true)
  expect((await openList()).hasAttribute('disabled')).toBe(true)
  expect(screen.getByText('Finish the pending checkout before resuming a held sale.')).toBeDefined()
})

it.each([
  ['This held cart has already been resumed.', 409],
  ['Open the register before resuming a held cart.', 409],
  ['No tax rate is set for standard. Ask the owner to set it.', 409],
  ['No such held cart.', 404],
])('shows resume refusal: %s', async (detail, status) => {
  vi.spyOn(api, 'post').mockRejectedValue(conflict(detail, status))
  const callbacks = show()
  fireEvent.click(await openList())
  expect(await screen.findByRole('alert')).toHaveProperty('textContent', detail)
  expect(callbacks.onResumed).not.toHaveBeenCalled()
})

it('lists each dropped line and its reason, even if all items are dropped', async () => {
  const resumed = { ...resumedFixture, quote: { ...resumedFixture.quote, lines: [] },
    dropped: [{ product: 1, sku: 'MILK', name: 'Fresh milk', qty: '2.000', reason: 'Fresh milk is no longer sold.' }] }
  vi.spyOn(api, 'post').mockResolvedValue({ data: resumed })
  const callbacks = show()
  fireEvent.click(await openList())
  expect(await screen.findByRole('heading', { name: 'Items not restored' })).toBeDefined()
  expect(screen.getByText(/quantity 2.*Fresh milk is no longer sold/)).toBeDefined()
  expect(callbacks.onResumed).toHaveBeenCalledWith([], resumed)
})

it('gates earlier-day deletion by approve and requires confirmation', async () => {
  const remove = vi.spyOn(api, 'delete').mockResolvedValue({ status: 204 })
  const callbacks = show({ user: { ...cashier, permissions: ['approve'] } })
  await openList()
  fireEvent.click(screen.getByRole('button', { name: 'Delete held sale 7' }))
  let dialog = screen.getByRole('dialog', { name: 'Delete held sale #7?' })
  fireEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }))
  expect(remove).not.toHaveBeenCalled()
  fireEvent.click(screen.getByRole('button', { name: 'Delete held sale 7' }))
  dialog = screen.getByRole('dialog', { name: 'Delete held sale #7?' })
  fireEvent.click(within(dialog).getByRole('button', { name: 'Delete held sale' }))
  await waitFor(() => expect(remove).toHaveBeenCalledWith('/held-carts/7'))
  expect(callbacks.onNotice).toHaveBeenCalledWith('Held sale #7 deleted.')
})

it('never offers deletion for a cart held today in EAT', async () => {
  vi.mocked(api.get).mockResolvedValue({ data: [{ ...heldFixture, created_at: new Date().toISOString() }] })
  show({ user: { ...cashier, permissions: ['approve'] } })
  await openList()
  expect(screen.queryByRole('button', { name: 'Delete held sale 7' })).toBeNull()
})

it('shows delete conflicts without claiming the cart was removed', async () => {
  vi.spyOn(api, 'delete').mockRejectedValue(conflict('This held cart has already been resumed.'))
  const callbacks = show({ user: { ...cashier, permissions: ['approve'] } })
  await openList()
  fireEvent.click(screen.getByRole('button', { name: 'Delete held sale 7' }))
  fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Delete held sale' }))
  expect(await screen.findByRole('alert')).toHaveProperty('textContent', 'This held cart has already been resumed.')
  expect(callbacks.onNotice).not.toHaveBeenCalled()
})

it('recovers list loading errors with an explicit retry', async () => {
  vi.mocked(api.get).mockRejectedValue(conflict('Temporarily unavailable', 503))
  show()
  fireEvent.click(screen.getByRole('button', { name: /^Held sales/ }))
  expect(await screen.findByRole('alert')).toHaveProperty('textContent', 'Temporarily unavailable Retry held sales')
  vi.mocked(api.get).mockResolvedValue({ data: [] })
  fireEvent.click(screen.getByRole('button', { name: 'Retry held sales' }))
  expect(await screen.findByText('No held sales')).toBeDefined()
})
