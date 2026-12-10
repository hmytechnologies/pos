import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { ToastProvider } from '../../components/Toast'
import type { ReactNode } from 'react'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeAll, beforeEach, expect, it, vi } from 'vitest'
import { AxiosError, type AxiosResponse } from 'axios'
import { api, type Schemas } from '../../lib/api'
import { PointOfSale, QuoteTotals } from './PointOfSale'
import { prepareCheckout } from './pendingCheckout'
import { receiptFixture } from '../receipts/receipt.fixture'
import { heldFixture, resumedFixture } from './held.fixture'

vi.mock('@tanstack/react-router', () => ({
  Link: ({ children, to, className }: { children: ReactNode; to: string; className?: string }) => <a href={to} className={className}>{children}</a>,
}))

const product: Schemas['ProductSearchResult'] = {
  id: 1, name: 'Fresh milk', sku: 'MILK', unit_code: 'piece', allows_fraction: false,
  retail_price: '1150.00', wholesale_price: null, stock_qty: '20.000', barcodes: ['12345678'], tax_category: 'standard', low_stock: false, image: null,
}
const session: Schemas['RegisterSession'] = {
  id: 1, register: 1, register_code: 'TILL1', register_name: 'Till 1', cashier: 2,
  cashier_username: 'cashier', opening_float: '50000.00', status: 'open', opened_at: '2026-12-08T08:00:00Z', closed_at: null,
  expected_cash: null, counted_cash: null, variance: null, close_note: '', variance_approver_username: null,
}
const quote: Schemas['Quote'] = { price_tier: 'retail',
  lines: [{ product: 1, name: 'Fresh milk', sku: 'MILK', unit_code: 'piece', allows_fraction: false,
    qty: '2.000', price_tier: 'retail', falls_back: false, list_price: '1150.00', unit_price: '1150.00', tax_category: 'standard',
    tax_rate: '15.0000', line_total: '2300.00', line_discount: '0.00', sale_discount_share: '0.00', net_total: '2300.00' }],
  subtotal: '2300.00', sale_discount: '0.00', discount_total: '0.00', vat_total: '300.00', total: '2300.00',
  vat: [{ tax_category: 'standard', rate: '15.0000', gross: '2300.00', vat: '300.00' }],
}
const sale: Schemas['Sale'] = {
  ...quote, lines: [], id: 1, number: 'ZNZ1-000001', status: 'completed', created_at: '2026-12-08T08:00:00Z',
  cashier: 2, cashier_username: 'cashier', register_session: 1, fiscal_status: 'not_configured', change_due: '2700.00',
  buyer_name: '', buyer_id_type: '', buyer_id_number: '', void: null,
  payments: [{ method: 'cash', tendered: '5000.00', amount: '2300.00', change_given: '2700.00', reference: '', manually_recorded: false, is_reversal: false }],
}

beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function () { this.setAttribute('open', '') }
  HTMLDialogElement.prototype.close = function () { this.removeAttribute('open') }
})

beforeEach(() => {
  vi.spyOn(window, 'print').mockImplementation(() => {})
  vi.spyOn(api, 'get').mockImplementation(async (url) => ({ data: url === '/categories' || url === '/products/search' ? [] : url.endsWith('/receipt') ? receiptFixture
    : url === '/store/payment-methods' ? [
      { id: 1, type: 'cash', name: 'Cash', is_active: true },
      { id: 2, type: 'mobile_money', name: 'Mobile money', is_active: true },
      { id: 3, type: 'card', name: 'Card', is_active: true },
      { id: 4, type: 'bank_transfer', name: 'Bank transfer', is_active: true },
    ] : url === '/held-carts' ? [] : product }))
})

afterEach(() => { cleanup(); sessionStorage.clear(); vi.restoreAllMocks() })

function renderPOS() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })
  return render(<QueryClientProvider client={client}><ToastProvider><PointOfSale session={session} user={{ id: 2, username: 'cashier', role: 'cashier', permissions: [], has_pin: false }} /></ToastProvider></QueryClientProvider>)
}

it('flags low stock on a card with how many are left', async () => {
  vi.mocked(api.get).mockImplementation(async (url) => ({ data: url === '/products/search'
    ? [{ ...product, stock_qty: '8.000', low_stock: true }, { ...product, id: 2, name: 'Eggs', stock_qty: '0.000', low_stock: true }] : [] }))
  renderPOS()
  expect(await screen.findByText('8 left')).toBeTruthy()
  expect(screen.getByRole('button', { name: /^Add Fresh milk.*Low stock, 8 left/ })).toBeTruthy()
  expect(screen.getByRole('button', { name: /^Add Eggs.*Out of stock/ })).toBeTruthy()
})

it('browses photos, filters by category and debounced text, and adds a card to the sale', async () => {
  const get = vi.mocked(api.get).mockImplementation(async (url, config) => ({ data: url === '/categories'
    ? [{ id: 3, name: 'Dairy' }, { id: 4, name: 'Groceries' }]
    : url === '/products/search' ? (config?.params as { category?: string } | undefined)?.category === '4' ? [] : [{ ...product, image: '/media/products/milk.jpg' }] : [] }))
  vi.spyOn(api, 'post').mockResolvedValue({ data: quote })
  renderPOS()
  const image = await screen.findByAltText('Fresh milk')
  expect(image.getAttribute('src')).toBe('/media/products/milk.jpg')
  expect(image.getAttribute('loading')).toBe('lazy')
  fireEvent.click(screen.getByRole('radio', { name: 'Groceries' }))
  await screen.findByText('No matching products')
  expect(get).toHaveBeenCalledWith('/products/search', expect.objectContaining({ params: { q: '', category: '4', limit: 100 } }))
  fireEvent.click(screen.getByRole('radio', { name: 'Dairy' }))
  const search = screen.getByLabelText('Scan or search products')
  fireEvent.change(search, { target: { value: 'milk' } })
  await waitFor(() => expect(get).toHaveBeenCalledWith('/products/search', expect.objectContaining({ params: { q: 'milk', category: '3', limit: 100 } })))
  expect(get.mock.calls.some(([url]) => url === '/products/by-barcode')).toBe(false)
  fireEvent.click(await screen.findByRole('button', { name: /^Add Fresh milk/ }))
  await screen.findByLabelText('Quantity for Fresh milk')
  expect((await screen.findByRole('button', { name: /Add Fresh milk.*1 in sale/ })).classList.contains('in-cart')).toBe(true)
  expect(document.activeElement).toBe(search)
})

