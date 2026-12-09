import { expect, it } from 'vitest'
import { buildAdjustment, resultingQty, type AdjustmentDraft } from './adjustments'

const draft: AdjustmentDraft = {
  product: 7, mode: 'counted', quantity: ' 18.250 ', expectedQty: '20.000',
  reason: 'count_correction', note: ' Counted twice. ', allowsFraction: true,
}

it('builds a count with the original expected quantity and no delta', () => {
  expect(buildAdjustment(draft)).toEqual({ fields: {}, body: {
    product: 7, counted_qty: '18.250', expected_qty: '20.000', reason: 'count_correction', note: 'Counted twice.', approval: '',
  } })
})

it('builds a signed delta without counted or expected quantities', () => {
  expect(buildAdjustment({ ...draft, mode: 'delta', quantity: '-2.500', reason: 'damage' })).toEqual({ fields: {}, body: {
    product: 7, delta: '-2.500', reason: 'damage', note: 'Counted twice.', approval: '',
  } })
  expect(buildAdjustment({ ...draft, mode: 'delta', quantity: '2' }).body?.delta).toBe('2')
})

it('requires a reason, valid quantities and whole units for piece products', () => {
  for (const [changes, field] of [
    [{ reason: '' }, 'reason'], [{ product: 0 }, 'product'], [{ quantity: '1e3' }, 'counted_qty'],
    [{ quantity: '' }, 'counted_qty'], [{ quantity: '1.0001' }, 'counted_qty'],
    [{ quantity: '1000000000' }, 'counted_qty'], [{ quantity: '-1' }, 'counted_qty'],
    [{ expectedQty: '' }, 'expected_qty'], [{ allowsFraction: false }, 'counted_qty'],
    [{ note: 'x'.repeat(201) }, 'note'], [{ mode: 'delta', reason: 'theft', quantity: '1' }, 'delta'],
  ] satisfies [Partial<AdjustmentDraft>, string][]) {
    const result = buildAdjustment({ ...draft, ...changes })
    expect(result.body).toBeUndefined()
    expect(result.fields).toHaveProperty(field)
  }
  expect(buildAdjustment({ ...draft, allowsFraction: false, quantity: '0.000' }).body?.counted_qty).toBe('0.000')
})

it.each([
  ['counted', '18.000', '19.000', '20.000', '17.000'],
  ['counted', '0.000', '0', '0.000', '0.000'],
  ['delta', '10.500', '-0.125', '', '10.375'],
  ['delta', '0.100', '0.200', '', '0.300'],
  ['delta', '1.000', '-2', '', '-1.000'],
  ['counted', '999999999.999', '999999999.998', '999999999.999', '999999999.998'],
  ['counted', '4.000', '', '5.000', null],
  ['delta', '4.000', '-', '', null],
] as const)('previews %s stock %s and input %s against %s as %s', (mode, current, quantity, expected, result) => {
  expect(resultingQty(mode, current, quantity, expected)).toBe(result)
})
