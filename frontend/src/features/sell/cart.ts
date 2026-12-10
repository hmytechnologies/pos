import type { Schemas } from '../../lib/api'

export type SellProduct = Schemas['ProductSearchResult']
export type CartLine = Schemas['CartLineIn'] & { snapshot: SellProduct }
export type CartAction =
  | { type: 'add'; product: SellProduct }
  | { type: 'qty'; product: number; qty: string }
  | { type: 'remove'; product: number }
  | { type: 'clear' }
  | { type: 'adjust'; product: number; discount?: Schemas['DiscountIn'] | null; price_override?: Schemas['PriceOverrideIn'] | null }
  | { type: 'approve'; product: number; field: 'discount' | 'price_override'; token: string }
  | { type: 'restore'; lines: CartLine[] }

/** A till snapshot rebuilt from a quote line, for carts restored from the server. */
export function quotedSnapshot(line: Schemas['QuoteLine']): SellProduct {
  return { id: line.product, name: line.name, sku: line.sku, unit_code: line.unit_code, allows_fraction: line.allows_fraction,
    retail_price: line.list_price, wholesale_price: null, tax_category: line.tax_category, barcodes: [], stock_qty: '' }
}

export function withoutApproval<Value extends { approval?: string }>(value: Value): Value {
  return { ...value, approval: '' }
}

export function cartLines(cart: CartLine[]): Schemas['CartLineIn'][] {
  return cart.map(({ product, qty, discount, price_override }) => ({ product, qty,
    ...(discount ? { discount } : {}), ...(price_override ? { price_override } : {}) }))
}

function clearLineApproval(line: CartLine): CartLine {
  return { ...line, ...(line.discount ? { discount: withoutApproval(line.discount) } : {}),
    ...(line.price_override ? { price_override: withoutApproval(line.price_override) } : {}) }
}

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
        ? cart.map((line) => line.product === existing.product ? { ...clearLineApproval(line), qty } : line)
        : cart
    }
    case 'qty':
      return cart.map((line) => line.product === action.product ? { ...clearLineApproval(line), qty: action.qty } : line)
    case 'adjust':
      return cart.map((line) => line.product === action.product ? { ...clearLineApproval(line),
        ...(action.discount !== undefined ? { discount: action.discount ? withoutApproval(action.discount) : null } : {}),
        ...(action.price_override !== undefined ? { price_override: action.price_override ? withoutApproval(action.price_override) : null } : {}) } : line)
    case 'approve':
      return cart.map((line) => line.product === action.product && line[action.field]
        ? { ...line, [action.field]: { ...line[action.field], approval: action.token } } : line)
    case 'remove':
      return cart.filter((line) => line.product !== action.product)
    case 'clear':
      return []
    case 'restore':
      return action.lines
  }
}
