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

test('cashier requests a manager PIN for a discount, retries a wrong PIN, and completes the discounted sale', async ({ page }) => {
  const unique = Date.now()
  const password = 'Till-pass-2026!'
  const cashier = `discount-cashier-${unique}`
  const manager = `discount-manager-${unique}`
  const barcode = `289${unique}`
  await page.goto('/login')
  await signIn(page, process.env.E2E_OWNER ?? 'owner', process.env.E2E_OWNER_PASSWORD ?? 'owner-pass-1234')
  const headers = await csrfHeaders(page)
  const units: { id: number; code: string }[] = await (await page.request.get('/api/units')).json()
  const productResponse = await page.request.post('/api/products', {
    headers, data: { name: 'Discount approval item', sku: `DISCOUNT-${unique}`, unit: units.find((unit) => unit.code === 'piece')!.id,
      retail_price: '10000.00', last_cost: '0.00', tax_category: 'standard', barcodes: [barcode] },
  })
  expect(productResponse.ok(), await productResponse.text()).toBeTruthy()
  const product = await productResponse.json()
  const opening = await page.request.post('/api/inventory/opening-stock', { headers, data: { product: product.id, qty: '10' } })
  expect(opening.ok(), await opening.text()).toBeTruthy()
  for (const user of [{ username: cashier, role: 'cashier', discount_limit_pct: '0' }, { username: manager, role: 'manager' }]) {
    const created = await page.request.post('/api/users', { headers, data: { ...user, password } })
    expect(created.ok(), await created.text()).toBeTruthy()
  }
  await signIn(page, manager, password)
  const pinSet = await page.request.post('/api/auth/pin', { headers: await csrfHeaders(page), data: { pin: '483920', password } })
  expect(pinSet.ok(), await pinSet.text()).toBeTruthy()
  await signIn(page, cashier, password)
  await page.goto('/sell')
  await expect(page.getByRole('heading', { name: 'Open register', exact: true })).toBeVisible()
  const tills: { id: number; in_use: boolean }[] = await (await page.request.get('/api/registers')).json()
  const till = tills.find((candidate) => !candidate.in_use)
  expect(till, 'Provision a spare till in the local test DB before running discounts.').toBeDefined()
  await page.getByRole('combobox', { name: 'Till', exact: true }).selectOption(String(till!.id))
  await page.getByLabel('Opening float (TZS)').fill('50000')
  await page.getByRole('button', { name: 'Open register', exact: true }).click()
  const search = page.getByLabel('Scan or search products')
  await search.fill(barcode)
  await search.press('Enter')
  await expect(page.getByLabel('Quantity for Discount approval item')).toHaveValue('1')
  await expect(page.getByRole('button', { name: 'Pay (F9)' })).toBeEnabled()
  await page.getByRole('button', { name: 'Discount for Discount approval item', exact: true }).click()
  const adjustment = page.getByRole('dialog', { name: 'Adjust item' })
  await adjustment.getByLabel('Discount value').fill('10')
  await adjustment.getByLabel('Reason').fill('Damaged packaging')
  await adjustment.getByRole('button', { name: 'Apply changes' }).click()
  const approval = page.getByRole('dialog', { name: 'Manager approval' })
  await expect(approval.getByText('Manager approval needed: discount above limit', { exact: true })).toBeVisible()
  await approval.getByLabel('Approver').selectOption({ label: manager })
  await approval.getByLabel('Manager PIN').fill('0000')
  const wrongPin = page.waitForResponse((response) => response.url().endsWith('/api/approvals') && response.status() === 403)
  await approval.getByRole('button', { name: 'Approve change' }).click()
  const refusal = await (await wrongPin).json()
  await expect(approval.getByRole('alert')).toContainText(refusal.detail)
  await expect(approval.getByLabel('Manager PIN')).toHaveValue('')
  await approval.getByLabel('Manager PIN').fill('483920')
  await approval.getByRole('button', { name: 'Approve change' }).click()
  await expect(approval).not.toBeVisible()
  await expect(page.locator('.sale-total')).toHaveText('Total dueTZS 9,000')
  await expect(page.locator('.cart-amount')).toHaveText('TZS 9,000')
  await expect(page.locator('.line-adjustments')).toContainText('Discount TZS 1,000')
  await page.getByRole('button', { name: 'Pay (F9)' }).click()
  const payment = page.getByRole('dialog', { name: 'Payment' })
  await payment.getByLabel('Cash received (TZS)').fill('10000')
  const completed = page.waitForResponse((response) => response.url().endsWith('/api/sales/checkout') && response.request().method() === 'POST')
  await payment.getByRole('button', { name: 'Complete sale (Enter)' }).click()
  const response = await completed
  expect(response.ok(), await response.text()).toBeTruthy()
  const sale = await response.json()
  expect(sale.total).toBe('9000.00')
  expect(sale.discount_total).toBe('1000.00')
  await expect(page.getByRole('heading', { name: 'Sale complete' })).toBeVisible()
  await expect(page.locator('.checkout-change')).toHaveText('Change dueTZS 1,000')
})