it('uses a neutral placeholder for missing or broken photos and honestly reports zero stock', async () => {
  vi.mocked(api.get).mockImplementation(async (url) => ({ data: url === '/products/search'
    ? [product, { ...product, id: 2, name: 'Empty bottle', stock_qty: '0.000', image: '/media/broken.jpg' }] : [] }))
  renderPOS()
  expect(await screen.findByRole('img', { name: 'No photo for Fresh milk' })).toBeDefined()
  fireEvent.error(screen.getByAltText('Empty bottle'))
  expect(screen.getByRole('img', { name: 'No photo for Empty bottle' })).toBeDefined()
  expect(screen.getByText('Out of stock')).toBeDefined()
  expect(screen.getByRole('button', { name: /Add Empty bottle/ }).hasAttribute('disabled')).toBe(false)
})

it('hides unavailable category tabs without losing browsing', async () => {
  vi.mocked(api.get).mockImplementation(async (url) => {
    if (url === '/categories') throw new AxiosError('Forbidden', undefined, undefined, undefined, { status: 403 } as AxiosResponse)
    return { data: url === '/products/search' ? [product] : [] }
  })
  renderPOS()
  await screen.findByRole('button', { name: /^Add Fresh milk/ })
  expect(screen.queryByRole('group', { name: 'Filter products by category' })).toBeNull()
})

it('falls back to scanning and live text search on the current backend', async () => {
  vi.mocked(api.get).mockImplementation(async (url, config) => {
    if (url === '/categories' || (url === '/products/search' && !(config?.params as { q?: string } | undefined)?.q)) {
      throw new AxiosError('Unavailable', undefined, undefined, undefined, { status: 400 } as AxiosResponse)
    }
    return { data: url === '/products/search' ? [product] : product }
  })
  vi.spyOn(api, 'post').mockResolvedValue({ data: quote })
  renderPOS()
  await screen.findByText('Start with a scan')
  const search = screen.getByLabelText('Scan or search products')
  fireEvent.change(search, { target: { value: 'milk' } })
  await screen.findByRole('button', { name: /^Add Fresh milk/ })
  fireEvent.change(search, { target: { value: '12345678' } })
  fireEvent.submit(search.closest('form')!)
  await screen.findByLabelText('Quantity for Fresh milk')
})

it('keeps Enter barcode-first even in an active category', async () => {
  const get = vi.mocked(api.get).mockImplementation(async (url) => ({ data: url === '/categories'
    ? [{ id: 3, name: 'Dairy' }] : url === '/products/by-barcode' ? product : [] }))
  vi.spyOn(api, 'post').mockResolvedValue({ data: quote })
  renderPOS()
  fireEvent.click(await screen.findByRole('radio', { name: 'Dairy' }))
  const search = screen.getByLabelText('Scan or search products')
  fireEvent.change(search, { target: { value: '12345678' } })
  fireEvent.submit(search.closest('form')!)
  await screen.findByLabelText('Quantity for Fresh milk')
  expect(get).toHaveBeenCalledWith('/products/by-barcode', { params: { code: '12345678' } })
  expect(get.mock.calls.some(([url, config]) => url === '/products/search' && (config?.params as { q?: string } | undefined)?.q === '12345678')).toBe(false)
})

it('warns at the browse limit rather than claiming the full catalog is shown', async () => {
  vi.mocked(api.get).mockImplementation(async (url) => ({ data: url === '/products/search'
    ? Array.from({ length: 100 }, (_, index) => ({ ...product, id: index + 1 })) : [] }))
  renderPOS()
  expect(await screen.findByText('Showing first 100 — search to narrow')).toBeDefined()
})

it('renders subtotal, VAT and total directly from a mocked server quote', () => {
  render(<QuoteTotals quote={{ ...quote, total: '4321.00' }} />)
  expect(screen.getByText('TZS 4,321')).toBeDefined()
  expect(screen.getByText('Standard VAT (15%)')).toBeDefined()
  expect(screen.getAllByText('TZS 300')).toHaveLength(2)
  expect(screen.getByRole('button', { name: 'Pay (F9)' }).hasAttribute('disabled')).toBe(true)
})

it('scans, quotes string quantities, and leaves Delete working in quantity inputs', async () => {
  const post = vi.spyOn(api, 'post').mockResolvedValue({ data: quote })
  renderPOS()
  const search = screen.getByLabelText('Scan or search products')
  fireEvent.change(search, { target: { value: '12345678' } })
  fireEvent.submit(search.closest('form')!)
  const quantity = await screen.findByLabelText('Quantity for Fresh milk')
  await waitFor(() => expect(post).toHaveBeenCalledWith('/cart/quote', { lines: [{ product: 1, qty: '1' }], price_tier: 'retail' }, expect.anything()))
  fireEvent.keyDown(quantity, { key: 'Delete' })
  expect(screen.getByLabelText('Quantity for Fresh milk')).toBeDefined()
  fireEvent.change(quantity, { target: { value: '2' } })
  await waitFor(() => expect(post).toHaveBeenCalledWith('/cart/quote', { lines: [{ product: 1, qty: '2' }], price_tier: 'retail' }, expect.anything()))
  expect(within(screen.getByRole('list', { name: 'Cart' })).getByText('TZS 2,300')).toBeDefined()
  expect(document.activeElement).toBe(search)
})

