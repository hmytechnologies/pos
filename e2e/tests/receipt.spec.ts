import { expect, test } from '@playwright/test'
import { closeTill } from './till'

test.afterEach(({ page }) => closeTill(page))

const owner = process.env.E2E_OWNER ?? 'owner'
const ownerPassword = process.env.E2E_OWNER_PASSWORD ?? 'owner-pass-1234'
const productName = 'Fresh whole milk in a returnable glass bottle from the local dairy, 1 litre'

test('prints a sale once and shows an audited COPY within 80mm without overflow', async ({ page }) => {
  await page.addInitScript(() => {
    const receiptWindow = window as Window & { __printed: number }
    receiptWindow.__printed = 0
    window.print = () => { receiptWindow.__printed++ }
  })
  const unique = Date.now()
  const cashier = `receipt${unique}`
  const password = 'Till-pass-2026!'
  const sku = `RCPT-${unique}`
  const barcode = `287${unique}`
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
    data: { name: productName, sku, unit: units.find((unit) => unit.code === 'piece')!.id,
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
  expect(till, 'Provision a spare till in the local test DB before running receipts.').toBeDefined()
  await page.getByRole('combobox', { name: 'Till', exact: true }).selectOption(String(till!.id))
  await page.getByLabel('Opening float (TZS)').fill('50000')
  await page.getByRole('button', { name: 'Open register', exact: true }).click()
  const search = page.getByLabel('Scan or search products')
  await search.fill(barcode)
  await search.press('Enter')
  await expect(page.getByLabel(`Quantity for ${productName}`)).toHaveValue('1')
  await expect(page.getByRole('button', { name: 'Pay (F9)' })).toBeEnabled()
  await search.press('F9')
  const dialog = page.getByRole('dialog')
  await dialog.getByLabel('Cash received (TZS)').fill('5000')
  const completed = page.waitForResponse((response) => response.url().endsWith('/api/sales/checkout') && response.request().method() === 'POST')
  await dialog.getByRole('button', { name: 'Complete sale (Enter)' }).click()
  const sale = await (await completed).json()
  await expect(dialog.getByRole('heading', { name: 'Sale complete' })).toBeVisible()
  await expect.poll(() => page.evaluate(() => (window as Window & { __printed: number }).__printed)).toBe(1)
  await expect(dialog.getByRole('button', { name: 'Print receipt' })).toBeEnabled()
  await expect(dialog.getByRole('button', { name: 'New sale (Enter)' })).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(search).toBeFocused()
  await expect(page.getByText('Your cart is empty', { exact: true })).toBeVisible()

  let reprints = 0
  page.on('request', (request) => {
    if (request.url().endsWith(`/api/sales/${sale.id}/receipt/reprint`) && request.method() === 'POST') reprints++
  })
  await page.goto(`/receipts/${sale.id}?copy=1`)
  const receipt = page.locator('.receipt')
  await expect(receipt.getByText('COPY', { exact: true })).toBeVisible()
  await expect(receipt.getByText('NOT A FISCAL RECEIPT', { exact: true })).toHaveCount(2)
  await expect(receipt.getByText(productName, { exact: true })).toBeVisible()
  await page.setViewportSize({ width: 302, height: 1000 })
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(302)
  expect(await receipt.evaluate((element) => element.getBoundingClientRect().width)).toBeLessThanOrEqual(302)
  await expect(receipt).toHaveScreenshot('receipt-80mm.png', {
    mask: [receipt.locator('[data-receipt-sale]'), receipt.locator('[data-receipt-issued]'), receipt.locator('[data-receipt-cashier]')],
  })
  await page.emulateMedia({ media: 'print' })
  await expect(page.getByRole('button', { name: 'Print', exact: true })).toBeHidden()
  await expect(page.getByRole('link', { name: 'Back to till' })).toBeHidden()
  await expect(page.getByRole('complementary', { name: 'Main navigation' })).toBeHidden()
  await expect(receipt).toBeVisible()
  expect(reprints).toBe(1)
})
