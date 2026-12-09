import type { Schemas } from '../../lib/api'

export const ADJUSTMENT_REASONS: Record<Schemas['ReasonEnum'], string> = {
  damage: 'Damage', expiry: 'Expiry', theft: 'Theft', count_correction: 'Count correction',
}

export type AdjustmentMode = 'counted' | 'delta'
export type AdjustmentDraft = {
  product: number
  mode: AdjustmentMode
  quantity: string
  expectedQty: string
  reason: Schemas['ReasonEnum'] | ''
  note: string
  allowsFraction: boolean
}

export const STOCK_QUANTITY = /^-?\d{1,9}(?:\.\d{1,3})?$/

export function buildAdjustment(draft: AdjustmentDraft): { body?: Schemas['AdjustmentCreate']; fields: Record<string, string> } {
  const fields: Record<string, string> = {}
  const quantity = draft.quantity.trim()
  const field = draft.mode === 'counted' ? 'counted_qty' : 'delta'
  if (!Number.isSafeInteger(draft.product) || draft.product < 1) fields.product = 'Choose a product.'
  if (!draft.reason || !Object.hasOwn(ADJUSTMENT_REASONS, draft.reason)) fields.reason = 'Choose a reason for this adjustment.'
  if (!STOCK_QUANTITY.test(quantity)) fields[field] = 'Enter a quantity with up to 9 digits and 3 decimal places.'
  else if (!draft.allowsFraction && !Number.isInteger(Number(quantity))) fields[field] = 'This product requires whole numbers.'
  else if (draft.mode === 'counted' && Number(quantity) < 0) fields[field] = 'The counted quantity cannot be negative.'
  else if (draft.mode === 'delta' && draft.reason && draft.reason !== 'count_correction' && Number(quantity) >= 0) fields.delta = 'Use a negative change for damage, expiry or theft.'
  if (draft.mode === 'counted' && !STOCK_QUANTITY.test(draft.expectedQty)) fields.expected_qty = 'Reload the product before starting a count.'
  if (draft.note.length > 200) fields.note = 'Use at most 200 characters.'
  if (Object.keys(fields).length || !draft.reason) return { fields }
  return { fields, body: {
    product: draft.product, reason: draft.reason, note: draft.note.trim(), approval: '',
    ...(draft.mode === 'counted' ? { counted_qty: quantity, expected_qty: draft.expectedQty } : { delta: quantity }),
  } }
}

export function resultingQty(mode: AdjustmentMode, current: string, quantity: string, expected: string): string | null {
  if (![current, quantity, ...(mode === 'counted' ? [expected] : [])].every((value) => STOCK_QUANTITY.test(value))) return null
  const currentUnits = Math.round(Number(current) * 1000)
  const enteredUnits = Math.round(Number(quantity) * 1000)
  const change = mode === 'counted' ? enteredUnits - Math.round(Number(expected) * 1000) : enteredUnits
  return ((currentUnits + change) / 1000).toFixed(3)
}