it('announces an unknown numeric barcode without falling back to name search', async () => {
  const missing = new AxiosError('Not found', undefined, undefined, undefined, { status: 404 } as AxiosResponse)
  const get = vi.spyOn(api, 'get').mockRejectedValue(missing)
  renderPOS()
  const search = screen.getByLabelText('Scan or search products')
  fireEvent.change(search, { target: { value: '99999999' } })
  fireEvent.submit(search.closest('form')!)
  expect(await screen.findByText('Not found: 99999999')).toBeDefined()
  expect(get.mock.calls.filter(([url]) => url === '/products/by-barcode')).toHaveLength(1)
  expect(get.mock.calls.filter(([url, config]) => url === '/products/search' && (config?.params as { q?: string } | undefined)?.q)).toHaveLength(0)
  expect(document.activeElement).toBe(search)
})

it('disables Pay for an empty cart', () => {
  renderPOS()
  expect(screen.getByRole('button', { name: 'Pay (F9)' }).hasAttribute('disabled')).toBe(true)
})

it('holds with F8, ignores repeats, clears after success and returns scanner focus', async () => {
  vi.mocked(api.get).mockImplementation(async (url) => ({ data: url === '/categories' || url === '/products/search' ? [] : url === '/held-carts' ? [heldFixture] : product }))
  const post = vi.spyOn(api, 'post').mockImplementation(async (url) => ({ data: url === '/held-carts' ? heldFixture : quote }))
  renderPOS()
  const search = screen.getByLabelText('Scan or search products')
  fireEvent.keyDown(search, { key: 'F8' })
  expect(post).not.toHaveBeenCalled()
  fireEvent.change(search, { target: { value: '12345678' } })
  fireEvent.submit(search.closest('form')!)
  await screen.findByLabelText('Quantity for Fresh milk')
  fireEvent.keyDown(search, { key: 'F8', repeat: true })
  expect(post.mock.calls.filter(([url]) => url === '/held-carts')).toHaveLength(0)
  fireEvent.keyDown(search, { key: 'F8' })
  expect(await screen.findByText('Sale #7 held. Current sale cleared.')).toBeDefined()
  expect(screen.queryByLabelText('Quantity for Fresh milk')).toBeNull()
  expect(document.activeElement).toBe(search)
  expect(post.mock.calls.filter(([url]) => url === '/held-carts')).toHaveLength(1)
})

it('resumes valid whole-unit quantities, requotes, announces and restores scanner focus', async () => {
  vi.mocked(api.get).mockImplementation(async (url) => ({ data: url === '/categories' || url === '/products/search' ? [] : url === '/held-carts' ? [heldFixture] : [product] }))
  const post = vi.spyOn(api, 'post').mockImplementation(async (url) => ({ data: url.endsWith('/resume') ? resumedFixture : resumedFixture.quote }))
  renderPOS()
  fireEvent.click(screen.getByRole('button', { name: /^Held sales/ }))
  fireEvent.click(await screen.findByRole('button', { name: 'Resume held sale 7' }))
  const quantity = await screen.findByLabelText('Quantity for Fresh milk')
  expect(quantity).toHaveProperty('value', '2')
  expect(screen.getByText('Sale #7 resumed at current prices and tax rates.')).toBeDefined()
  await waitFor(() => expect(screen.getByRole('button', { name: 'Pay (F9)' }).hasAttribute('disabled')).toBe(false))
  expect(document.activeElement).toBe(screen.getByLabelText('Scan or search products'))
  expect(post).toHaveBeenCalledWith('/cart/quote', { lines: [{ product: 1, qty: '2' }], price_tier: 'retail' }, expect.anything())
  expect(sessionStorage.getItem('pos.checkout')).toBeNull()
})

it('opens the server-required PIN prompt, requotes with the token and drops it when quantity changes', async () => {
  const needed: Schemas['NeededApproval'] = { action: 'discount_above_limit', line: 0, product: 1, qty: '1', sale_total: null, price_tier: null }
  const problem: Schemas['ApprovalProblem'] = { detail: 'Manager approval needed: discount above limit', code: 'approval_required', approvals: [needed] }
  const get = vi.spyOn(api, 'get').mockImplementation(async (url) => ({ data: url === '/categories' || url === '/products/search' ? [] : url === '/approvers'
    ? [{ id: 8, username: 'Grace', actions: ['discount_above_limit'] }] : product }))
  const post = vi.spyOn(api, 'post').mockImplementation(async (url, body) => {
    if (url === '/approvals') return { data: { token: 'manager-token' } }
    const request = body as Schemas['QuoteRequest']
    if (request.lines[0].discount && !request.lines[0].discount.approval) throw new AxiosError('Approval', 'ERR', undefined, undefined,
      { status: 403, data: problem, headers: {} } as AxiosResponse)
    return { data: request.lines[0].discount ? { ...quote, total: '2070.00', discount_total: '230.00', lines: [{ ...quote.lines[0], line_discount: '230.00' }] } : quote }
  })
  renderPOS()
  const search = screen.getByLabelText('Scan or search products')
  fireEvent.change(search, { target: { value: '12345678' } })
  fireEvent.submit(search.closest('form')!)
  await screen.findByLabelText('Quantity for Fresh milk')
  fireEvent.click(screen.getByRole('button', { name: 'Discount for Fresh milk' }))
  fireEvent.change(screen.getByLabelText('Discount value'), { target: { value: '10' } })
  fireEvent.change(screen.getByLabelText('Reason'), { target: { value: 'Damaged packaging' } })
  fireEvent.click(screen.getByRole('button', { name: 'Apply changes' }))
  const dialog = await screen.findByRole('dialog', { name: 'Manager approval' })
  expect(within(dialog).getByText(problem.detail)).toBeDefined()
  await within(dialog).findByRole('option', { name: 'Grace' })
  fireEvent.change(within(dialog).getByLabelText('Approver'), { target: { value: '8' } })
  fireEvent.change(within(dialog).getByLabelText('Manager PIN'), { target: { value: '1234' } })
  fireEvent.submit(within(dialog).getByRole('button', { name: 'Approve change' }).closest('form')!)
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  expect(await screen.findByText('TZS 2,070')).toBeDefined()
  expect(post).toHaveBeenCalledWith('/cart/quote', { lines: [{ product: 1, qty: '1', discount: { kind: 'percent', value: '10', reason: 'Damaged packaging', approval: 'manager-token' } }], price_tier: 'retail' }, expect.anything())
  fireEvent.change(screen.getByLabelText('Quantity for Fresh milk'), { target: { value: '2' } })
  expect(await screen.findByRole('dialog', { name: 'Manager approval' })).toBeDefined()
  expect(get).toHaveBeenCalledWith('/approvers')
})

