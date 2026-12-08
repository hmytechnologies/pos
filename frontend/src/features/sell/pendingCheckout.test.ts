import { afterEach, expect, it } from 'vitest'
import type { Schemas } from '../../lib/api'
import { checkoutRequest, clearPendingCheckout, prepareCheckout, readPendingCheckout } from './pendingCheckout'

afterEach(() => sessionStorage.clear())
const lines = [{ product: 1, qty: '2' }]
const cash: Schemas['PaymentIn'][] = [{ method: 'cash', tendered: '5000', reference: '' }]
const split: Schemas['PaymentIn'][] = [
  { method: 'mobile_money', tendered: '6000', reference: 'MP123' },
  { method: 'card', tendered: '1000', reference: 'CARD123' },
  { method: 'cash', tendered: '5000', reference: '' },
]

it('persists the same key and immutable multi-payment payload for retries, then clears after success', () => {
  const first = prepareCheckout(1, lines, split, '10000.00')
  expect(prepareCheckout(1, lines, split, '10000.00')).toEqual(first)
  expect(readPendingCheckout(1)).toEqual(first)
  expect(checkoutRequest(first)).toEqual({
    idempotency_key: first.key, lines, payments: split, expected_total: '10000.00',
  })
  clearPendingCheckout()
  expect(readPendingCheckout(1)).toBeNull()
  expect(prepareCheckout(1, lines, split, '10000.00').key).not.toBe(first.key)
})

it('starts a new attempt if the cart, payments, reference, method or expected total changes', () => {
  const attempts = [
    prepareCheckout(1, lines, cash, '2300.00'),
    prepareCheckout(1, lines, split, '2300.00'),
    prepareCheckout(1, lines, [{ ...split[0], reference: 'MP456' }], '2300.00'),
    prepareCheckout(1, lines, [{ ...split[0], method: 'card' }], '2300.00'),
    prepareCheckout(1, lines, [{ ...split[0], tendered: '7000' }], '2300.00'),
    prepareCheckout(1, lines, split, '2400.00'),
    prepareCheckout(1, [{ product: 1, qty: '3' }], split, '2400.00'),
  ]
  expect(new Set(attempts.map((attempt) => attempt.key)).size).toBe(attempts.length)
})

it('keeps an interrupted legacy cash payment and its idempotency key after upgrading', () => {
  const key = crypto.randomUUID()
  sessionStorage.setItem('pos.checkout', JSON.stringify({ key, session: 1, lines, tendered: '5000', expected_total: '2300.00' }))
  expect(readPendingCheckout(1)).toEqual({ key, session: 1, lines, payments: cash, expected_total: '2300.00' })
})

it('does not expose another register session payment or trust corrupt stored data', () => {
  prepareCheckout(1, lines, cash, '2300.00')
  expect(readPendingCheckout(2)).toBeNull()
  sessionStorage.setItem('pos.checkout', '{broken')
  expect(readPendingCheckout(1)).toBeNull()
  for (const payments of [null, [], [null], [{ ...cash[0], method: 'crypto' }], [{ ...cash[0], reference: 'not cash' }], [{ ...split[0], reference: '' }]]) {
    sessionStorage.setItem('pos.checkout', JSON.stringify({ session: 1, key: crypto.randomUUID(), lines, payments, expected_total: '2300.00' }))
    expect(readPendingCheckout(1)).toBeNull()
  }
  sessionStorage.setItem('pos.checkout', JSON.stringify({ session: 1, key: 'x'.repeat(36), lines, payments: cash, expected_total: '2300.00' }))
  expect(readPendingCheckout(1)).toBeNull()
})
