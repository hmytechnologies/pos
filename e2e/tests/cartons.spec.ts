import { expect, test } from '@playwright/test'

const owner = process.env.E2E_OWNER ?? 'owner'
const ownerPassword = process.env.E2E_OWNER_PASSWORD ?? 'owner-pass-1234'

test('owner sets 1 carton = 24 pieces, receives 3 cartons as 72 pieces at a per-piece cost, and a later factor change keeps the receipt', async ({ page }) => {
  const unique = Date.now()
  const name = `Carton juice ${unique}`
  const sku = `CTN-${unique}`
  await page.goto('/products/new')
  await page.getByLabel('Username or phone').fill(owner)
  await page.getByLabel('Password', { exact: true }).fill(ownerPassword)
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  await page.getByLabel('Name', { exact: true }).fill(name)
  await page.getByLabel('SKU', { exact: true }).fill(sku)
  await page.getByRole('combobox', { name: 'Unit', exact: true }).selectOption({ label: 'piece' })
  await page.getByLabel('Cost (TZS)').fill('0')
  await page.getByLabel('Retail price (TZS)').fill('1500.00')
  await page.getByRole('combobox', { name: 'Purchase unit (optional)' }).selectOption({ label: 'carton' })
  const factor = page.getByLabel('Sale units per purchase unit')
  // Pieces are whole, so a fractional factor is refused before anything is sent.
  await factor.fill('24.5')
  await page.getByRole('button', { name: 'Create product' }).click()
  await expect(page.getByText('piece only allows whole quantities, so the factor must be whole.')).toBeVisible()
  await factor.fill('24')
  await expect(page.getByText('1 carton = 24 piece')).toBeVisible()
  const created = page.waitForResponse((response) => response.url().endsWith('/api/products') && response.request().method() === 'POST')
  await page.getByRole('button', { name: 'Create product' }).click()
  const product = await (await created).json()
  expect([product.purchase_unit_code, product.conversion_factor]).toEqual(['carton', '24.000'])
  await expect(page.getByRole('heading', { name, exact: true })).toBeVisible()

  await page.goto('/stock/receipts/new')
  await page.getByLabel('Supplier name').fill(`Carton supplier ${unique}`)
  await page.getByLabel('Search product (line 1)', { exact: true }).fill(sku)
  await page.getByRole('combobox', { name: 'Product (line 1)', exact: true }).selectOption({ label: `${name} / ${sku} / piece` })
  await page.getByRole('radio', { name: 'carton (purchase)' }).check()
  await page.getByLabel('Quantity (carton, line 1)').fill('3')
  await page.getByLabel('Unit cost (TZS/carton, line 1)').fill('24010')
  // 24,010 ÷ 24 = 1,000.4166… → 1,000.42 per piece.
  const preview = page.getByRole('status', { name: 'Stock preview (line 1)' })
  await expect(preview).toContainText('+72 piece')
  await expect(preview).toContainText('TZS 1,000.42')
  const saved = page.waitForResponse((response) => response.url().endsWith('/api/inventory/receipts') && response.request().method() === 'POST')
  await page.getByRole('button', { name: 'Save draft' }).click()
  expect((await saved).request().postDataJSON().lines).toEqual([{ product: product.id, qty: '3', unit_cost: '24010', in_purchase_unit: true }])
  await expect(page.getByRole('heading', { name: /Goods receipt #/ })).toBeVisible()
  await page.getByRole('button', { name: 'Confirm receipt' }).click()
  await page.getByRole('button', { name: 'Confirm and update stock' }).click()
  await expect(page.getByText('Confirmed', { exact: true })).toBeVisible()
  const receiptUrl = page.url()
  const line = page.getByRole('region', { name: 'Receipt lines' }).getByRole('row').filter({ hasText: name })
  for (const text of ['3 carton', 'TZS 24,010.00 / carton', '72 sale units', '1 carton = 24 sale units', 'TZS 1,000.42']) await expect(line).toContainText(text)

  const stock = await (await page.request.get(`/api/inventory/stock?q=${sku}`)).json()
  expect(stock.results.map((row: { qty: string }) => row.qty)).toEqual(['72.000'])
  expect((await (await page.request.get(`/api/products/${product.id}`)).json()).last_cost).toBe('1000.42')

  // A new factor applies to later receipts only.
  await page.goto(`/products/${product.id}`)
  await page.getByLabel('Sale units per purchase unit').fill('12')
  await expect(page.getByText('Past receipts keep their original conversion factor.')).toBeVisible()
  await page.getByRole('button', { name: 'Save changes' }).click()
  await expect(page.getByRole('status').filter({ hasText: 'Product saved' })).toBeVisible()
  await page.goto(receiptUrl)
  await expect(line).toContainText('72 sale units')
  await expect(line).toContainText('1 carton = 24 sale units')
})
