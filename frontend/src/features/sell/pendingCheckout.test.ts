import { afterEach, expect, it } from 'vitest'
import { checkoutRequest, clearPendingCheckout, prepareCheckout, readPendingCheckout } from './pendingCheckout'

afterEach(() => sessionStorage.clear())
const lines = [{ product: 1, qty: '2' }]

it('persists the same key and immutable payload for retries, then clears after success', () => {
  const first = prepareCheckout(1, lines, '5000', '2300.00')
  expect(prepareCheckout(1, lines, '5000', '2300.00')).toEqual(first)
  expect(readPendingCheckout(1)).toEqual(first)
  expect(checkoutRequest(first)).toEqual({
    idempotency_key: first.key, lines, payments: [{ method: 'cash', tendered: '5000', reference: '' }], expected_total: '2300.00',
  })
  clearPendingCheckout()
  expect(readPendingCheckout(1)).toBeNull()
  expect(prepareCheckout(1, lines, '5000', '2300.00').key).not.toBe(first.key)
})

it('starts a new attempt if the cart, amount or expected total changes', () => {
  const first = prepareCheckout(1, lines, '5000', '2300.00')
  const changedAmount = prepareCheckout(1, lines, '10000', '2300.00')
  const changedTotal = prepareCheckout(1, lines, '10000', '2400.00')
  const changedCart = prepareCheckout(1, [{ product: 1, qty: '3' }], '10000', '2400.00')
  expect(new Set([first.key, changedAmount.key, changedTotal.key, changedCart.key]).size).toBe(4)
})

it('does not expose another register session payment or trust corrupt stored data', () => {
  prepareCheckout(1, lines, '5000', '2300.00')
  expect(readPendingCheckout(2)).toBeNull()
  sessionStorage.setItem('pos.checkout', '{broken')
  expect(readPendingCheckout(1)).toBeNull()
  sessionStorage.setItem('pos.checkout', JSON.stringify({ session: 1, key: 'x'.repeat(36), lines, tendered: '5000', expected_total: '2300.00' }))
  expect(readPendingCheckout(1)).toBeNull()
})