it('places server refusal messages beside the adjustment field instead of reducing them to a generic error', async () => {
  vi.spyOn(api, 'post').mockImplementation(async (_url, body) => {
    if ((body as Schemas['QuoteRequest']).lines[0].discount) throw new AxiosError('Validation', 'ERR', undefined, undefined,
      { status: 400, data: { lines: { 0: { discount: { value: ['Discount exceeds the line total.'] } } } }, headers: {} } as AxiosResponse)
    return { data: quote }
  })
  renderPOS()
  const search = screen.getByLabelText('Scan or search products')
  fireEvent.change(search, { target: { value: '12345678' } })
  fireEvent.submit(search.closest('form')!)
  await screen.findByLabelText('Quantity for Fresh milk')
  fireEvent.click(screen.getByRole('button', { name: 'Discount for Fresh milk' }))
  fireEvent.change(screen.getByLabelText('Discount value'), { target: { value: '99999' } })
  fireEvent.change(screen.getByLabelText('Reason'), { target: { value: 'Damage' } })
  fireEvent.click(screen.getByRole('button', { name: 'Apply changes' }))
  expect(await screen.findByText('Discount exceeds the line total.')).toBeDefined()
  expect(screen.getByLabelText(/Discount value/).getAttribute('aria-invalid')).toBe('true')
})

it('recovers a refused checkout, clears an invalid token and handles multiple approvals one after another', async () => {
  const discount: Schemas['DiscountIn'] = { kind: 'percent', value: '10', reason: 'Damage', approval: 'expired' }
  const price_override: Schemas['PriceOverrideIn'] = { unit_price: '1000', reason: 'Price match', approval: '' }
  const sale_discount: Schemas['DiscountIn'] = { kind: 'amount', value: '50', reason: 'Loyalty', approval: '' }
  const needed = (action: Schemas['ApprovalActionEnum'], line: number | null): Schemas['NeededApproval'] => ({
    action, line, product: line === null ? null : 1, qty: line === null ? null : '2', sale_total: line === null ? '1800.00' : null, price_tier: null,
  })
  const required = [needed('price_override', 0), needed('discount_above_limit', 0), needed('discount_above_limit', null)]
  const problem: Schemas['ApprovalProblem'] = { detail: 'Approval token no longer matches.', code: 'approval_invalid', approvals: [required[1]] }
  prepareCheckout(1, [{ product: 1, qty: '2', discount, price_override }], [{ method: 'cash', tendered: '5000', reference: '' }], '1750.00', sale_discount)
  vi.spyOn(api, 'get').mockImplementation(async (url) => ({ data: url === '/categories' || url === '/products/search' ? [] : url === '/approvers'
    ? [{ id: 8, username: 'Grace', actions: ['discount_above_limit', 'price_override'] }]
    : url === '/store/payment-methods' ? [{ id: 1, type: 'cash', name: 'Cash', is_active: true }] : product }))
  let tokens = 0
  const post = vi.spyOn(api, 'post').mockImplementation(async (url, body) => {
    if (url === '/sales/checkout') throw new AxiosError('Invalid approval', 'ERR', undefined, undefined, { status: 403, data: problem, headers: {} } as AxiosResponse)
    if (url === '/approvals') return { data: { token: `token-${++tokens}` } }
    const request = body as Schemas['QuoteRequest']
    const line = request.lines[0]
    if (!line.discount) return { data: quote }
    const approvals = required.filter((approval) => approval.line === null ? !request.sale_discount?.approval
      : approval.action === 'price_override' ? !line.price_override?.approval : !line.discount?.approval || line.discount.approval === 'expired')
    if (approvals.length) throw new AxiosError('Approval needed', 'ERR', undefined, undefined,
      { status: 403, data: { detail: 'Manager approval needed.', code: 'approval_required', approvals }, headers: {} } as AxiosResponse)
    return { data: { ...quote, total: '1750.00' } }
  })
  renderPOS()
  fireEvent.click(screen.getByRole('button', { name: 'Retry' }))
  for (let index = 0; index < 3; index++) {
    await waitFor(() => expect(screen.getByRole('dialog', { name: 'Manager approval' }).textContent).toContain('Manager approval needed.'))
    const dialog = await screen.findByRole('dialog', { name: 'Manager approval' })
    await within(dialog).findByRole('option', { name: 'Grace' })
    fireEvent.change(within(dialog).getByLabelText('Approver'), { target: { value: '8' } })
    fireEvent.change(within(dialog).getByLabelText('Manager PIN'), { target: { value: '1234' } })
    fireEvent.submit(within(dialog).getByRole('button', { name: 'Approve change' }).closest('form')!)
    await waitFor(() => expect(tokens).toBe(index + 1))
    await waitFor(() => expect(document.contains(dialog)).toBe(false))
  }
  await waitFor(() => expect(screen.getByRole('button', { name: 'Pay (F9)' }).hasAttribute('disabled')).toBe(false))
  expect(post).toHaveBeenCalledWith('/approvals', expect.objectContaining({ sale_total: '1800.00', discount: { kind: 'amount', value: '50', reason: 'Loyalty' } }))
  const quoted = post.mock.calls.filter(([url]) => url === '/cart/quote').map(([, body]) => body as Schemas['QuoteRequest'])
  expect(quoted.some((request) => request.lines[0].discount?.approval === '')).toBe(true)
  expect(quoted.at(-1)).toEqual({ lines: [{ product: 1, qty: '2', discount: { ...discount, approval: 'token-2' }, price_override: { ...price_override, approval: 'token-1' } }],
    price_tier: 'retail', sale_discount: { ...sale_discount, approval: 'token-3' } })
  fireEvent.keyDown(window, { key: 'F6' })
  await waitFor(() => expect(post).toHaveBeenCalledWith('/cart/quote', {
    price_tier: 'wholesale', lines: [{ product: 1, qty: '2', discount: { ...discount, approval: '' }, price_override: { ...price_override, approval: '' } }],
    sale_discount: { ...sale_discount, approval: '' },
  }, expect.anything()))
})

