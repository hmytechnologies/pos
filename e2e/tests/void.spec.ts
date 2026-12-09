import { expect, test, type Page } from '@playwright/test'
import { closeTill } from './till'

test.afterEach(({ page }) => closeTill(page))

async function csrfHeaders(page: Page) {
  const csrf = (await page.context().cookies()).find((cookie) => cookie.name === 'csrftoken')!.value
  return { 'X-CSRFToken': csrf }
}

async function signIn(page: Page, identifier: string, password: string) {
  await page.request.get('/api/auth/csrf')
  const response = await page.request.post('/api/auth/login', { headers: await csrfHeaders(page), data: { identifier, password } })
  expect(response.ok(), await response.text()).toBeTruthy()
}

test('cashier records buyer details, then voids the sale with a manager PIN and the stock returns', async ({ page }) => {
  const unique = Date.now()
  const password = 'Till-pass-2026!'
  const cashier = `void-cashier-${unique}`
  const manager = `void-manager-${unique}`
  const barcode = `389${unique}`
  await page.goto('/login')
  await signIn(page, process.env.E2E_OWNER ?? 'owner', process.env.E2E_OWNER_PASSWORD ?? 'owner-pass-1234')
  const headers = await csrfHeaders(page)
  const units: { id: number; code: string }[] = await (await page.request.get('/api/units')).json()
  const productResponse = await page.request.post('/api/products', {
    headers, data: { name: 'Void flow item', sku: `VOID-${unique}`, unit: units.find((unit) => unit.code === 'piece')!.id,
      retail_price: '2500.00', last_cost: '0.00', tax_category: 'standard', barcodes: [barcode] },
  })
  expect(productResponse.ok(), await productResponse.text()).toBeTruthy()
  const product = await productResponse.json()
  const opening = await page.request.post('/api/inventory/opening-stock', { headers, data: { product: product.id, qty: '10' } })
  expect(opening.ok(), await opening.text()).toBeTruthy()
  for (const user of [{ username: cashier, role: 'cashier' }, { username: manager, role: 'manager' }]) {
    const created = await page.request.post('/api/users', { headers, data: { ...user, password } })
    expect(created.ok(), await created.text()).toBeTruthy()
  }
  await signIn(page, manager, password)
  const pinSet = await page.request.post('/api/auth/pin', { headers: await csrfHeaders(page), data: { pin: '581024', password } })
  expect(pinSet.ok(), await pinSet.text()).toBeTruthy()

  await signIn(page, cashier, password)
  await page.goto('/sell')
  const tills: { id: number; in_use: boolean }[] = await (await page.request.get('/api/registers')).json()
  const till = tills.find((candidate) => !candidate.in_use)
  expect(till, 'Provision a spare till in the local test DB before running the void flow.').toBeDefined()
  await page.getByRole('combobox', { name: 'Till', exact: true }).selectOption(String(till!.id))
  await page.getByLabel('Opening float (TZS)').fill('50000')
  await page.getByRole('button', { name: 'Open register', exact: true }).click()
  const search = page.getByLabel('Scan or search products')
  for (const qty of ['1', '2']) {
    await search.fill(barcode)
    await search.press('Enter')
    await expect(page.getByLabel('Quantity for Void flow item')).toHaveValue(qty)
  }
  await page.getByRole('button', { name: 'Pay (F9)' }).click()
  const payment = page.getByRole('dialog', { name: 'Payment' })
  await payment.getByLabel('Cash received (TZS)').fill('5000')
  await payment.getByText('Buyer details').click()
  await payment.getByLabel('Buyer name').fill('Pemba Traders Ltd')
  await payment.getByLabel('Buyer ID type').selectOption({ label: 'TIN' })
  await payment.getByLabel('Buyer ID number').fill('123-456-789')
  const completed = page.waitForResponse((response) => response.url().endsWith('/api/sales/checkout') && response.request().method() === 'POST')
  await payment.getByRole('button', { name: 'Complete sale (Enter)' }).click()
  const checkout = await completed
  expect(checkout.ok(), await checkout.text()).toBeTruthy()
  const sale = await checkout.json()
  expect([sale.buyer_name, sale.buyer_id_type, sale.buyer_id_number]).toEqual(['Pemba Traders Ltd', 'tin', '123-456-789'])
  await expect(page.getByRole('dialog').getByRole('heading', { name: 'Sale complete' })).toBeVisible()
  await page.keyboard.press('Enter')

  await page.getByRole('link', { name: 'Sales', exact: true }).click()
  await page.getByLabel('Sale number').fill(sale.number)
  await page.getByRole('button', { name: 'Apply filters' }).click()
  await page.getByRole('link', { name: sale.number }).click()
  await expect(page.getByRole('heading', { name: sale.number })).toBeVisible()
  await expect(page.getByText('Pemba Traders Ltd')).toBeVisible()

  await page.getByRole('button', { name: 'Void sale' }).click()
  const voidDialog = page.getByRole('dialog', { name: 'Void sale' })
  await expect(voidDialog.getByLabel('Reason (required)')).toBeFocused()
  await voidDialog.getByLabel('Reason (required)').fill('Customer changed mind')
  await voidDialog.getByRole('button', { name: 'Continue to manager approval' }).click()
  const approval = page.getByRole('dialog', { name: 'Manager approval' })
  await expect(approval.getByText('Reason: Customer changed mind')).toBeVisible()
  await approval.getByLabel('Approver').selectOption({ label: manager })
  await approval.getByLabel('Manager PIN').fill('581024')
  const voided = page.waitForResponse((response) => response.url().endsWith(`/api/sales/${sale.id}/void`) && response.ok())
  await approval.getByRole('button', { name: 'Approve void' }).click()
  const result = await (await voided).json()
  expect(result.status).toBe('voided')
  expect(result.void.manager_username).toBe(manager)
  expect(result.payments.filter((p: { is_reversal: boolean }) => p.is_reversal)).toHaveLength(1)
  await expect(approval).not.toBeVisible()
  await expect(page.getByRole('button', { name: 'Void sale' })).toHaveCount(0)
  const record = page.locator('.sale-record').filter({ hasText: 'Void record' })
  await expect(record).toContainText('Customer changed mind')
  await expect(record).toContainText(manager)

  await page.getByRole('link', { name: 'Open receipt' }).click()
  await expect(page.getByRole('article', { name: `Receipt ${sale.number}` })).toContainText('VOIDED')
  await expect(page.getByRole('article', { name: `Receipt ${sale.number}` })).toContainText('Pemba Traders Ltd')

  await page.goto('/sell')
  await search.fill(`VOID-${unique}`)
  await search.press('Enter')
  await expect(page.getByRole('list', { name: 'Product results' })).toContainText('10 piece in stock')
})
