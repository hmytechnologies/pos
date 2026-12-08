import { expect, test } from '@playwright/test'

// Needs an owner in the backend: E2E_OWNER / E2E_OWNER_PASSWORD (create with `manage.py create_owner`).
const owner = process.env.E2E_OWNER ?? 'owner'
const ownerPassword = process.env.E2E_OWNER_PASSWORD ?? 'owner-pass-1234'

async function signIn(page: import('@playwright/test').Page, identifier: string, password: string) {
  if (!page.url().includes('/login')) await page.goto('/login')
  await page.getByLabel('Username or phone').fill(identifier)
  await page.getByLabel('Password').fill(password)
  await page.getByRole('button', { name: 'Sign in' }).click()
}

test('a wrong password shows "Invalid credentials"', async ({ page }) => {
  await signIn(page, owner, 'wrong-password')
  await expect(page.getByRole('alert')).toHaveText('Invalid credentials')
  await expect(page).toHaveURL(/\/login/)
})

test('owner creates a cashier, who signs in without the Users menu', async ({ page }) => {
  const cashier = `cashier${Date.now()}`
  const password = 'Till-pass-2026!'

  await page.goto('/users')
  await expect(page).toHaveURL(/\/login\?redirect=%2Fusers/) // signed out → login, then back
  await signIn(page, owner, ownerPassword)
  await expect(page.getByRole('heading', { name: 'Users' })).toBeVisible()

  await page.getByRole('link', { name: 'Add user' }).click()
  await page.getByLabel('Username').fill(cashier)
  await page.getByLabel('Password').fill(password)
  await page.getByRole('button', { name: 'Create user' }).click()
  await expect(page.getByRole('heading', { name: cashier })).toBeVisible()

  await page.getByRole('button', { name: 'Sign out' }).click()
  await expect(page).toHaveURL(/\/login/)
  await signIn(page, cashier, password)
  await expect(page.getByRole('heading', { name: `Welcome, ${cashier}` })).toBeVisible()
  await expect(page.getByRole('link', { name: 'Users' })).toHaveCount(0)

  await page.goto('/users') // typed URL: sent home, not shown the screen
  await expect(page).toHaveURL(/\/$/)
  await page.setViewportSize({ width: 390, height: 844 })
  const navigation = page.getByRole('complementary', { name: 'Main navigation' })
  expect(await navigation.evaluate(element => element.getBoundingClientRect().height)).toBeLessThan(100)
  await expect(page.getByRole('heading', { name: `Welcome, ${cashier}` })).toBeVisible()
})