it('switches tiers with F6, announces the change and shows a per-line retail fallback', async () => {
  const post = vi.spyOn(api, 'post').mockImplementation(async (_url, body) => {
    const request = body as Schemas['QuoteRequest']
    return { data: { ...quote, price_tier: request.price_tier, lines: [{ ...quote.lines[0], falls_back: request.price_tier === 'wholesale' }] } }
  })
  renderPOS()
  const search = screen.getByLabelText('Scan or search products')
  fireEvent.change(search, { target: { value: '12345678' } })
  fireEvent.submit(search.closest('form')!)
  await screen.findByLabelText('Quantity for Fresh milk')
  fireEvent.keyDown(search, { key: 'F6' })
  await screen.findByText('Retail price applied')
  expect((screen.getByRole('radio', { name: 'Wholesale' }) as HTMLInputElement).checked).toBe(true)
  expect(screen.getByText(/Wholesale pricing selected/).getAttribute('role')).toBe('status')
  expect(post).toHaveBeenCalledWith('/cart/quote', { lines: [{ product: 1, qty: '1' }], price_tier: 'wholesale' }, expect.anything())
  fireEvent.click(screen.getByRole('button', { name: 'New sale' }))
  expect((screen.getByRole('radio', { name: 'Retail' }) as HTMLInputElement).checked).toBe(true)
  expect(screen.queryByText('Retail price applied')).toBeNull()
})

it('shows active-tier search prices and preserves a zero wholesale price', async () => {
  vi.mocked(api.get).mockImplementation(async (url) => {
    if (url === '/categories' || url === '/held-carts') return { data: [] }
    if (url === '/products/by-barcode') throw new AxiosError('Not found', undefined, undefined, undefined, { status: 404 } as AxiosResponse)
    return { data: [{ ...product, wholesale_price: '0.00' }, { ...product, id: 2, name: 'Retail-only milk' }] }
  })
  renderPOS()
  fireEvent.click(screen.getByRole('radio', { name: 'Wholesale' }))
  const search = screen.getByLabelText('Scan or search products')
  fireEvent.change(search, { target: { value: 'Milk' } })
  fireEvent.submit(search.closest('form')!)
  const results = await screen.findByRole('list', { name: 'Product results' })
  expect(within(results).getByText('TZS 0')).toBeDefined()
  expect(within(results).getByText('Retail price · no wholesale price')).toBeDefined()
  fireEvent.click(screen.getByRole('radio', { name: 'Retail' }))
  expect(within(results).getAllByText('TZS 1,150')).toHaveLength(2)
  expect(within(results).queryByText('Retail price · no wholesale price')).toBeNull()
})

it('rechecks an existing discount when switching tiers and removes the prompt when retail needs no approval', async () => {
  const needed: Schemas['NeededApproval'] = { action: 'discount_above_limit', line: 0, product: 1, qty: '1', sale_total: null, price_tier: 'wholesale' }
  const problem: Schemas['ApprovalProblem'] = { code: 'approval_required', detail: 'Wholesale discount needs manager approval.', approvals: [needed] }
  vi.mocked(api.get).mockImplementation(async (url) => ({ data: url === '/categories' || url === '/products/search' ? [] : url === '/approvers' ? [] : product }))
  vi.spyOn(api, 'post').mockImplementation(async (_url, body) => {
    const request = body as Schemas['QuoteRequest']
    if (request.price_tier === 'wholesale' && request.lines[0].discount) {
      throw new AxiosError('Approval', undefined, undefined, undefined, { status: 403, data: problem } as AxiosResponse)
    }
    return { data: { ...quote, price_tier: request.price_tier } }
  })
  renderPOS()
  const search = screen.getByLabelText('Scan or search products')
  fireEvent.change(search, { target: { value: '12345678' } })
  fireEvent.submit(search.closest('form')!)
  await screen.findByLabelText('Quantity for Fresh milk')
  fireEvent.click(screen.getByRole('button', { name: 'Discount for Fresh milk' }))
  fireEvent.change(screen.getByLabelText('Discount type'), { target: { value: 'amount' } })
  fireEvent.change(screen.getByLabelText('Discount value'), { target: { value: '200' } })
  fireEvent.change(screen.getByLabelText('Reason'), { target: { value: 'Damaged packaging' } })
  fireEvent.click(screen.getByRole('button', { name: 'Apply changes' }))
  await waitFor(() => expect(screen.getByRole('button', { name: 'Pay (F9)' }).hasAttribute('disabled')).toBe(false))
  fireEvent.click(screen.getByRole('radio', { name: 'Wholesale' }))
  const approval = await screen.findByRole('dialog', { name: 'Manager approval' })
  expect(within(approval).getByText(problem.detail)).toBeDefined()
  expect(screen.getByRole('button', { name: 'Pay (F9)' }).hasAttribute('disabled')).toBe(true)
  fireEvent.click(within(approval).getByRole('button', { name: 'Cancel' }))
  fireEvent.click(screen.getByRole('radio', { name: 'Retail' }))
  await waitFor(() => expect(screen.getByRole('button', { name: 'Pay (F9)' }).hasAttribute('disabled')).toBe(false))
  expect(screen.queryByRole('dialog')).toBeNull()
})

