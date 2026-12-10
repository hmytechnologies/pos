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

test('cashier holds a sale with F8, then resumes it once with a deactivated line dropped and stock untouched', async ({ page, browser }) => {
  const unique = Date.now()
  const password = 'Till-pass-2026!'
  const cashier = `hold-cashier-${unique}`
  const owner = await (await browser.newContext({ baseURL: test.info().project.use.baseURL })).newPage()
  await signIn(owner, process.env.E2E_OWNER ?? 'owner', process.env.E2E_OWNER_PASSWORD ?? 'owner-pass-1234')
  const headers = await csrfHeaders(owner)
  const units: { id: number; code: string }[] = await (await owner.request.get('/api/units')).json()
  const products: { id: number; name: string; barcode: string }[] = []
  for (const [index, name] of ['Hold sugar', 'Hold soap'].entries()) {
    const barcode = `39${index}${unique}`
    const response = await owner.request.post('/api/products', {
      headers, data: { name, sku: `HOLD-${unique}-${index}`, unit: units.find((unit) => unit.code === 'piece')!.id,
        retail_price: '2500.00', last_cost: '0.00', tax_category: 'standard', barcodes: [barcode] },
    })
    expect(response.ok(), await response.text()).toBeTruthy()
    const product = await response.json()
    expect((await owner.request.post('/api/inventory/opening-stock', { headers, data: { product: product.id, qty: '10' } })).ok()).toBeTruthy()
    products.push({ id: product.id, name, barcode })
  }
  const created = await owner.request.post('/api/users', { headers, data: { username: cashier, role: 'cashier', password } })
  expect(created.ok(), await created.text()).toBeTruthy()

  await page.goto('/login')
  await signIn(page, cashier, password)
  await page.goto('/sell')
  const tills: { id: number; in_use: boolean }[] = await (await page.request.get('/api/registers')).json()
  const till = tills.find((candidate) => !candidate.in_use)
  expect(till, 'Provision a spare till in the local test DB before running the hold flow.').toBeDefined()
  await page.getByRole('combobox', { name: 'Till', exact: true }).selectOption(String(till!.id))
  await page.getByLabel('Opening float (TZS)').fill('50000')
  await page.getByRole('button', { name: 'Open register', exact: true }).click()
  const search = page.getByLabel('Scan or search products')
  for (const [product, qty] of [[products[0], '1'], [products[0], '2'], [products[1], '1']] as const) {
    await search.fill(product.barcode)
    await search.press('Enter')
    await expect(page.getByLabel(`Quantity for ${product.name}`)).toHaveValue(qty)
  }

  const held = page.waitForResponse((response) => response.url().endsWith('/api/held-carts') && response.request().method() === 'POST')
  await page.keyboard.press('F8')
  const heldCart = await (await held).json()
  expect(heldCart.lines.map((line: { product: number; qty: string }) => [line.product, line.qty]))
    .toEqual([[products[0].id, '2.000'], [products[1].id, '1.000']])
  await expect(page.getByText(`Sale #${heldCart.id} held. Current sale cleared.`)).toBeVisible()
  await expect(page.getByLabel('Quantity for Hold sugar')).toHaveCount(0)
  const stock = async () => (await (await owner.request.get(`/api/inventory/stock?q=HOLD-${unique}`)).json()).results.map((row: { qty: string }) => row.qty)
  expect(await stock()).toEqual(['10.000', '10.000'])

  // The soap is withdrawn while the sale is on hold.
  const deactivated = await owner.request.patch(`/api/products/${products[1].id}`, { headers, data: { is_active: false } })
  expect(deactivated.ok(), await deactivated.text()).toBeTruthy()

  // Holding opens the held list so the cashier sees where the sale went.
  await expect(page.getByRole('button', { name: /^Held sales/ })).toHaveAttribute('aria-expanded', 'true')
  const row = page.locator('#held-list').getByRole('row').filter({ hasText: `#${heldCart.id}` })
  await expect(row).toContainText('2 items')
  await expect(row).toContainText(cashier)
  const resumed = page.waitForResponse((response) => response.url().endsWith(`/api/held-carts/${heldCart.id}/resume`))
  await row.getByRole('button', { name: `Resume held sale ${heldCart.id}` }).click()
  expect((await resumed).status()).toBe(200)
  await expect(page.getByLabel('Quantity for Hold sugar')).toHaveValue('2')
  await expect(page.getByLabel('Quantity for Hold soap')).toHaveCount(0)
  await expect(page.getByRole('region', { name: 'Items not restored' })).toContainText('Hold soap')
  await expect(page.getByText(`Sale #${heldCart.id} resumed at current prices and tax rates.`)).toBeVisible()

  // A second resume of the same cart loses.
  const again = await page.request.post(`/api/held-carts/${heldCart.id}/resume`, { headers: await csrfHeaders(page) })
  expect(again.status()).toBe(409)
  // The stock list leaves out the deactivated soap; the sugar is still untouched.
  expect(await stock()).toEqual(['10.000'])
  await owner.context().close()
})
