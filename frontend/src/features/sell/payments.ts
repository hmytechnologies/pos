import type { Schemas } from '../../lib/api'

export const PAYMENT_LABELS: Record<Schemas['PaymentIn']['method'], string> = {
  cash: 'Cash',
  mobile_money: 'Mobile money',
  card: 'Card',
  bank_transfer: 'Bank transfer',
}

export function remainingBalance(total: string, payments: Schemas['PaymentIn'][]): string | null {
  function minorUnits(value: string) {
    if (!/^\d{1,12}(?:\.\d{0,2})?$/.test(value.trim())) return null
    const [whole, fraction = ''] = value.trim().split('.')
    return BigInt(whole) * 100n + BigInt(fraction.padEnd(2, '0'))
  }
  let remaining = minorUnits(total)
  if (remaining === null) return null
  for (const payment of payments) {
    const amount = payment.tendered.trim() ? minorUnits(payment.tendered) : 0n
    if (amount === null) return null
    remaining -= amount
  }
  return remaining <= 0n ? '0.00' : `${remaining / 100n}.${String(remaining % 100n).padStart(2, '0')}`
}
