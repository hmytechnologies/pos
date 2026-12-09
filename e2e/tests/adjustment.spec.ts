import { expect, test, type Page } from '@playwright/test'

async function csrfHeaders(page: Page) {
  const csrf = (await page.context().cookies()).find((cookie) => cookie.name === 'csrftoken')!.value
  return { 'X-CSRFToken': csrf }
}

async function signIn(page: Page, identifier: string, password: string) {
  await page.request.get('/api/auth/csrf')
  const response = await page.request.post('/api/auth/login', { headers: await csrfHeaders(page), data: { identifier, password } })
  expect(response.ok(), await response.text()).toBeTruthy()
}

test('stock keeper counts a product, a manager approves by PIN, and stock moved during the count is kept', async ({ page, browser }) => {
  const unique = Date.now()
  const password = 'Till-pass-2026!'
  const keeper = `adjust-keeper-${unique}`
  const manager = `adjust-manager-${unique}`
  const sku = `ADJ-${unique}`
  const owner = await (await browser.newContext({ baseURL: test.info().project.use.baseURL })).newPage()
  await signIn(owner, process.env.E2E_OWNER ?? 'owner', process.env.E2E_OWNER_PASSWORD ?? 'owner-pass-1234')
  const headers = await csrfHeaders(owner)
  const units: { id: number; code: string }[] = await (await owner.request.get('/api/units')).json()
  const productResponse = await owner.request.post('/api/products', {
    headers, data: { name: 'Adjustment flow item', sku, unit: units.find((unit) => unit.code === 'piece')!.id,
      retail_price: '2500.00', last_cost: '0.00', tax_category: 'standard', min_stock: '5' },
  })
  expect(productResponse.ok(), await productResponse.text()).toBeTruthy()
  const product = await productResponse.json()
  const opening = await owner.request.post('/api/inventory/opening-stock', { headers, data: { product: product.id, qty: '10' } })
  expect(opening.ok(), await opening.text()).toBeTruthy()
  for (const user of [{ username: keeper, role: 'stock_keeper' }, { username: manager, role: 'manager' }]) {
    const created = await owner.request.post('/api/users', { headers, data: { ...user, password } })
    expect(created.ok(), await created.text()).toBeTruthy()
  }
  await signIn(page, manager, password)
  const pinSet = await page.request.post('/api/auth/pin', { headers: await csrfHeaders(page), data: { pin: '581024', password } })
  expect(pinSet.ok(), await pinSet.text()).toBeTruthy()

  await signIn(page, keeper, password)
  await page.goto('/stock/adjustments')
  await page.getByLabel('Search product').fill(sku)
  await page.getByRole('combobox', { name: 'Product', exact: true }).selectOption({ label: `Adjustment flow item / ${sku} / piece` })
  await expect(page.getByLabel('Counted quantity (piece)')).toBeVisible()

  // While the keeper counts, the owner takes one off the shelf: 10 -> 9.
  const moved = await owner.request.post('/api/inventory/adjustments', { headers, data: { product: product.id, delta: '-1', reason: 'damage', note: 'Broken during count' } })
  expect(moved.ok(), await moved.text()).toBeTruthy()

  await page.getByLabel('Counted quantity (piece)').fill('8')
  await page.getByLabel('Reason (required)').selectOption({ label: 'Count correction' })
  const first = page.waitForRequest((request) => request.url().endsWith('/api/inventory/adjustments') && request.method() === 'POST')
  await page.getByRole('button', { name: 'Continue to manager PIN' }).click()
  expect((await first).postDataJSON()).toMatchObject({ product: product.id, counted_qty: '8', expected_qty: '10.000', approval: '' })

  const approval = page.getByRole('dialog', { name: 'Manager approval' })
  await approval.getByLabel('Approver').selectOption({ label: manager })
  await approval.getByLabel('Manager PIN').fill('581024')
  const saved = page.waitForResponse((response) => response.url().endsWith('/api/inventory/adjustments') && response.request().method() === 'POST' && response.status() === 201)
  await approval.getByRole('button', { name: /^Approve/ }).click()
  const adjustment = await (await saved).json()
  // Counted 8 against 10 at count start is -2, applied to the 9 now on hand.
  expect([adjustment.qty_before, adjustment.qty_after, adjustment.qty_delta, adjustment.approver_username])
    .toEqual(['9.000', '7.000', '-2.000', manager])
  await expect(page.getByText(`Adjustment recorded for Adjustment flow item`)).toBeVisible()
  await expect(page.getByRole('region', { name: 'Recent adjustments' })).toContainText(manager)

  await page.getByRole('link', { name: 'Low stock' }).click()
  // 7 is above the minimum of 5; take it to 4 so it shows as low, then follow its Adjust link.
  const low = await owner.request.post('/api/inventory/adjustments', { headers, data: { product: product.id, delta: '-3', reason: 'expiry' } })
  expect(low.ok(), await low.text()).toBeTruthy()
  await page.reload()
  const lowRow = page.getByRole('region', { name: 'Low stock' }).getByRole('row').filter({ hasText: sku })
  await expect(lowRow).toContainText('4')
  await lowRow.getByRole('link', { name: 'Adjust Adjustment flow item' }).click()
  await expect(page.getByLabel('Counted quantity (piece)')).toBeVisible()
  await owner.context().close()
})