it('restores a held wholesale tier, uses its list price for adjustments and resets after checkout', async () => {
  const wholesaleQuote: Schemas['Quote'] = { ...resumedFixture.quote, price_tier: 'wholesale',
    lines: resumedFixture.quote.lines.map((line) => ({ ...line, price_tier: 'wholesale', list_price: '1000.00', unit_price: '1000.00' })) }
  const resumed = { ...resumedFixture, quote: wholesaleQuote }
  vi.mocked(api.get).mockImplementation(async (url) => ({ data: url === '/categories' || url === '/products/search' ? [] : url === '/held-carts' ? [{ ...heldFixture, price_tier: 'wholesale' }]
    : url.endsWith('/receipt') ? receiptFixture : [{ id: 1, type: 'cash', name: 'Cash', is_active: true }] }))
  const post = vi.spyOn(api, 'post').mockImplementation(async (url, body) => ({ data: url.endsWith('/resume') ? resumed
    : url === '/cart/quote' ? { ...wholesaleQuote, price_tier: (body as Schemas['QuoteRequest']).price_tier } : { ...sale, price_tier: 'wholesale' } }))
  renderPOS()
  fireEvent.click(screen.getByRole('button', { name: /^Held sales/ }))
  fireEvent.click(await screen.findByRole('button', { name: 'Resume held sale 7' }))
  await screen.findByLabelText('Quantity for Fresh milk')
  expect((screen.getByRole('radio', { name: 'Wholesale' }) as HTMLInputElement).checked).toBe(true)
  fireEvent.click(screen.getByRole('button', { name: 'Price override for Fresh milk' }))
  expect(screen.getByText('Wholesale list price TZS 1,000')).toBeDefined()
  fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
  await waitFor(() => expect(screen.getByRole('button', { name: 'Pay (F9)' }).hasAttribute('disabled')).toBe(false))
  fireEvent.click(screen.getByRole('button', { name: 'Pay (F9)' }))
  fireEvent.change(screen.getByLabelText('Cash received (TZS)'), { target: { value: '5000' } })
  fireEvent.click(screen.getByRole('button', { name: 'Complete sale (Enter)' }))
  await screen.findByRole('heading', { name: 'Sale complete' })
  expect(post).toHaveBeenCalledWith('/sales/checkout', expect.objectContaining({ price_tier: 'wholesale' }))
  expect((screen.getByRole('radio', { name: 'Retail', hidden: true }) as HTMLInputElement).checked).toBe(true)
})

it('automatically prints once, offers manual printing, and preserves New sale focus', async () => {
  vi.spyOn(api, 'post').mockImplementation(async (url) => ({ data: url === '/cart/quote' ? quote : sale }))
  renderPOS()
  await scanAndPay()
  await waitFor(() => expect(window.print).toHaveBeenCalledTimes(1))
  const newSale = screen.getByRole('button', { name: 'New sale (Enter)' })
  expect(document.activeElement).toBe(newSale)
  expect(screen.getByRole('link', { name: 'Reprint (COPY)' }).getAttribute('href')).toBe('/receipts/1?copy=1')
  fireEvent.click(screen.getByRole('button', { name: 'Print receipt' }))
  expect(window.print).toHaveBeenCalledTimes(2)
  expect(document.activeElement).toBe(newSale)
  fireEvent.click(newSale)
  expect(document.activeElement).toBe(screen.getByLabelText('Scan or search products'))
  expect(document.querySelector('.receipt-print-only')).toBeNull()
})

async function openPayment() {
  const search = screen.getByLabelText('Scan or search products')
  fireEvent.change(search, { target: { value: '12345678' } })
  fireEvent.submit(search.closest('form')!)
  await waitFor(() => expect(screen.getByRole('button', { name: 'Pay (F9)' }).hasAttribute('disabled')).toBe(false))
  fireEvent.keyDown(search, { key: 'F9' })
  await waitFor(() => expect(screen.getByRole('combobox', { name: 'Method' }).hasAttribute('disabled')).toBe(false))
  return screen.getByRole('dialog')
}

async function scanAndPay() {
  await openPayment()
  const cash = screen.getByLabelText('Cash received (TZS)')
  expect(document.activeElement).toBe(cash)
  fireEvent.change(cash, { target: { value: '5000' } })
  fireEvent.submit(cash.closest('form')!)
}

it('requires a non-cash reference, then builds three payments and retries the identical payload after connection loss', async () => {
  const requests: Schemas['CheckoutRequest'][] = []
  vi.spyOn(api, 'post').mockImplementation(async (url, body) => {
    if (url === '/cart/quote') return { data: quote }
    requests.push(body as Schemas['CheckoutRequest'])
    if (requests.length === 1) throw new AxiosError('Network Error')
    return { data: {
      ...sale, change_due: '200.00',
      payments: [
        { method: 'mobile_money', tendered: '1000.00', amount: '1000.00', change_given: '0.00', reference: 'MP123', manually_recorded: true },
        { method: 'card', tendered: '500.00', amount: '500.00', change_given: '0.00', reference: 'CARD123', manually_recorded: true },
        { method: 'cash', tendered: '1000.00', amount: '800.00', change_given: '200.00', reference: '', manually_recorded: false },
      ],
    } }
  })
  renderPOS()
  const dialog = await openPayment()
  fireEvent.change(within(dialog).getByRole('combobox', { name: 'Method' }), { target: { value: 'mobile_money' } })
  fireEvent.change(within(dialog).getByLabelText('Amount (TZS)'), { target: { value: '1000' } })
  fireEvent.submit(within(dialog).getByLabelText('Amount (TZS)').closest('form')!)
  const reference = within(dialog).getByLabelText('M-Pesa / Lipa Namba ref (required)')
  expect(await within(dialog).findByText('Enter the payment reference.')).toBeDefined()
  expect(document.activeElement).toBe(reference)
  expect(requests).toHaveLength(0)
  fireEvent.change(reference, { target: { value: ' MP123 ' } })
  expect(within(dialog).getByRole('status').textContent).toBe('Remaining balanceTZS 1,300')
  fireEvent.click(within(dialog).getByRole('button', { name: 'Add payment' }))
  fireEvent.change(within(dialog).getByLabelText('Cash received (TZS)'), { target: { value: '1000' } })
  fireEvent.click(within(dialog).getByRole('button', { name: 'Add payment' }))
  const amounts = within(dialog).getAllByLabelText('Amount (TZS)')
  fireEvent.change(amounts[1], { target: { value: '500' } })
  fireEvent.change(within(dialog).getByLabelText('Card reference (required)'), { target: { value: 'CARD123' } })
  fireEvent.submit(reference.closest('form')!)
  expect(await within(dialog).findByRole('button', { name: 'Retry' })).toBeDefined()
  expect(requests[0].payments).toEqual([
    { method: 'mobile_money', tendered: '1000', reference: 'MP123' },
    { method: 'cash', tendered: '1000', reference: '' },
    { method: 'card', tendered: '500', reference: 'CARD123' },
  ])
  expect(reference.hasAttribute('readonly')).toBe(true)
  expect(within(dialog).queryByRole('button', { name: 'Add payment' })).toBeNull()
  fireEvent.click(within(dialog).getByRole('button', { name: 'Retry' }))
  expect(await within(dialog).findByRole('heading', { name: 'Sale complete' })).toBeDefined()
  expect(requests[1]).toEqual(requests[0])
  expect(within(dialog).getAllByText('manually recorded')).toHaveLength(2)
  expect(within(dialog).getByText('MP123')).toBeDefined()
  expect(within(dialog).getByText('TZS 200')).toBeDefined()
})

