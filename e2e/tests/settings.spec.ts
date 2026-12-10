import { expect, test } from '@playwright/test'

const owner = process.env.E2E_OWNER ?? 'owner'
const ownerPassword = process.env.E2E_OWNER_PASSWORD ?? 'owner-pass-1234'

test('owner saves the store profile and switches the jurisdiction tax table', async ({ page }) => {
  await page.goto('/settings')
  await page.getByLabel('Username or phone').fill(owner)
  await page.getByLabel('Password', { exact: true }).fill(ownerPassword)
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Business details' })).toBeVisible()

  const response = await page.request.get('/api/store/profile')
  expect(response.ok()).toBeTruthy()
  const original = await response.json()
  const tradingName = `Retail POS ${Date.now()}`
  const csrf = (await page.context().cookies()).find((cookie) => cookie.name === 'csrftoken')?.value
  expect(csrf).toBeTruthy()
  try {
    await page.getByLabel('Trading name').fill(tradingName)
    await page.getByRole('button', { name: 'Save changes' }).click()
    await expect(page.getByRole('status').filter({ hasText: 'Store profile saved' })).toBeVisible()
    await page.reload()
    await expect(page.getByLabel('Trading name')).toHaveValue(tradingName)

    for (const [jurisdiction, rate] of [['TZ_MAINLAND', '18%'], ['ZNZ', '15%']] as const) {
      await page.getByLabel('Store jurisdiction').selectOption(jurisdiction)
      await page.getByRole('button', { name: 'Save changes' }).click()
      await expect(page.getByRole('status').filter({ hasText: 'Store profile saved' })).toBeVisible()
      await page.getByRole('link', { name: 'Tax rates', exact: true }).click()
      await expect(page.getByLabel('View jurisdiction')).toHaveValue(jurisdiction)
      const standard = page.getByRole('row').filter({ has: page.getByRole('rowheader', { name: 'Standard', exact: true }) }).filter({ hasText: 'Current' })
      await expect(standard).toHaveCount(1)
      await expect(standard).toContainText(rate)
      await page.getByRole('link', { name: 'Store profile', exact: true }).click()
    }
    await expect(page.getByText('Not configured', { exact: true })).toBeVisible()
  } finally {
    const restored = await page.request.patch('/api/store/profile', {
      headers: { 'X-CSRFToken': csrf! },
      data: { trading_name: original.trading_name, jurisdiction: original.jurisdiction },
    })
    expect(restored.ok()).toBeTruthy()
  }
})

