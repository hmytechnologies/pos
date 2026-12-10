import type { Schemas } from '../../lib/api'
import { BUYER_ID_LABELS, EMPTY_BUYER, type Buyer } from './buyer'
import type { PriceTier } from './cart'

const storageKey = 'pos.checkout'
type Lines = Pick<Schemas['CheckoutRequest'], 'lines'>['lines']
export type PendingCheckout = Buyer & { key: string; session: number; lines: Lines; payments: Schemas['PaymentIn'][]; expected_total: string; price_tier: PriceTier; sale_discount?: Schemas['DiscountIn'] | null }
const decimal = /^\d{1,12}(?:\.\d{1,2})?$/

function validDiscount(value: unknown): boolean {
  return value == null || (typeof value === 'object' && 'kind' in value && (value.kind === 'percent' || value.kind === 'amount')
    && 'value' in value && typeof value.value === 'string' && decimal.test(value.value)
    && (!('reason' in value) || (typeof value.reason === 'string' && value.reason.length <= 200))
    && (!('approval' in value) || (typeof value.approval === 'string' && value.approval.length <= 100)))
}

function validOverride(value: unknown): boolean {
  return value == null || (typeof value === 'object' && 'unit_price' in value && typeof value.unit_price === 'string' && decimal.test(value.unit_price)
    && 'reason' in value && typeof value.reason === 'string' && value.reason.length <= 200
    && (!('approval' in value) || (typeof value.approval === 'string' && value.approval.length <= 100)))
}

export function readPendingCheckout(session: number): PendingCheckout | null {
  try {
    const value = JSON.parse(sessionStorage.getItem(storageKey) ?? 'null')
    if (value && !('price_tier' in value)) value.price_tier = 'retail'
    if (value && !('buyer_name' in value) && !('buyer_id_type' in value) && !('buyer_id_number' in value)) Object.assign(value, EMPTY_BUYER)
    if (value && !value.payments && typeof value.tendered === 'string' && decimal.test(value.tendered)) {
      value.payments = [{ method: 'cash', tendered: value.tendered, reference: '' }]
      delete value.tendered
    }
    if (value && value.session === session && typeof value.key === 'string'
      && (value.price_tier === 'retail' || value.price_tier === 'wholesale')
      && /^[0-9a-f-]{36}$/i.test(value.key)
      && Array.isArray(value.payments) && value.payments.length > 0
      && value.payments.every((payment: Partial<Schemas['PaymentIn']> | null) => payment
        && ['cash', 'mobile_money', 'card', 'bank_transfer'].includes(payment.method ?? '')
        && typeof payment.tendered === 'string' && payment.tendered.trim()
        && typeof payment.reference === 'string'
        && (payment.method === 'cash' ? payment.reference === '' : payment.reference.trim()))
      && typeof value.expected_total === 'string' && decimal.test(value.expected_total)
      && typeof value.buyer_name === 'string' && value.buyer_name.length <= 200
      && typeof value.buyer_id_type === 'string' && (value.buyer_id_type === '' || Object.hasOwn(BUYER_ID_LABELS, value.buyer_id_type))
      && typeof value.buyer_id_number === 'string' && value.buyer_id_number.length <= 50
      && Boolean(value.buyer_id_type) === Boolean(value.buyer_id_number.trim())
      && validDiscount(value.sale_discount)
      && Array.isArray(value.lines) && value.lines.length > 0
      && value.lines.every((line: { product?: unknown; qty?: unknown; discount?: unknown; price_override?: unknown }) => Number.isInteger(line?.product)
        && Number(line.product) > 0 && typeof line?.qty === 'string' && /^\d{1,9}(?:\.\d{1,3})?$/.test(line.qty) && /[1-9]/.test(line.qty)
        && validDiscount(line.discount) && validOverride(line.price_override))) {
      return value
    }
    clearPendingCheckout()
  } catch {
    return null
  }
  return null
}

export function prepareCheckout(session: number, lines: Lines, payments: Schemas['PaymentIn'][], expected_total: string, sale_discount?: Schemas['DiscountIn'] | null, buyer: Buyer = EMPTY_BUYER, price_tier: PriceTier = 'retail'): PendingCheckout {
  const previous = readPendingCheckout(session)
  if (previous && JSON.stringify(previous.lines) === JSON.stringify(lines)
    && previous.price_tier === price_tier
    && JSON.stringify(previous.payments) === JSON.stringify(payments) && previous.expected_total === expected_total
    && previous.buyer_name === buyer.buyer_name && previous.buyer_id_type === buyer.buyer_id_type && previous.buyer_id_number === buyer.buyer_id_number
    && JSON.stringify(previous.sale_discount ?? null) === JSON.stringify(sale_discount ?? null)) return previous
  const pending = { key: crypto.randomUUID(), session, lines, payments, expected_total, price_tier,
    buyer_name: buyer.buyer_name, buyer_id_type: buyer.buyer_id_type, buyer_id_number: buyer.buyer_id_number,
    ...(sale_discount ? { sale_discount } : {}) }
  sessionStorage.setItem(storageKey, JSON.stringify(pending))
  return pending
}

export function clearPendingCheckout() {
  sessionStorage.removeItem(storageKey)
}

export function checkoutRequest(pending: PendingCheckout): Schemas['CheckoutRequest'] {
  return { idempotency_key: pending.key, lines: pending.lines, payments: pending.payments, expected_total: pending.expected_total, price_tier: pending.price_tier,
    buyer_name: pending.buyer_name, buyer_id_type: pending.buyer_id_type, buyer_id_number: pending.buyer_id_number,
    ...(pending.sale_discount ? { sale_discount: pending.sale_discount } : {}) }
}