it('shows server payment errors on their fields without blocking non-cash overpayment locally', async () => {
  const post = vi.spyOn(api, 'post').mockImplementation(async (url) => {
    if (url === '/cart/quote') return { data: quote }
    throw new AxiosError('Bad request', undefined, undefined, undefined, {
      status: 400, data: { payments: { '0': { tendered: ['The other payments already cover the total.'] } } },
    } as AxiosResponse)
  })
  renderPOS()
  const dialog = await openPayment()
  fireEvent.change(within(dialog).getByRole('combobox', { name: 'Method' }), { target: { value: 'card' } })
  const amount = within(dialog).getByLabelText('Amount (TZS)')
  fireEvent.change(amount, { target: { value: '99999' } })
  fireEvent.change(within(dialog).getByLabelText('Card reference (required)'), { target: { value: 'CARD123' } })
  fireEvent.submit(amount.closest('form')!)
  expect(await within(dialog).findByText('The other payments already cover the total.')).toBeDefined()
  expect(amount.getAttribute('aria-invalid')).toBe('true')
  expect(document.activeElement).toBe(amount)
  expect(post).toHaveBeenCalledWith('/sales/checkout', expect.objectContaining({ payments: [{ method: 'card', tendered: '99999', reference: 'CARD123' }] }))
  expect(sessionStorage.getItem('pos.checkout')).toBeNull()
})

it('offers only active methods when listing succeeds', async () => {
  vi.spyOn(api, 'get').mockImplementation(async (url) => ({ data: url === '/categories' || url === '/products/search' ? [] : url === '/store/payment-methods'
    ? [{ id: 1, type: 'cash', name: 'Cash', is_active: true }, { id: 2, type: 'card', name: 'Card', is_active: false }] : product }))
  vi.spyOn(api, 'post').mockResolvedValue({ data: quote })
  renderPOS()
  const dialog = await openPayment()
  expect(within(within(dialog).getByRole('combobox', { name: 'Method' })).getAllByRole('option').map((option) => option.textContent)).toEqual(['Cash'])
  expect(within(dialog).queryByRole('button', { name: 'Add payment' })).toBeNull()
})

it('keeps buyer details collapsed without stealing payment focus and validates paired ID fields', async () => {
  const requests: Schemas['CheckoutRequest'][] = []
  vi.spyOn(api, 'post').mockImplementation(async (url, body) => {
    if (url === '/cart/quote') return { data: quote }
    requests.push(body as Schemas['CheckoutRequest'])
    throw new AxiosError('Network Error')
  })
  renderPOS()
  const dialog = await openPayment()
  const details = dialog.querySelector('details')!
  expect(details.open).toBe(false)
  const amount = within(dialog).getByLabelText('Cash received (TZS)')
  expect(document.activeElement).toBe(amount)
  fireEvent.change(amount, { target: { value: '5000' } })
  details.open = true
  fireEvent(details, new Event('toggle'))
  fireEvent.change(within(dialog).getByLabelText('Buyer name'), { target: { value: 'Zanzibar Supplies' } })
  fireEvent.change(within(dialog).getByLabelText('Buyer ID number'), { target: { value: '123456789' } })
  fireEvent.submit(amount.closest('form')!)
  expect(await within(dialog).findByText('Choose the buyer ID type.')).toBeDefined()
  expect(requests).toHaveLength(0)
  fireEvent.change(within(dialog).getByLabelText(/^Buyer ID type/), { target: { value: 'tin' } })
  fireEvent.submit(amount.closest('form')!)
  expect(await within(dialog).findByRole('button', { name: 'Retry' })).toBeDefined()
  expect(requests[0]).toMatchObject({ buyer_name: 'Zanzibar Supplies', buyer_id_type: 'tin', buyer_id_number: '123456789' })
  expect((within(dialog).getByLabelText('Buyer name') as HTMLInputElement).readOnly).toBe(true)
  fireEvent.click(within(dialog).getByRole('button', { name: 'Retry' }))
  await waitFor(() => expect(requests).toHaveLength(2))
  expect(requests[1]).toEqual(requests[0])
})

it('shows server buyer field errors inline and reopens the optional section', async () => {
  vi.spyOn(api, 'post').mockImplementation(async (url) => {
    if (url === '/cart/quote') return { data: quote }
    throw new AxiosError('Bad request', undefined, undefined, undefined, {
      status: 400, data: { buyer_id_number: ['Buyer ID was refused.'] },
    } as AxiosResponse)
  })
  renderPOS()
  const dialog = await openPayment()
  const amount = within(dialog).getByLabelText('Cash received (TZS)')
  fireEvent.change(amount, { target: { value: '5000' } })
  fireEvent.submit(amount.closest('form')!)
  await waitFor(() => expect(within(dialog).getByLabelText(/^Buyer ID number/).getAttribute('aria-invalid')).toBe('true'))
  expect(dialog.querySelector('details')!.open).toBe(true)
  expect(sessionStorage.getItem('pos.checkout')).toBeNull()
})

