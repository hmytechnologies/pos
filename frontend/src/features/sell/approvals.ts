import { isAxiosError } from 'axios'
import { queryOptions } from '@tanstack/react-query'
import { api, type Schemas } from '../../lib/api'
import { ADJUSTMENT_REASONS, STOCK_QUANTITY } from '../stock/adjustments'

export const approversQuery = queryOptions({
  queryKey: ['approvers'],
  queryFn: async () => (await api.get<Schemas['Approver'][]>('/approvers')).data,
  retry: false,
})

export function approvalProblem(error: unknown): Schemas['ApprovalProblem'] | null {
  if (!isAxiosError(error) || error.response?.status !== 403) return null
  const data = error.response.data
  return data && ['approval_required', 'approval_invalid'].includes(data.code)
    && typeof data.detail === 'string' && Array.isArray(data.approvals) && data.approvals.length ? data : null
}

export function approvalPayload(needed: Schemas['NeededApproval'], lines: Schemas['CartLineIn'][], saleDiscount?: Schemas['DiscountIn'] | null, voidSpec?: Schemas['VoidSpec'], varianceSpec?: Schemas['VarianceSpec'], adjustmentSpec?: Schemas['AdjustmentSpec']): Omit<Schemas['ApprovalRequest'], 'pin' | 'approver'> {
  if (needed.action === 'stock_adjust') {
    const counted = adjustmentSpec?.counted_qty != null
    const delta = adjustmentSpec?.delta != null
    if (!adjustmentSpec || !Number.isSafeInteger(adjustmentSpec.product) || adjustmentSpec.product < 1
      || !Object.hasOwn(ADJUSTMENT_REASONS, adjustmentSpec.reason) || adjustmentSpec.note.length > 200
      || counted === delta
      || (counted && (!STOCK_QUANTITY.test(adjustmentSpec.counted_qty!) || Number(adjustmentSpec.counted_qty) < 0
        || !STOCK_QUANTITY.test(adjustmentSpec.expected_qty ?? '')))
      || (delta && (!STOCK_QUANTITY.test(adjustmentSpec.delta!) || adjustmentSpec.expected_qty != null
        || (adjustmentSpec.reason !== 'count_correction' && Number(adjustmentSpec.delta) >= 0)))) throw new Error('The adjustment changed. Cancel and check the quantity again.')
    return { action: 'stock_adjust', adjustment: adjustmentSpec }
  }
  if (needed.action === 'register_variance') {
    if (!varianceSpec?.note.trim() || !Number.isSafeInteger(varianceSpec.session) || varianceSpec.session < 1
      || !/^\d{1,12}(?:\.\d{1,2})?$/.test(varianceSpec.counted_cash) || varianceSpec.note.length > 500) throw new Error('The count changed. Cancel and check the cash again.')
    return { action: 'register_variance', variance: varianceSpec }
  }
  if (needed.action === 'void_sale') {
    if (!voidSpec?.reason.trim() || !Number.isInteger(voidSpec.sale) || voidSpec.sale < 1) throw new Error('The sale changed. Cancel and retry the void.')
    return { action: 'void_sale', void: voidSpec }
  }
  const line = needed.line === null ? undefined : lines[needed.line]
  if (needed.action === 'price_override') {
    if (!line?.price_override) throw new Error('The item changed. Cancel and retry the quote.')
    return { action: needed.action, product: line.product, qty: line.qty, price_tier: needed.price_tier,
      price_override: { unit_price: line.price_override.unit_price, reason: line.price_override.reason } }
  }
  const discount = needed.line === null ? saleDiscount : line?.discount
  if (!discount) throw new Error('The discount changed. Cancel and retry the quote.')
  return { action: needed.action, price_tier: needed.price_tier, ...(needed.line === null ? { sale_total: needed.sale_total } : { product: line!.product, qty: line!.qty }),
    discount: { kind: discount.kind, value: discount.value, reason: discount.reason ?? '' } }
}

export function retryAt(error: unknown): number | null {
  if (!isAxiosError(error) || error.response?.status !== 429) return null
  const header = error.response.headers['retry-after'] ?? error.response.headers['Retry-After']
  if (!header) return null
  const value = String(header)
  const until = /^\d+$/.test(value) ? Date.now() + Number(value) * 1000 : Date.parse(value)
  return Number.isFinite(until) ? until : null
}
