import { expect, test } from '@playwright/test'

const owner = process.env.E2E_OWNER ?? 'owner'
const ownerPassword = process.env.E2E_OWNER_PASSWORD ?? 'owner-pass-1234'

test('opening stock and confirmed goods receipts update the stock ledger', async ({ page }) => {
  const unique = Date.now()
  const name = `Stock rice ${unique}`
  const supplier = `Supplier ${unique}`
  await page.goto('/stock')
  await page.getByLabel('Username or phone').fill(owner)
  await page.getByLabel('Password', { exact: true }).fill(ownerPassword)
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Stock', exact: true })).toBeVisible()
  const csrf = (await page.context().cookies()).find((cookie) => cookie.name === 'csrftoken')!.value
  const unitsResponse = await page.request.get('/api/units')
  expect(unitsResponse.ok()).toBeTruthy()
  const units: { id: number; code: string }[] = await unitsResponse.json()
  const created = await page.request.post('/api/products', {
    headers: { 'X-CSRFToken': csrf },
    data: { name, sku: `STOCK-${unique}`, unit: units.find((unit) => unit.code === 'piece')!.id, retail_price: '1500.00', last_cost: '900.00', min_stock: '5.000', tax_category: 'standard' },
  })
  expect(created.ok(), await created.text()).toBeTruthy()

  await page.getByRole('link', { name: 'Opening stock', exact: true }).click()
  await page.getByLabel('Search product', { exact: true }).fill(name)
  await page.getByRole('combobox', { name: 'Product', exact: true }).selectOption({ label: `${name} / STOCK-${unique} / piece` })
  await page.getByLabel('Opening quantity').fill('50')
  await page.getByRole('button', { name: 'Record opening stock' }).click()
  await expect(page.getByRole('status').filter({ hasText: 'Opening stock recorded.' })).toBeVisible()
  await page.getByRole('link', { name: 'View stock' }).click()
  await page.getByLabel('Search stock').fill(name)
  await page.getByRole('button', { name: 'Search', exact: true }).click()
  let stockRow = page.getByRole('row').filter({ hasText: name })
  await expect(stockRow.getByRole('cell', { name: '50', exact: true })).toBeVisible()

  await page.getByRole('link', { name: 'Receive goods' }).click()
  await page.getByLabel('Supplier name').fill(supplier)
  await page.getByLabel('Reference (optional)').fill(`DEL-${unique}`)
  await page.getByLabel('Search product (line 1)', { exact: true }).fill(name)
  await page.getByRole('combobox', { name: 'Product (line 1)', exact: true }).selectOption({ label: `${name} / STOCK-${unique} / piece` })
  await page.getByLabel('Quantity (piece, line 1)').fill('10')
  await page.getByLabel('Unit cost (TZS/piece, line 1)').fill('1000.50')
  await page.getByRole('button', { name: 'Save draft' }).click()
  await expect(page.getByRole('heading', { name: /Goods receipt #/ })).toBeVisible()
  await expect(page.getByText('Draft', { exact: true })).toBeVisible()
  const receiptUrl = page.url()
  await page.getByRole('link', { name: 'Stock on hand', exact: true }).click()
  await page.getByLabel('Search stock').fill(name)
  await page.getByRole('button', { name: 'Search', exact: true }).click()
  stockRow = page.getByRole('row').filter({ hasText: name })
  await expect(stockRow.getByRole('cell', { name: '50', exact: true })).toBeVisible()

  await page.goto(receiptUrl)
  await page.getByRole('button', { name: 'Confirm receipt' }).click()
  await expect(page.getByText(/Confirming adds every delivery quantity to stock/)).toBeVisible()
  await page.getByRole('button', { name: 'Confirm and update stock' }).click()
  await expect(page.getByText('Confirmed', { exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Confirm receipt' })).toHaveCount(0)
  await page.getByRole('link', { name: 'Stock on hand', exact: true }).click()
  await page.getByLabel('Search stock').fill(name)
  await page.getByRole('button', { name: 'Search', exact: true }).click()
  stockRow = page.getByRole('row').filter({ hasText: name })
  await expect(stockRow.getByRole('cell', { name: '60', exact: true })).toBeVisible()
  await expect(stockRow.getByRole('cell', { name: 'TZS 1,001', exact: true })).toBeVisible()

  await page.getByRole('link', { name: 'Movements', exact: true }).click()
  await page.getByLabel('Search product', { exact: true }).fill(name)
  await page.getByRole('combobox', { name: 'Product', exact: true }).selectOption({ label: `${name} / STOCK-${unique} / piece` })
  await page.getByRole('button', { name: 'Apply filters' }).click()
  const movements = page.getByRole('region', { name: 'Stock movements' })
  await expect(movements.getByRole('row').filter({ hasText: 'Opening stock' })).toContainText('+50')
  await expect(movements.getByRole('row').filter({ hasText: 'Goods receipt' })).toContainText('+10')
  await page.setViewportSize({ width: 390, height: 844 })
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390)
  await expect(movements.getByRole('row').filter({ hasText: 'Goods receipt' })).toContainText('50 → 60')
})
