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

const tzs = (amount: string) => `TZS ${Number(amount).toLocaleString('en-US', { maximumFractionDigits: 0 })}`

test('owner sees today on the dashboard, a voided sale as zero net in sales detail, and the setup checklist', async ({ page, browser }) => {
  const unique = Date.now()
  const password = 'Till-pass-2026!'
  const cashier = `report-manager-${unique}`
  await page.goto('/login')
  await signIn(page, process.env.E2E_OWNER ?? 'owner', process.env.E2E_OWNER_PASSWORD ?? 'owner-pass-1234')
  const headers = await csrfHeaders(page)
  const units: { id: number; code: string }[] = await (await page.request.get('/api/units')).json()
  const productResponse = await page.request.post('/api/products', {
    headers, data: { name: `Report item ${unique}`, sku: `REP-${unique}`, unit: units.find((unit) => unit.code === 'piece')!.id,
      retail_price: '2500.00', last_cost: '0.00', tax_category: 'standard' },
  })
  expect(productResponse.ok(), await productResponse.text()).toBeTruthy()
  const product = await productResponse.json()
  expect((await page.request.post('/api/inventory/opening-stock', { headers, data: { product: product.id, qty: '10' } })).ok()).toBeTruthy()
  const created = await page.request.post('/api/users', { headers, data: { username: cashier, role: 'manager', password } })
  expect(created.ok(), await created.text()).toBeTruthy()

  // A manager sells twice, voids one in the same session (voids need an open register), and closes the till, so the test leaves no session open.
  const till = await (await browser.newContext({ baseURL: test.info().project.use.baseURL })).newPage()
  await signIn(till, cashier, password)
  const tillHeaders = await csrfHeaders(till)
  const registers: { id: number; in_use: boolean }[] = await (await till.request.get('/api/registers')).json()
  const register = registers.find((candidate) => !candidate.in_use)
  expect(register, 'Provision a spare till in the local test DB before running the dashboard flow.').toBeDefined()
  const session = await till.request.post('/api/register-sessions', { headers: tillHeaders, data: { register: register!.id, opening_float: '50000' } })
  expect(session.ok(), await session.text()).toBeTruthy()
  const sales = []
  for (const qty of ['2', '1']) {
    const sold = await till.request.post('/api/sales/checkout', { headers: tillHeaders, data: {
      idempotency_key: crypto.randomUUID(), lines: [{ product: product.id, qty }], expected_total: `${2500 * Number(qty)}.00`, payments: [{ method: 'cash', tendered: '10000' }],
    } })
    expect(sold.ok(), await sold.text()).toBeTruthy()
    sales.push(await sold.json())
  }
  const voided = await till.request.post(`/api/sales/${sales[1].id}/void`, { headers: tillHeaders, data: { reason: 'Report test void' } })
  expect(voided.ok(), await voided.text()).toBeTruthy()
  const { id: sessionId } = await session.json()
  const { expected_cash } = await (await till.request.get(`/api/register-sessions/${sessionId}/x-report`)).json()
  const closed = await till.request.post(`/api/register-sessions/${sessionId}/close`, { headers: tillHeaders, data: { counted_cash: expected_cash } })
  expect(closed.ok(), await closed.text()).toBeTruthy()
  await till.context().close()

  // Dashboard totals are today's daily-sales totals.
  const dashboard = page.waitForResponse((response) => response.url().endsWith('/api/reports/dashboard') && response.ok())
  await page.goto('/')
  const { date, totals, top_by_value } = await (await dashboard).json()
  const daily = await (await page.request.get(`/api/reports/daily-sales?date_from=${date}&date_to=${date}`)).json()
  expect(totals).toEqual(daily.totals)
  expect(top_by_value.length).toBeGreaterThan(0)
  await expect(page.getByRole('heading', { name: 'Today at a glance' })).toBeVisible()
  const kpis = page.locator('.report-totals').first()
  for (const [label, value] of [['Net sales', totals.net], ['Gross sales', totals.gross], ['Voids', totals.voids]]) {
    await expect(kpis.locator('div').filter({ has: page.getByText(label, { exact: true }) })).toContainText(tzs(value))
  }
  await page.getByRole('button', { name: 'By value' }).click()
  await expect(page.getByRole('region', { name: 'Top products' }).getByRole('row').nth(1)).toContainText(top_by_value[0].name)

  // Sales detail for this cashier: one completed sale, one voided with zero net.
  await page.getByRole('link', { name: 'View reports' }).click()
  await page.getByRole('link', { name: 'Sales detail' }).click()
  await page.getByLabel('Cashier').selectOption({ label: cashier })
  await page.getByRole('button', { name: 'Apply filters' }).click()
  const detail = page.getByRole('region', { name: 'Sales detail' })
  await expect(detail.getByRole('row')).toHaveCount(3)
  const voidRow = detail.getByRole('row').filter({ hasText: sales[1].number })
  await expect(voidRow).toContainText('Voided')
  await expect(voidRow.locator('td.report-net')).toHaveText('0')
  await expect(detail.getByRole('row').filter({ hasText: sales[0].number }).locator('td.report-net')).toHaveText('5,000')
  await expect(page.locator('.sales-report-totals')).toContainText('TZS 5,000')
  await expect(page).toHaveURL(/tab=sales/)

  await page.getByRole('link', { name: 'Payments' }).click()
  await expect(page.getByRole('region', { name: 'Payments' }).getByRole('row').filter({ hasText: 'Cash' })).toContainText('5,000')

  // The owner reaches the checklist from the dashboard; it lists what the server reports.
  const checklist = await (await page.request.get('/api/setup-checklist')).json()
  await page.getByRole('link', { name: 'Home', exact: true }).click()
  await page.getByRole('link', { name: checklist.ready ? 'Review checklist' : 'Review setup' }).click()
  await expect(page.getByRole('heading', { name: 'Setup checklist' })).toBeVisible()
  for (const item of checklist.items) await expect(page.getByRole('heading', { name: item.title, level: 3 })).toBeVisible()
})
