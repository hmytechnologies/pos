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

test('cashier opens, sells, closes short with a manager PIN and prints the closing summary', async ({ page }) => {
  await page.addInitScript(() => {
    const printWindow = window as Window & { __printed: number }
    printWindow.__printed = 0
    window.print = () => { printWindow.__printed++ }
  })
  const unique = Date.now()
  const password = 'Till-pass-2026!'
  const cashier = `close-cashier-${unique}`
  const manager = `close-manager-${unique}`
  const barcode = `388${unique}`
  await page.goto('/login')
  await signIn(page, process.env.E2E_OWNER ?? 'owner', process.env.E2E_OWNER_PASSWORD ?? 'owner-pass-1234')
  const headers = await csrfHeaders(page)
  const settings = await (await page.request.get('/api/store/settings')).json()
  expect(Number(settings.variance_threshold), 'This flow expects the default 1,000 TZS variance threshold.').toBe(1000)
  const units: { id: number; code: string }[] = await (await page.request.get('/api/units')).json()
  const productResponse = await page.request.post('/api/products', {
    headers, data: { name: 'Close flow item', sku: `CLOSE-${unique}`, unit: units.find((unit) => unit.code === 'piece')!.id,
      retail_price: '2500.00', last_cost: '0.00', tax_category: 'standard', barcodes: [barcode] },
  })
  expect(productResponse.ok(), await productResponse.text()).toBeTruthy()
  const product = await productResponse.json()
  const opening = await page.request.post('/api/inventory/opening-stock', { headers, data: { product: product.id, qty: '10' } })
  expect(opening.ok(), await opening.text()).toBeTruthy()
  for (const user of [{ username: cashier, role: 'cashier' }, { username: manager, role: 'manager' }]) {
    const created = await page.request.post('/api/users', { headers, data: { ...user, password } })
    expect(created.ok(), await created.text()).toBeTruthy()
  }
  await signIn(page, manager, password)
  const pinSet = await page.request.post('/api/auth/pin', { headers: await csrfHeaders(page), data: { pin: '581024', password } })
  expect(pinSet.ok(), await pinSet.text()).toBeTruthy()

  await signIn(page, cashier, password)
  await page.goto('/sell')
  const tills: { id: number; in_use: boolean }[] = await (await page.request.get('/api/registers')).json()
  const till = tills.find((candidate) => !candidate.in_use)
  expect(till, 'Provision a spare till in the local test DB before running the close flow.').toBeDefined()
  await page.getByRole('combobox', { name: 'Till', exact: true }).selectOption(String(till!.id))
  await page.getByLabel('Opening float (TZS)').fill('50000')
  await page.getByRole('button', { name: 'Open register', exact: true }).click()
  const search = page.getByLabel('Scan or search products')
  for (const qty of ['1', '2']) {
    await search.fill(barcode)
    await search.press('Enter')
    await expect(page.getByLabel('Quantity for Close flow item')).toHaveValue(qty)
  }
  await page.getByRole('button', { name: 'Pay (F9)' }).click()
  await page.getByRole('dialog', { name: 'Payment' }).getByLabel('Cash received (TZS)').fill('10000')
  await page.getByRole('dialog', { name: 'Payment' }).getByRole('button', { name: 'Complete sale (Enter)' }).click()
  await expect(page.getByRole('dialog').getByRole('heading', { name: 'Sale complete' })).toBeVisible()
  await page.keyboard.press('Enter')

  // Float 50,000 + cash 10,000 - change 5,000 = 55,000 expected.
  await page.getByRole('link', { name: 'X-report' }).click()
  await expect(page.getByRole('heading', { name: 'X-report', level: 1 })).toBeVisible()
  const drawer = page.locator('.register-section').filter({ has: page.getByRole('heading', { name: 'Cash drawer' }) })
  await expect(drawer).toContainText('TZS 55,000')
  await expect(page.getByRole('region', { name: 'Payment method totals' })).toContainText('5,000')

  await page.getByRole('link', { name: 'Close register' }).click()
  await page.getByLabel('Counted cash (TZS)').fill('53000')
  await page.getByLabel('Counted cash (TZS)').blur()
  const reconciliation = page.getByLabel('Cash reconciliation')
  await expect(reconciliation).toContainText('Variance · Short')
  await expect(reconciliation).toContainText('TZS -2,000')
  await page.getByLabel('Variance note (required)').fill('Change given twice by mistake')
  await page.getByRole('button', { name: 'Close register', exact: true }).click()
  const approval = page.getByRole('dialog', { name: 'Manager approval' })
  await expect(approval.getByText('Note: Change given twice by mistake')).toBeVisible()
  await approval.getByLabel('Approver').selectOption({ label: manager })
  await approval.getByLabel('Manager PIN').fill('581024')
  const closed = page.waitForResponse((response) => /\/api\/register-sessions\/\d+\/close$/.test(response.url()) && response.ok())
  await approval.getByRole('button', { name: 'Approve and close register' }).click()
  const detail = await (await closed).json()
  expect([detail.status, detail.expected_cash, detail.counted_cash, detail.variance, detail.variance_approver_username])
    .toEqual(['closed', '55000.00', '53000.00', '-2000.00', manager])
  expect(detail.summary.close_note).toBe('Change given twice by mistake')

  await expect(page.getByRole('heading', { name: 'Closing summary', level: 1 })).toBeVisible()
  await expect(page.getByText('Closed · read-only')).toBeVisible()
  // The sale's receipt may already have printed itself, depending on how fast it loaded.
  const printedCount = () => page.evaluate(() => (window as Window & { __printed: number }).__printed)
  const printsBefore = await printedCount()
  await page.getByRole('button', { name: 'Print' }).click()
  await expect.poll(printedCount).toBe(printsBefore + 1)
  await page.emulateMedia({ media: 'print' })
  const printed = page.getByRole('article', { name: 'Printed closing summary' })
  await expect(printed).toBeVisible()
  await expect(printed).toContainText('Change given twice by mistake')
  await expect(printed).toContainText(manager)
  expect(await printed.evaluate((node) => node.scrollWidth <= node.clientWidth)).toBe(true)
  await page.emulateMedia({ media: 'screen' })

  await page.getByRole('link', { name: 'Sessions', exact: true }).click()
  await expect(page.getByRole('row').filter({ hasText: cashier }).first()).toContainText('Closed')
  await page.goto('/sell')
  await expect(page.getByRole('button', { name: 'Open register', exact: true })).toBeVisible()
})
