import { afterEach, expect, it } from 'vitest'
import type { Schemas } from '../../lib/api'
import { checkoutRequest, clearPendingCheckout, prepareCheckout, readPendingCheckout } from './pendingCheckout'

afterEach(() => sessionStorage.clear())

it('persists wholesale through recovery and checkout and changes the key when the tier changes', () => {
  const wholesale = prepareCheckout(1, lines, cash, '2300.00', null, undefined, 'wholesale')
  expect(readPendingCheckout(1)?.price_tier).toBe('wholesale')
  expect(checkoutRequest(wholesale).price_tier).toBe('wholesale')
  expect(prepareCheckout(1, lines, cash, '2300.00', null, undefined, 'wholesale').key).toBe(wholesale.key)
  expect(prepareCheckout(1, lines, cash, '2300.00').key).not.toBe(wholesale.key)
})

it('migrates a legacy checkout to retail and rejects invalid stored tiers', () => {
  const base = prepareCheckout(1, lines, cash, '2300.00')
  const legacy: Partial<typeof base> = { ...base }
  delete legacy.price_tier
  sessionStorage.setItem('pos.checkout', JSON.stringify(legacy))
  expect(readPendingCheckout(1)?.price_tier).toBe('retail')
  for (const price_tier of ['vip', null, 1]) {
    sessionStorage.setItem('pos.checkout', JSON.stringify({ ...base, price_tier }))
    expect(readPendingCheckout(1)).toBeNull()
  }
})
it('persists buyer details on the same attempt and uses a new key when the buyer changes', () => {
  const buyer = { buyer_name: 'Zanzibar Supplies', buyer_id_type: 'tin' as const, buyer_id_number: '123456789' }
  const first = prepareCheckout(1, lines, cash, '2300.00', null, buyer)
  expect(readPendingCheckout(1)).toEqual(first)
  expect(checkoutRequest(first)).toMatchObject(buyer)
  expect(prepareCheckout(1, lines, cash, '2300.00', null, buyer).key).toBe(first.key)
  for (const changed of [{ ...buyer, buyer_name: 'Other buyer' }, { ...buyer, buyer_id_type: 'vrn' as const }, { ...buyer, buyer_id_number: '987654321' }]) {
    expect(prepareCheckout(1, lines, cash, '2300.00', null, changed).key).not.toBe(first.key)
  }
})

it('rejects malformed or unpaired stored buyer fields', () => {
  const base = prepareCheckout(1, lines, cash, '2300.00')
  for (const buyer of [
    { buyer_name: 7 }, { buyer_id_type: 'unknown', buyer_id_number: '123' },
    { buyer_id_type: 'tin' }, { buyer_id_number: '123' }, { buyer_id_number: null },
    { buyer_name: 'x'.repeat(201) }, { buyer_id_type: 'tin', buyer_id_number: 'x'.repeat(51) },
  ]) {
    sessionStorage.setItem('pos.checkout', JSON.stringify({ ...base, ...buyer }))
    expect(readPendingCheckout(1)).toBeNull()
  }
})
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
    idempotency_key: first.key, lines, payments: split, expected_total: '10000.00', price_tier: 'retail', buyer_name: '', buyer_id_type: '', buyer_id_number: '',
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
  expect(readPendingCheckout(1)).toEqual({ key, session: 1, lines, payments: cash, expected_total: '2300.00', price_tier: 'retail', buyer_name: '', buyer_id_type: '', buyer_id_number: '' })
})

it('carries exact line and sale adjustments and approval tokens through recovery and idempotent retries', () => {
  const discount: Schemas['DiscountIn'] = { kind: 'percent', value: '10', reason: 'Damaged packaging', approval: 'line-token' }
  const price_override: Schemas['PriceOverrideIn'] = { unit_price: '9000', reason: 'Price match', approval: 'price-token' }
  const sale_discount: Schemas['DiscountIn'] = { kind: 'amount', value: '500', reason: 'Loyal customer', approval: 'sale-token' }
  const adjusted = [{ product: 1, qty: '2', discount, price_override }]
  const first = prepareCheckout(1, adjusted, cash, '15700.00', sale_discount)
  expect(prepareCheckout(1, adjusted, cash, '15700.00', sale_discount).key).toBe(first.key)
  expect(readPendingCheckout(1)).toEqual(first)
  expect(checkoutRequest(first)).toEqual({ idempotency_key: first.key, lines: adjusted, payments: cash, expected_total: '15700.00', price_tier: 'retail', sale_discount,
    buyer_name: '', buyer_id_type: '', buyer_id_number: '' })
  expect(prepareCheckout(1, adjusted, cash, '15700.00', { ...sale_discount, approval: 'replacement' }).key).not.toBe(first.key)
  const changed = prepareCheckout(1, [{ ...adjusted[0], discount: { ...discount, value: '11' } }], cash, '15700.00', sale_discount)
  expect(changed.key).not.toBe(first.key)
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

it('does not restore malformed discounts, overrides or approval tokens from browser storage', () => {
  const base = { key: crypto.randomUUID(), session: 1, lines, payments: cash, expected_total: '2300.00' }
  for (const discount of ['bad', { kind: 'percent', value: 10 }, { kind: 'unknown', value: '10' }, { kind: 'amount', value: '50', approval: 7 }]) {
    sessionStorage.setItem('pos.checkout', JSON.stringify({ ...base, sale_discount: discount }))
    expect(readPendingCheckout(1)).toBeNull()
    sessionStorage.setItem('pos.checkout', JSON.stringify({ ...base, lines: [{ ...lines[0], discount }] }))
    expect(readPendingCheckout(1)).toBeNull()
  }
  sessionStorage.setItem('pos.checkout', JSON.stringify({ ...base, lines: [{ ...lines[0], price_override: { unit_price: '900' } }] }))
  expect(readPendingCheckout(1)).toBeNull()
})
