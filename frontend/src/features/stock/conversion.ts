function scaledDecimal(value: string, digits: number, wholeDigits: number): bigint | null {
  if (!new RegExp(`^(?:\\d{1,${wholeDigits}}(?:\\.\\d{0,${digits}})?|\\.\\d{1,${digits}})$`).test(value)) return null
  const [whole, fraction = ''] = value.split('.')
  return BigInt(whole || '0') * 10n ** BigInt(digits) + BigInt(fraction.padEnd(digits, '0'))
}

function decimalString(value: bigint, digits: number): string {
  const padded = value.toString().padStart(digits + 1, '0')
  return `${padded.slice(0, -digits)}.${padded.slice(-digits)}`
}

export function receiptConversion(qty: string, unitCost: string, factor: string) {
  const quantity = scaledDecimal(qty, 3, 9)
  const cost = scaledDecimal(unitCost, 2, 12)
  const conversion = scaledDecimal(factor, 3, 9)
  if (quantity === null || quantity <= 0n || cost === null || conversion === null || conversion <= 0n) return null
  const numerator = cost * 1000n
  const cents = numerator / conversion + (2n * (numerator % conversion) >= conversion ? 1n : 0n)
  return { saleQty: decimalString(quantity * conversion, 6), saleUnitCost: decimalString(cents, 2) }
}
