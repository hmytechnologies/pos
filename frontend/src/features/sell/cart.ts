import type { Schemas } from '../../lib/api'

export type SellProduct = Schemas['ProductSearchResult']
export type CartLine = { product: number; qty: string; snapshot: SellProduct }
export type CartAction =
  | { type: 'add'; product: SellProduct }
  | { type: 'qty'; product: number; qty: string }
  | { type: 'remove'; product: number }
  | { type: 'clear' }

export function validQty(qty: string, fractional: boolean): boolean {
  return (fractional ? /^\d{1,9}(?:\.\d{1,3})?$/ : /^\d{1,9}$/).test(qty) && /[1-9]/.test(qty)
}

export function cartReducer(cart: CartLine[], action: CartAction): CartLine[] {
  switch (action.type) {
    case 'add': {
      const existing = cart.find((line) => line.product === action.product.id)
      if (!existing) return [...cart, { product: action.product.id, qty: '1', snapshot: action.product }]
      if (!validQty(existing.qty, existing.snapshot.allows_fraction)) return cart
      const [whole, fraction] = existing.qty.split('.')
      const qty = `${BigInt(whole) + 1n}${fraction ? `.${fraction}` : ''}`
      return validQty(qty, existing.snapshot.allows_fraction)
        ? cart.map((line) => line.product === existing.product ? { ...line, qty } : line)
        : cart
    }
    case 'qty':
      return cart.map((line) => line.product === action.product ? { ...line, qty: action.qty } : line)
    case 'remove':
      return cart.filter((line) => line.product !== action.product)
    case 'clear':
      return []
  }
}
