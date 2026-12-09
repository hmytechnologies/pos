import { expect, test } from '@playwright/test'
import { closeTill } from './till'

const owner = process.env.E2E_OWNER ?? 'owner'
const ownerPassword = process.env.E2E_OWNER_PASSWORD ?? 'owner-pass-1234'

test('cashier completes one cash sale, receives change and starts a fresh sale', async ({ page }) => {
  const unique = Date.now()
  const cashier = `cash${unique}`
  const password = 'Till-pass-2026!'
  const sku = `CASH-${unique}`
  const barcode = `286${unique}`
  await page.goto('/sell')
  await page.getByLabel('Username or phone').fill(owner)
  await page.getByLabel('Password', { exact: true }).fill(ownerPassword)
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Sign out' })).toBeVisible()
  const csrf = (await page.context().cookies()).find((cookie) => cookie.name === 'csrftoken')!.value
  const headers = { 'X-CSRFToken': csrf }
  const units: { id: number; code: string }[] = await (await page.request.get('/api/units')).json()
  const productResponse = await page.request.post('/api/products', {
    headers,
    data: { name: 'Checkout milk', sku, unit: units.find((unit) => unit.code === 'piece')!.id,
      retail_price: '1150.00', last_cost: '0.00', tax_category: 'standard', barcodes: [barcode] },
  })
  expect(productResponse.ok(), await productResponse.text()).toBeTruthy()
  const product = await productResponse.json()
  const opening = await page.request.post('/api/inventory/opening-stock', { headers, data: { product: product.id, qty: '10' } })
  expect(opening.ok(), await opening.text()).toBeTruthy()
  const created = await page.request.post('/api/users', { headers, data: { username: cashier, password, role: 'cashier' } })
  expect(created.ok(), await created.text()).toBeTruthy()
  await page.getByRole('button', { name: 'Sign out' }).click()
  await page.getByLabel('Username or phone').fill(cashier)
  await page.getByLabel('Password', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Sign out' })).toBeVisible()
  await page.goto('/sell')
  await expect(page.getByRole('heading', { name: 'Open register', exact: true })).toBeVisible()
  const tills: { id: number; in_use: boolean }[] = await (await page.request.get('/api/registers')).json()
  const till = tills.find((candidate) => !candidate.in_use)
  // Register creation and session close are not exposed yet; provision local test tills before a run.
  test.skip(!till, 'All tills are in use: provision a test register via Django before rerunning (no register-create API).')
  await page.getByRole('combobox', { name: 'Till', exact: true }).selectOption(String(till!.id))
  await page.getByLabel('Opening float (TZS)').fill('50000')
  await page.getByRole('button', { name: 'Open register', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Pay (F9)' })).toBeDisabled()
  const search = page.getByLabel('Scan or search products')
  for (const qty of ['1', '2']) {
    await search.fill(barcode)
    await search.press('Enter')
    await expect(page.getByLabel('Quantity for Checkout milk')).toHaveValue(qty)
  }
  await expect(page.getByRole('button', { name: 'Pay (F9)' })).toBeEnabled()
  await search.press('F9')
  const dialog = page.getByRole('dialog')
  const cash = dialog.getByLabel('Cash received (TZS)')
  await expect(cash).toBeFocused()
  await cash.fill('5000')
  await cash.press('Escape')
  await expect(search).toBeFocused()
  await search.press('F9')
  await cash.fill('5000')
  const checkouts: string[] = []
  page.on('request', (request) => {
    if (request.url().endsWith('/api/sales/checkout') && request.method() === 'POST') checkouts.push(request.postData()!)
  })
  await dialog.getByRole('button', { name: 'Complete sale (Enter)' }).dblclick()
  await expect(dialog.getByRole('heading', { name: 'Sale complete' })).toBeVisible()
  await expect(dialog.locator('.checkout-sale-number')).toHaveText(/\w+-\d{6}/)
  await expect(dialog.locator('.checkout-change')).toHaveText('Change dueTZS 2,700')
  await expect(dialog.locator('.checkout-summary')).toContainText('Cash receivedTZS 5,000')
  expect(checkouts).toHaveLength(1)
  expect(await page.evaluate(() => sessionStorage.getItem('pos.checkout'))).toBeNull()
  await page.keyboard.press('Enter')
  await expect(page.getByText('Your cart is empty', { exact: true })).toBeVisible()
  await expect(search).toBeFocused()
  await search.fill(sku)
  await search.press('Enter')
  await expect(page.getByRole('list', { name: 'Product results' })).toContainText('8 piece in stock')
  await closeTill(page)
  await page.getByRole('button', { name: 'Sign out' }).click()
  await page.getByLabel('Username or phone').fill(owner)
  await page.getByLabel('Password', { exact: true }).fill(ownerPassword)
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Sign out' })).toBeVisible()
  const stock = await page.request.get('/api/inventory/stock', { params: { q: sku } })
  expect(stock.ok()).toBeTruthy()
  expect((await stock.json()).results.find((row: { product: number }) => row.product === product.id).qty).toBe('8.000')
})
