import { expect, test } from '@playwright/test'
import { closeTill } from './till'

test.afterEach(({ page }) => closeTill(page))

const owner = process.env.E2E_OWNER ?? 'owner'
const ownerPassword = process.env.E2E_OWNER_PASSWORD ?? 'owner-pass-1234'

test('cashier splits mobile money and cash, then three methods, with cash change and recorded references', async ({ page }) => {
  await page.addInitScript(() => { window.print = () => {} })
  const unique = Date.now()
  const cashier = `split${unique}`
  const password = 'Till-pass-2026!'
  const barcode = `288${unique}`
  await page.goto('/sell')
  await page.getByLabel('Username or phone').fill(owner)
  await page.getByLabel('Password', { exact: true }).fill(ownerPassword)
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Sign out' })).toBeVisible()
  const csrf = (await page.context().cookies()).find((cookie) => cookie.name === 'csrftoken')!.value
  const headers = { 'X-CSRFToken': csrf }
  const methodsResponse = await page.request.get('/api/store/payment-methods')
  expect(methodsResponse.ok()).toBeTruthy()
  const methods: { id: number; type: string; is_active: boolean }[] = await methodsResponse.json()
  for (const method of methods.filter((method) => ['cash', 'mobile_money', 'card'].includes(method.type))) {
    const enabled = await page.request.patch(`/api/store/payment-methods/${method.id}`, { headers, data: { is_active: true } })
    expect(enabled.ok(), await enabled.text()).toBeTruthy()
  }
  const units: { id: number; code: string }[] = await (await page.request.get('/api/units')).json()
  const productResponse = await page.request.post('/api/products', {
    headers,
    data: { name: 'Split payment item', sku: `SPLIT-${unique}`, unit: units.find((unit) => unit.code === 'piece')!.id,
      retail_price: '10000.00', last_cost: '0.00', tax_category: 'standard', barcodes: [barcode] },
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
  expect(till, 'Provision a spare till in the local test DB before running payments.').toBeDefined()
  await page.getByRole('combobox', { name: 'Till', exact: true }).selectOption(String(till!.id))
  await page.getByLabel('Opening float (TZS)').fill('50000')
  await page.getByRole('button', { name: 'Open register', exact: true }).click()

  for (const threeMethods of [false, true]) {
    const search = page.getByLabel('Scan or search products')
    await search.fill(barcode)
    await search.press('Enter')
    await expect(page.getByLabel('Quantity for Split payment item')).toHaveValue('1')
    await expect(page.getByRole('button', { name: 'Pay (F9)' })).toBeEnabled()
    await search.press('F9')
    const dialog = page.getByRole('dialog')
    await expect(dialog.getByRole('combobox', { name: 'Method' })).toBeEnabled()
    await expect(dialog.locator('.checkout-due')).toHaveText('Total dueTZS 10,000')
    await dialog.getByRole('combobox', { name: 'Method' }).selectOption('mobile_money')
    const mobile = dialog.getByRole('group', { name: 'Payment 1' })
    await mobile.getByLabel('Amount (TZS)').fill('6000')
    await dialog.getByRole('button', { name: 'Complete sale (Enter)' }).click()
    await expect(mobile.getByText('Enter the payment reference.', { exact: true })).toBeVisible()
    await mobile.getByLabel('M-Pesa / Lipa Namba ref (required)').fill('MP123')
    await expect(dialog.locator('.checkout-balance')).toHaveText('Remaining balanceTZS 4,000')
    await dialog.getByRole('button', { name: 'Add payment' }).click()
    await dialog.getByLabel('Cash received (TZS)').fill(threeMethods ? '3000' : '5000')
    if (threeMethods) {
      await dialog.getByRole('button', { name: 'Add payment' }).click()
      const card = dialog.getByRole('group', { name: 'Payment 3' })
      await card.getByRole('combobox', { name: 'Method' }).selectOption('card')
      await card.getByLabel('Amount (TZS)').fill('2000')
      await card.getByLabel('Card reference (required)').fill('CARD123')
    }
    await expect(dialog.locator('.checkout-balance')).toHaveText('Remaining balanceTZS 0')
    const response = page.waitForResponse((response) => response.url().endsWith('/api/sales/checkout') && response.request().method() === 'POST')
    await dialog.getByRole('button', { name: 'Complete sale (Enter)' }).click()
    const completed = await response
    expect(completed.ok(), await completed.text()).toBeTruthy()
    const sale = await completed.json()
    expect(sale.payments).toHaveLength(threeMethods ? 3 : 2)
    await expect(dialog.getByRole('heading', { name: 'Sale complete' })).toBeVisible()
    await expect(dialog.locator('.checkout-change')).toHaveText('Change dueTZS 1,000')
    await expect(dialog.locator('.checkout-summary')).toContainText('Mobile moneymanually recordedMP123')
    const receiptResponse = await page.request.get(`/api/sales/${sale.id}/receipt`)
    expect(receiptResponse.ok()).toBeTruthy()
    const receipt = await receiptResponse.json()
    expect(receipt.payments).toContainEqual(expect.objectContaining({ method: 'mobile_money', reference: 'MP123', manually_recorded: true }))
    await expect(dialog.getByRole('button', { name: 'New sale (Enter)' })).toBeFocused()
    await page.keyboard.press('Enter')
    await expect(search).toBeFocused()
    await expect(page.getByText('Your cart is empty', { exact: true })).toBeVisible()
  }
})
