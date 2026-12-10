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

test('owner sets a wholesale price; cashier switches the sale to wholesale with F6, one line falls back to retail, and the sale stores the tier', async ({ page, browser }) => {
  const unique = Date.now()
  const password = 'Till-pass-2026!'
  const cashier = `wholesale-cashier-${unique}`
  const owner = await (await browser.newContext({ baseURL: test.info().project.use.baseURL })).newPage()
  await owner.goto('/login')
  await signIn(owner, process.env.E2E_OWNER ?? 'owner', process.env.E2E_OWNER_PASSWORD ?? 'owner-pass-1234')
  const headers = await csrfHeaders(owner)
  const units: { id: number; code: string }[] = await (await owner.request.get('/api/units')).json()
  const products: { id: number; name: string; barcode: string }[] = []
  for (const [index, [name, retail]] of [[`Wholesale rice ${unique}`, '3000.00'], [`Wholesale oil ${unique}`, '2500.00']].entries()) {
    const barcode = `48${index}${unique}`
    const response = await owner.request.post('/api/products', {
      headers, data: { name, sku: `WHS-${unique}-${index}`, unit: units.find((unit) => unit.code === 'piece')!.id,
        retail_price: retail, last_cost: '0.00', tax_category: 'standard', barcodes: [barcode] },
    })
    expect(response.ok(), await response.text()).toBeTruthy()
    const product = await response.json()
    expect((await owner.request.post('/api/inventory/opening-stock', { headers, data: { product: product.id, qty: '10' } })).ok()).toBeTruthy()
    products.push({ id: product.id, name, barcode })
  }
  const [rice, oil] = products
  const created = await owner.request.post('/api/users', { headers, data: { username: cashier, role: 'cashier', password } })
  expect(created.ok(), await created.text()).toBeTruthy()

  // Only the rice gets a wholesale price, and the change lands in price history.
  await owner.goto(`/products/${rice.id}`)
  await owner.getByLabel('Wholesale price (TZS)').fill('2400')
  await owner.getByRole('button', { name: 'Save changes' }).click()
  await expect(owner.getByRole('status').filter({ hasText: 'Product saved' })).toBeVisible()
  const change = owner.getByRole('list', { name: 'Price changes' }).getByRole('listitem').filter({ hasText: 'Wholesale price' })
  await expect(change).toContainText('Not set')
  await expect(change).toContainText('TZS 2,400')

  await page.goto('/login')
  await signIn(page, cashier, password)
  await page.goto('/sell')
  const tills: { id: number; in_use: boolean }[] = await (await page.request.get('/api/registers')).json()
  const till = tills.find((candidate) => !candidate.in_use)
  expect(till, 'Provision a spare till in the local test DB before running the wholesale flow.').toBeDefined()
  await page.getByRole('combobox', { name: 'Till', exact: true }).selectOption(String(till!.id))
  await page.getByLabel('Opening float (TZS)').fill('50000')
  await page.getByRole('button', { name: 'Open register', exact: true }).click()
  const search = page.getByLabel('Scan or search products')
  for (const product of [rice, oil]) {
    await search.fill(product.barcode)
    await search.press('Enter')
    await expect(page.getByLabel(`Quantity for ${product.name}`)).toHaveValue('1')
  }
  const line = (product: { name: string }) => page.getByRole('list', { name: 'Cart' }).getByRole('listitem').filter({ has: page.getByLabel(`Quantity for ${product.name}`) })
  await expect(line(rice)).toContainText('piece at TZS 3,000')
  await expect(page.getByRole('radio', { name: 'Retail' })).toBeChecked()

  const quoted = page.waitForResponse((response) => response.url().endsWith('/api/cart/quote') && response.request().postDataJSON().price_tier === 'wholesale')
  await search.press('F6')
  await quoted
  await expect(page.getByRole('radio', { name: 'Wholesale' })).toBeChecked()
  await expect(line(rice)).toContainText('piece at TZS 2,400')
  await expect(line(oil)).toContainText('piece at TZS 2,500')
  await expect(line(oil)).toContainText('Retail price applied')
  await expect(line(rice)).not.toContainText('Retail price applied')

  await expect(page.getByRole('button', { name: 'Pay (F9)' })).toBeEnabled()
  await search.press('F9')
  const dialog = page.getByRole('dialog')
  await dialog.getByLabel('Cash received (TZS)').fill('5000')
  const checkout = page.waitForResponse((response) => response.url().endsWith('/api/sales/checkout') && response.request().method() === 'POST')
  await dialog.getByRole('button', { name: 'Complete sale (Enter)' }).click()
  const response = await checkout
  expect(response.request().postDataJSON()).toMatchObject({ price_tier: 'wholesale', expected_total: '4900.00' })
  const sale = await response.json()
  await expect(dialog.getByRole('heading', { name: 'Sale complete' })).toBeVisible()
  await expect(dialog.locator('.checkout-change')).toHaveText('Change dueTZS 100')
  await page.keyboard.press('Enter')
  // The next sale starts at retail again.
  await expect(page.getByRole('radio', { name: 'Retail' })).toBeChecked()

  await owner.goto(`/sales/${sale.id}`)
  await expect(owner.getByText('Price tier').locator('..')).toContainText('Wholesale')
  await owner.context().close()
})
