import type { Schemas } from '../../lib/api'

export function formatQty(qty: string): string {
  return qty.includes('.') ? qty.replace(/0+$/, '').replace(/\.$/, '') : qty
}

export const MOVEMENT_TYPES: Record<Schemas['MovementTypeEnum'], string> = {
  opening: 'Opening stock',
  receipt: 'Goods receipt',
  sale: 'Sale',
  void: 'Void',
  adjustment: 'Adjustment',
}
