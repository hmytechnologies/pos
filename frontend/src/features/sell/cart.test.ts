import { expect, it } from 'vitest'
import { cartLines, cartReducer, quotedSnapshot, tierPrice, validQty, type SellProduct } from './cart'
import { resumedFixture } from './held.fixture'

const product: SellProduct = {
  id: 1, name: 'Rice', sku: 'RICE', retail_price: '4500.00', wholesale_price: null, unit_code: 'kg',
  allows_fraction: true, tax_category: 'standard', barcodes: ['123'], stock_qty: '25.000', low_stock: false, image: null,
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

it('drops both line approval tokens when quantity or adjustments change, including adding another unit', () => {
  const discount = { kind: 'percent' as const, value: '10', reason: 'Damage', approval: 'discount-token' }
  const price_override = { unit_price: '4000', reason: 'Price match', approval: 'price-token' }
  const cart = [{ product: 1, qty: '1', snapshot: product, discount, price_override }]
  for (const action of [
    { type: 'qty' as const, product: 1, qty: '2' },
    { type: 'add' as const, product },
    { type: 'adjust' as const, product: 1, discount: { ...discount, value: '12' } },
    { type: 'tier' as const },
  ]) {
    const changed = cartReducer(cart, action)
    expect(changed[0].discount?.approval).toBe('')
    expect(changed[0].price_override?.approval).toBe('')
  }
  const approved = cartReducer(cart, { type: 'approve', product: 1, field: 'discount', token: 'new-token' })
  expect(approved[0].price_override?.approval).toBe('price-token')
  expect(cartLines(approved)).toEqual([{ product: 1, qty: '1', discount: { ...discount, approval: 'new-token' }, price_override }])
  expect(cart[0].discount.approval).toBe('discount-token')
})

it('keeps restored tier prices honest and never treats a wholesale quote as retail', () => {
  const quoted = resumedFixture.quote.lines[0]
  const wholesale = quotedSnapshot({ ...quoted, price_tier: 'wholesale', list_price: '1000.00' })
  expect(wholesale.retail_price).toBeNull()
  expect(tierPrice(wholesale, 'wholesale')).toBe('1000.00')
  expect(tierPrice(wholesale, 'retail')).toBeNull()
  expect(tierPrice(quotedSnapshot(quoted), 'wholesale')).toBeNull()
  const fallback = quotedSnapshot({ ...quoted, falls_back: true })
  expect(tierPrice(fallback, 'wholesale')).toBe(quoted.list_price)
  expect(tierPrice({ ...product, wholesale_price: '0.00' }, 'wholesale')).toBe('0.00')
})
