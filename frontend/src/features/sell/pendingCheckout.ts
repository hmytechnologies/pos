import type { Schemas } from '../../lib/api'

const storageKey = 'pos.checkout'
type Lines = Pick<Schemas['CheckoutRequest'], 'lines'>['lines']
export type PendingCheckout = { key: string; session: number; lines: Lines; payments: Schemas['PaymentIn'][]; expected_total: string }
const decimal = /^\d{1,12}(?:\.\d{1,2})?$/

export function readPendingCheckout(session: number): PendingCheckout | null {
  try {
    const value = JSON.parse(sessionStorage.getItem(storageKey) ?? 'null')
    if (value && !value.payments && typeof value.tendered === 'string' && decimal.test(value.tendered)) {
      value.payments = [{ method: 'cash', tendered: value.tendered, reference: '' }]
      delete value.tendered
    }
    if (value && value.session === session && typeof value.key === 'string'
      && /^[0-9a-f-]{36}$/i.test(value.key)
      && Array.isArray(value.payments) && value.payments.length > 0
      && value.payments.every((payment: Partial<Schemas['PaymentIn']> | null) => payment
        && ['cash', 'mobile_money', 'card', 'bank_transfer'].includes(payment.method ?? '')
        && typeof payment.tendered === 'string' && payment.tendered.trim()
        && typeof payment.reference === 'string'
        && (payment.method === 'cash' ? payment.reference === '' : payment.reference.trim()))
      && typeof value.expected_total === 'string' && decimal.test(value.expected_total)
      && Array.isArray(value.lines) && value.lines.length > 0
      && value.lines.every((line: { product?: unknown; qty?: unknown }) => Number.isInteger(line?.product)
        && Number(line.product) > 0 && typeof line?.qty === 'string' && /^\d{1,9}(?:\.\d{1,3})?$/.test(line.qty) && /[1-9]/.test(line.qty))) {
      return value
    }
    clearPendingCheckout()
  } catch {
    return null
  }
  return null
}

export function prepareCheckout(session: number, lines: Lines, payments: Schemas['PaymentIn'][], expected_total: string): PendingCheckout {
  const previous = readPendingCheckout(session)
  if (previous && JSON.stringify(previous.lines) === JSON.stringify(lines)
    && JSON.stringify(previous.payments) === JSON.stringify(payments) && previous.expected_total === expected_total) return previous
  const pending = { key: crypto.randomUUID(), session, lines, payments, expected_total }
  sessionStorage.setItem(storageKey, JSON.stringify(pending))
  return pending
}

export function clearPendingCheckout() {
  sessionStorage.removeItem(storageKey)
}

export function checkoutRequest(pending: PendingCheckout): Schemas['CheckoutRequest'] {
  return { idempotency_key: pending.key, lines: pending.lines, payments: pending.payments, expected_total: pending.expected_total }
}
