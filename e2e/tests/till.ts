import { expect, type Page } from '@playwright/test'

/** Closes the signed-in user's open register session at the expected cash, so test runs do not use up the local tills. */
export async function closeTill(page: Page) {
  const current = await page.request.get('/api/register-sessions/current')
  if (current.status() === 404) return
  const { id } = await current.json()
  const { expected_cash } = await (await page.request.get(`/api/register-sessions/${id}/x-report`)).json()
  const csrf = (await page.context().cookies()).find((cookie) => cookie.name === 'csrftoken')!.value
  const closed = await page.request.post(`/api/register-sessions/${id}/close`, { headers: { 'X-CSRFToken': csrf }, data: { counted_cash: expected_cash } })
  expect(closed.ok(), await closed.text()).toBeTruthy()
}