test('receipt and till preferences and payment activation persist, with server validation', async ({ page }) => {
  await page.goto('/settings')
  await page.getByLabel('Username or phone').fill(owner)
  await page.getByLabel('Password', { exact: true }).fill(ownerPassword)
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Business details' })).toBeVisible()
  await page.getByLabel('TIN', { exact: true }).fill('123')
  await page.getByRole('button', { name: 'Save changes' }).click()
  await expect(page.getByRole('textbox', { name: /^TIN/ })).toHaveAttribute('aria-invalid', 'true')

  await page.getByRole('link', { name: 'Receipt and till' }).click()
  const settingsResponse = await page.request.get('/api/store/settings')
  const methodsResponse = await page.request.get('/api/store/payment-methods')
  expect(settingsResponse.ok()).toBeTruthy()
  expect(methodsResponse.ok()).toBeTruthy()
  const original = await settingsResponse.json()
  const [method] = await methodsResponse.json()
  const csrf = (await page.context().cookies()).find((cookie) => cookie.name === 'csrftoken')?.value
  expect(csrf).toBeTruthy()
  try {
    await page.getByLabel('Receipt header').fill('Retail POS test receipt')
    await page.getByLabel('Receipt footer').fill('Thank you.')
    await page.getByLabel('Lipa Namba').fill('123456')
    await page.getByLabel('Cashier discount limit (%)').fill('2.50')
    await page.getByLabel('Variance threshold (TZS)').fill('2500.00')
    await page.getByLabel('Allow negative stock').setChecked(!original.allow_negative_stock)
    await page.getByRole('button', { name: 'Save changes' }).click()
    await expect(page.getByRole('status').filter({ hasText: 'Receipt and till settings saved' })).toBeVisible()
    await page.reload()
    await expect(page.getByLabel('Receipt header')).toHaveValue('Retail POS test receipt')
    await expect(page.getByLabel('Cashier discount limit (%)')).toHaveValue('2.50')
    await expect(page.getByLabel('Variance threshold (TZS)')).toHaveValue('2500.00')

    const payment = page.getByLabel(method.name, { exact: true })
    const patched = page.waitForResponse((response) => response.url().endsWith(`/api/store/payment-methods/${method.id}`) && response.request().method() === 'PATCH')
    await payment.click()
    expect((await patched).ok()).toBeTruthy()
    await expect(payment).toBeEnabled()
    await expect(payment).toBeChecked({ checked: !method.is_active })
    await page.reload()
    await expect(page.getByLabel(method.name, { exact: true })).toBeChecked({ checked: !method.is_active })
    await page.setViewportSize({ width: 390, height: 844 })
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390)
  } finally {
    const headers = { 'X-CSRFToken': csrf! }
    const restoredSettings = await page.request.patch('/api/store/settings', { headers, data: original })
    const restoredMethod = await page.request.patch(`/api/store/payment-methods/${method.id}`, { headers, data: { is_active: method.is_active } })
    expect(restoredSettings.ok()).toBeTruthy()
    expect(restoredMethod.ok()).toBeTruthy()
  }
})

test('owner schedules, edits and deletes a future tax rate', async ({ page }) => {
  await page.goto('/settings/tax')
  await page.getByLabel('Username or phone').fill(owner)
  await page.getByLabel('Password', { exact: true }).fill(ownerPassword)
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  await expect(page.getByLabel('View jurisdiction')).toBeVisible()
  // A run that failed before its delete step leaves a scheduled rate, and a new rate must
  // start after every scheduled one, so remove leftovers first.
  const csrf = (await page.context().cookies()).find((cookie) => cookie.name === 'csrftoken')!.value
  const rates: { id: number; category: string; effective_from: string }[] =
    await (await page.request.get('/api/tax/rates?jurisdiction=TZ_MAINLAND')).json()
  const today = new Date().toISOString().slice(0, 10)
  for (const leftover of rates.filter((rate) => rate.category === 'special' && rate.effective_from > today)) {
    const deleted = await page.request.delete(`/api/tax/rates/${leftover.id}`, { headers: { 'X-CSRFToken': csrf } })
    expect(deleted.ok(), await deleted.text()).toBeTruthy()
  }
  await page.reload()
  await page.getByLabel('View jurisdiction').selectOption('TZ_MAINLAND')
  // A unique far-future day keeps reruns from overlapping a rate left by an earlier run.
  const day = new Date(Date.UTC(2090, 0, 1) + (Date.now() % 3000) * 86_400_000)
  const shown = `${String(day.getUTCDate()).padStart(2, '0')}/${String(day.getUTCMonth() + 1).padStart(2, '0')}/${day.getUTCFullYear()}`
  const row = page.getByRole('row').filter({ hasText: shown }).filter({ hasText: 'Scheduled' })

  await page.getByLabel('Category').selectOption('special')
  await page.getByLabel('Rate (%)').fill('12')
  await page.getByLabel('Effective from (DD/MM/YYYY)').fill(shown)
  await page.getByRole('button', { name: 'Add rate' }).click()
  await expect(row).toContainText('12%')

  await row.getByRole('button', { name: /^Edit Special rate/ }).click()
  await page.getByLabel('Rate (%)').fill('13')
  await page.getByRole('button', { name: 'Save rate' }).click()
  await expect(row).toContainText('13%')

  await row.getByRole('button', { name: /^Delete Special rate/ }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Delete rate' }).click()
  await expect(row).toHaveCount(0)
})
