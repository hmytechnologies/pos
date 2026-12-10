import { expect, test } from '@playwright/test'
import { closeTill } from './till'

test.afterEach(({ page }) => closeTill(page))

const owner = process.env.E2E_OWNER ?? 'owner'
const ownerPassword = process.env.E2E_OWNER_PASSWORD ?? 'owner-pass-1234'

test('cashier opens a register, scans products and sees the server VAT-inclusive quote', async ({ page }) => {
  const unique = Date.now()
  const cashier = `sell${unique}`
  const password = 'Till-pass-2026!'
  await page.goto('/sell')
  await page.getByLabel('Username or phone').fill(owner)
  await page.getByLabel('Password', { exact: true }).fill(ownerPassword)
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Sign out' })).toBeVisible()

  const csrf = (await page.context().cookies()).find((cookie) => cookie.name === 'csrftoken')!.value
  const headers = { 'X-CSRFToken': csrf }
  const unitsResponse = await page.request.get('/api/units')
  expect(unitsResponse.ok()).toBeTruthy()
  const units: { id: number; code: string }[] = await unitsResponse.json()
  const definitions = [
    { name: 'Fresh milk', price: '1150.00', tax: 'standard' },
    { name: 'Brown bread', price: '500.00', tax: 'zero_rated' },
    { name: 'Table salt', price: '200.00', tax: 'exempt' },
  ]
  const products: { name: string; barcode: string }[] = []
  for (const [index, definition] of definitions.entries()) {
    const barcode = `285${unique}${index}`
    const response = await page.request.post('/api/products', {
      headers,
      data: { name: definition.name, sku: `SELL-${unique}-${index}`, unit: units.find((unit) => unit.code === 'piece')!.id, retail_price: definition.price, last_cost: '0.00', tax_category: definition.tax, barcodes: [barcode] },
    })
    expect(response.ok(), await response.text()).toBeTruthy()
    products.push({ name: definition.name, barcode })
  }
  const created = await page.request.post('/api/users', { headers, data: { username: cashier, password, role: 'cashier' } })
  expect(created.ok(), await created.text()).toBeTruthy()
  const profile = await page.request.get('/api/store/profile')
  expect((await profile.json()).jurisdiction).toBe('ZNZ')
  await page.getByRole('button', { name: 'Sign out' }).click()
  await page.getByLabel('Username or phone').fill(cashier)
  await page.getByLabel('Password', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Sign out' })).toBeVisible()
  await page.goto('/sell')
  await expect(page.getByRole('heading', { name: 'Open register', exact: true })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Point of sale' })).toHaveCount(0)
  const tillsResponse = await page.request.get('/api/registers')
  const tills: { id: number; in_use: boolean }[] = await tillsResponse.json()
  const till = tills.find((candidate) => !candidate.in_use)
  // M5 exposes neither register creation nor session close/admin registration.
  // Repeated live-DB runs need a separately provisioned till; never steal an open session.
  test.skip(!till, 'All tills are in use: provision a test register via Django before rerunning (no register-create API).')
  await page.getByRole('combobox', { name: 'Till', exact: true }).selectOption(String(till!.id))
  await page.getByLabel('Opening float (TZS)').fill('50000')
  await page.getByRole('button', { name: 'Open register', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Point of sale' })).toBeVisible()
  const search = page.getByLabel('Scan or search products')
  const scan = async (barcode: string, name: string, qty: string) => {
    await search.fill(barcode)
    await search.press('Enter')
    await expect(page.getByLabel(`Quantity for ${name}`)).toHaveValue(qty)
    await expect(search).toBeFocused()
  }
  await scan(products[0].barcode, products[0].name, '1')
  await scan(products[0].barcode, products[0].name, '2')
  await scan(products[1].barcode, products[1].name, '1')
  await scan(products[2].barcode, products[2].name, '1')
  const cart = page.getByRole('list', { name: 'Cart' })
  await expect(cart.getByRole('listitem').filter({ hasText: products[0].name })).toContainText('TZS 2,300')
  await expect(page.getByText('Standard VAT (15%)', { exact: true })).toBeVisible()
  await expect(page.locator('.sale-total')).toHaveText('Total dueTZS 3,000')
  await expect(page.locator('.sale-breakdown').getByText('TZS 300')).toHaveCount(2)

  await search.fill('999999999999999999')
  await search.press('Enter')
  await expect(page.getByText('Not found: 999999999999999999', { exact: true })).toBeVisible()
  await expect(search).toBeFocused()
  await search.fill(`SELL-${unique}-0`)
  await search.press('Enter')
  const results = page.getByRole('list', { name: 'Product results' })
  await expect(results).toContainText('TZS 1,150')
  await expect(results).toContainText('in stock')
  await search.fill(`SELL-${unique}`)
  await search.press('Enter')
  await expect(results.getByRole('listitem')).toHaveCount(3)
  // Escape clears the search; the till goes back to browsing all products.
  await search.press('Escape')
  await expect(search).toHaveValue('')
  await expect(page.getByRole('heading', { name: 'All products' })).toBeVisible()
  await search.press('F4')
  await expect(page.getByLabel(`Quantity for ${products[2].name}`)).toBeFocused()
  await page.getByLabel(`Quantity for ${products[2].name}`).fill('2.5')
  await expect(page.getByText('Enter a positive whole quantity.')).toBeVisible()
  await page.getByLabel(`Quantity for ${products[2].name}`).fill('1')
  await search.press('F2')
  await expect(search).toBeFocused()
  await expect(page.getByRole('button', { name: 'Pay (F9)' })).toBeEnabled()
  await page.setViewportSize({ width: 390, height: 844 })
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390)
  await expect(page.locator('.sale-total')).toBeVisible()
  await page.getByRole('button', { name: 'New sale', exact: true }).click()
  await expect(page.getByText('Your cart is empty', { exact: true })).toBeVisible()
})
