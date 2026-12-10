import { expect, test, type Page } from '@playwright/test'

async function signIn(page: Page, identifier: string, password: string) {
  await page.request.get('/api/auth/csrf')
  const csrf = (await page.context().cookies()).find((cookie) => cookie.name === 'csrftoken')!.value
  const response = await page.request.post('/api/auth/login', { headers: { 'X-CSRFToken': csrf }, data: { identifier, password } })
  expect(response.ok(), await response.text()).toBeTruthy()
}

test('owner previews a CSV with row errors, imports the valid rows and their opening stock', async ({ page }) => {
  const unique = Date.now()
  const csv = [
    '﻿sku,name,barcodes,category,unit,retail_price,cost,tax_category,min_stock,opening_qty',
    `IMP-${unique}-1,Import sugar,387${unique}1,Import test,piece,2500,2000,standard,5,12`,
    `IMP-${unique}-2,Import rice,,Import test,kg,3200,2800,zero_rated,10.5,25.250`,
    `IMP-${unique}-3,Soap,,Import test,piece,900,700,standard,0,`,
    `IMP-${unique}-3,Duplicate soap,,Import test,piece,900,700,standard,0,`,
    `IMP-${unique}-4,Bad unit,,Import test,crate,1000,800,standard,0,`,
    `IMP-${unique}-5,Bad price,,Import test,piece,abc,800,standard,0,`,
    `IMP-${unique}-6,Half piece,,Import test,piece,1000,800,standard,0,1.5`,
  ].join('\r\n')
  await page.goto('/login')
  await signIn(page, process.env.E2E_OWNER ?? 'owner', process.env.E2E_OWNER_PASSWORD ?? 'owner-pass-1234')
  await page.goto('/products')
  await page.getByRole('link', { name: 'Import CSV' }).click()

  const download = page.waitForEvent('download')
  await page.getByRole('button', { name: 'Download Excel template' }).click()
  expect((await download).suggestedFilename()).toBe('products-template.xlsx')

  await page.locator('input[type="file"]').setInputFiles({ name: 'products.csv', mimeType: 'text/csv', buffer: Buffer.from(csv) })
  let confirms = 0
  page.on('request', (request) => { if (request.url().endsWith('/api/products/import/confirm')) confirms++ })
  await page.getByRole('button', { name: 'Preview file' }).click()

  // A SKU repeated in the file flags every row that has it (rows 4 and 5).
  const errors = page.getByRole('region', { name: 'Row errors' })
  for (const row of ['4', '5', '6', '7', '8']) await expect(errors.getByRole('row').filter({ has: page.getByRole('cell', { name: row, exact: true }) }).first()).toBeVisible()
  await expect(page.getByRole('region', { name: 'Valid products' }).getByRole('row')).toHaveCount(3)
  expect(confirms, 'Previewing must not import anything.').toBe(0)

  const confirmed = page.waitForResponse((response) => response.url().endsWith('/api/products/import/confirm') && response.status() === 201)
  await page.getByRole('button', { name: 'Import 2 products' }).click()
  const result = await (await confirmed).json()
  expect([result.created_count, result.skipped_count, result.opening_movements]).toEqual([2, 5, 2])
  await expect(page.getByRole('heading', { name: 'Import complete: 2 products created' })).toBeVisible()
  await expect(page.getByRole('region', { name: 'Created products' }).getByRole('row')).toHaveCount(3)

  await page.getByRole('link', { name: `Open product IMP-${unique}-1` }).click()
  await expect(page.getByRole('heading', { name: 'Import sugar' })).toBeVisible()
  const stock = await (await page.request.get(`/api/inventory/stock?q=IMP-${unique}`)).json()
  expect(Object.fromEntries(stock.results.map((row: { sku: string; qty: string }) => [row.sku, row.qty])))
    .toEqual({ [`IMP-${unique}-1`]: '12.000', [`IMP-${unique}-2`]: '25.250' })
})
