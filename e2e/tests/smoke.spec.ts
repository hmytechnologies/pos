import { expect, test } from '@playwright/test'

test('SPA loads and reaches /api/health', async ({ page }) => {
  const health = page.waitForResponse((r) => r.url().endsWith('/api/health'))
  await page.goto('/login')
  expect((await health).status()).toBe(200)
  await expect(page).toHaveTitle('Retail POS')
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible()
  await expect(page.getByRole('status')).toHaveCount(0)
})
