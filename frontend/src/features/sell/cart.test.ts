import { expect, it } from 'vitest'
import { cartReducer, validQty, type SellProduct } from './cart'

const product: SellProduct = {
  id: 1, name: 'Rice', sku: 'RICE', retail_price: '4500.00', unit_code: 'kg',
  allows_fraction: true, tax_category: 'standard', barcodes: ['123'], stock_qty: '25.000',
}

it('adds a product and increments an existing product without floating point quantity arithmetic', () => {
  const cart = cartReducer([], { type: 'add', product })
  expect(cart).toEqual([{ product: 1, qty: '1', snapshot: product }])
  expect(cartReducer(cart, { type: 'add', product })[0].qty).toBe('2')
  const fractional = cartReducer(cart, { type: 'qty', product: 1, qty: '0.355' })
  expect(cartReducer(fractional, { type: 'add', product })[0].qty).toBe('1.355')
  expect(cart[0].qty).toBe('1')
})

it('sets quantity, removes a line and clears a cart', () => {
  const cart = cartReducer([], { type: 'add', product })
  expect(cartReducer(cart, { type: 'qty', product: 1, qty: '2.125' })[0].qty).toBe('2.125')
  expect(cartReducer(cart, { type: 'remove', product: 1 })).toEqual([])
  expect(cartReducer(cart, { type: 'clear' })).toEqual([])
})

it('does not increment invalid or maximum quantities', () => {
  for (const qty of ['', '0', '999999999.999']) {
    const cart = [{ product: 1, qty, snapshot: product }]
    expect(cartReducer(cart, { type: 'add', product })).toBe(cart)
  }
})

it('accepts only positive whole piece quantities and at most three decimals for fractional units', () => {
  expect(validQty('2', false)).toBe(true)
  expect(validQty('0.355', true)).toBe(true)
  for (const qty of ['', '0', '-1', '1e3', '1.0000', '1000000000']) expect(validQty(qty, true)).toBe(false)
  for (const qty of ['0.355', '1.000', '2.5']) expect(validQty(qty, false)).toBe(false)
})