it('offers a method-query retry when listing methods fails', async () => {
  vi.spyOn(api, 'get').mockImplementation(async (url) => {
    if (url === '/categories' || url === '/products/search') return { data: [] }
    if (url === '/store/payment-methods') throw new AxiosError('Server failure', undefined, undefined, undefined, { status: 500 } as AxiosResponse)
    return { data: product }
  })
  vi.spyOn(api, 'post').mockResolvedValue({ data: quote })
  renderPOS()
  const search = screen.getByLabelText('Scan or search products')
  fireEvent.change(search, { target: { value: '12345678' } })
  fireEvent.submit(search.closest('form')!)
  await waitFor(() => expect(screen.getByRole('button', { name: 'Pay (F9)' }).hasAttribute('disabled')).toBe(false))
  fireEvent.keyDown(search, { key: 'F9' })
  expect(await screen.findByRole('button', { name: 'Retry methods' })).toBeDefined()
  expect(screen.getByRole('combobox', { name: 'Method' }).hasAttribute('disabled')).toBe(true)
  expect(screen.queryByRole('button', { name: 'Add payment' })).toBeNull()
})

it('keeps the cart after connection loss and retries the same idempotency key and payload', async () => {
  const requests: Schemas['CheckoutRequest'][] = []
  vi.spyOn(api, 'post').mockImplementation(async (url, body) => {
    if (url === '/cart/quote') return { data: quote }
    requests.push(body as Schemas['CheckoutRequest'])
    if (requests.length === 1) throw new AxiosError('Network Error')
    return { data: sale }
  })
  renderPOS()
  await scanAndPay()
  expect(await screen.findByText('Connection lost. The sale may already be saved. Check the connection and press Retry.')).toBeDefined()
  expect(screen.getByLabelText('Quantity for Fresh milk')).toBeDefined()
  const stored = sessionStorage.getItem('pos.checkout')
  expect(stored).toContain(requests[0].idempotency_key)
  fireEvent.click(screen.getByRole('button', { name: 'Retry' }))
  expect(await screen.findByRole('heading', { name: 'Sale complete' })).toBeDefined()
  expect(requests).toHaveLength(2)
  expect(requests[1]).toEqual(requests[0])
  expect(screen.getByText('TZS 2,700')).toBeDefined()
  expect(sessionStorage.getItem('pos.checkout')).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'New sale (Enter)' }))
  expect(screen.getByText('Your cart is empty')).toBeDefined()
  expect(document.activeElement).toBe(screen.getByLabelText('Scan or search products'))
})

it('resumes an interrupted payment after reload without reconstructing or changing its payload', async () => {
  const payments: Schemas['PaymentIn'][] = [
    { method: 'mobile_money', tendered: '1000', reference: 'MP123' },
    { method: 'cash', tendered: '5000', reference: '' },
  ]
  const pending = prepareCheckout(1, [{ product: 1, qty: '2' }], payments, '2300.00', null, undefined, 'wholesale')
  const post = vi.spyOn(api, 'post').mockResolvedValue({ data: { ...sale, price_tier: 'wholesale' } })
  renderPOS()
  expect(screen.getByRole('heading', { name: 'Finish the last payment' })).toBeDefined()
  expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Retry' }))
  fireEvent.click(screen.getByRole('button', { name: 'Retry' }))
  expect(await screen.findByText('ZNZ1-000001')).toBeDefined()
  expect(post).toHaveBeenCalledWith('/sales/checkout', expect.objectContaining({ idempotency_key: pending.key, lines: pending.lines, payments, price_tier: 'wholesale' }))
})

it('names products in nested stock errors and lets the cashier correct the cart', async () => {
  vi.spyOn(api, 'post').mockImplementation(async (url) => {
    if (url === '/cart/quote') return { data: quote }
    throw new AxiosError('Bad request', undefined, undefined, undefined, {
      status: 400, data: { lines: { '0': { qty: ['Not enough stock. Available: 0.'] } } },
    } as AxiosResponse)
  })
  renderPOS()
  await scanAndPay()
  expect(await screen.findByText('Fresh milk: Not enough stock. Available: 0.')).toBeDefined()
  expect(sessionStorage.getItem('pos.checkout')).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Cancel (Esc)' }))
  expect(document.activeElement).toBe(screen.getByLabelText('Scan or search products'))
})

it('re-quotes a price conflict and uses the new total and a new key only after cashier confirmation', async () => {
  const requests: Schemas['CheckoutRequest'][] = []
  let repriced = false
  vi.spyOn(api, 'post').mockImplementation(async (url, body) => {
    if (url === '/cart/quote') return { data: repriced ? { ...quote, total: '2500.00' } : quote }
    requests.push(body as Schemas['CheckoutRequest'])
    if (!repriced) {
      repriced = true
      throw new AxiosError('Conflict', undefined, undefined, undefined, { status: 409, data: { detail: 'Prices changed. Please quote the cart again.' } } as AxiosResponse)
    }
    return { data: sale }
  })
  renderPOS()
  await scanAndPay()
  expect(await screen.findByText('Prices changed. Please quote the cart again.')).toBeDefined()
  const dialog = screen.getByRole('dialog')
  expect(await within(dialog).findByText('TZS 2,500')).toBeDefined()
  fireEvent.click(screen.getByRole('button', { name: 'Complete sale (Enter)' }))
  await screen.findByRole('heading', { name: 'Sale complete' })
  expect(requests[1].expected_total).toBe('2500.00')
  expect(requests[1].idempotency_key).not.toBe(requests[0].idempotency_key)
})

it('does not submit a stale total when a conflict re-quote fails', async () => {
  let conflict = false
  vi.spyOn(api, 'post').mockImplementation(async (url) => {
    if (url === '/cart/quote') {
      if (conflict) throw new AxiosError('Network Error')
      return { data: quote }
    }
    conflict = true
    throw new AxiosError('Conflict', undefined, undefined, undefined, { status: 409, data: { detail: 'Prices changed.' } } as AxiosResponse)
  })
  renderPOS()
  await scanAndPay()
  expect(await screen.findByText('Could not refresh the total. Cancel this payment and retry the quote.')).toBeDefined()
  expect(screen.getByRole('button', { name: 'Complete sale (Enter)' }).hasAttribute('disabled')).toBe(true)
  fireEvent.click(screen.getByRole('button', { name: 'Cancel (Esc)' }))
  expect(screen.getByRole('button', { name: 'Pay (F9)' }).hasAttribute('disabled')).toBe(true)
})
