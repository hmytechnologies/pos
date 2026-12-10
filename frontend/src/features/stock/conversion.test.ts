import { expect, it } from 'vitest'
import { receiptConversion } from './conversion'

it.each([
  ['3', '24000', '24', '72.000000', '1000.00'],
  ['3', '1000', '3', '9.000000', '333.33'],
  ['1', '0.01', '2', '2.000000', '0.01'],
  ['1', '1.01', '2', '2.000000', '0.51'],
  ['0.125', '25.50', '2.5', '0.312500', '10.20'],
  ['1', '0', '24', '24.000000', '0.00'],
  ['1', '999999999999.99', '0.001', '0.001000', '999999999999990.00'],
])('converts %s at %s with factor %s exactly', (qty, cost, factor, saleQty, saleUnitCost) => {
  expect(receiptConversion(qty, cost, factor)).toEqual({ saleQty, saleUnitCost })
})

it.each([
  ['', '1', '24'], ['0', '1', '24'], ['-1', '1', '24'], ['1e2', '1', '24'],
  ['1', '', '24'], ['1', '-1', '24'], ['1', '1.001', '24'],
  ['1', '1', '0'], ['1', '1', '-1'], ['1', '1', ''], ['1', '1', '2.0001'],
])('does not preview invalid decimal input %s / %s / %s', (qty, cost, factor) => {
  expect(receiptConversion(qty, cost, factor)).toBeNull()
})
