import { expect, it } from 'vitest'
import { formatQty } from './format'

it.each([
  ['50.000', '50'], ['1.255', '1.255'], ['1.250', '1.25'], ['0.000', '0'],
  ['-10.500', '-10.5'], ['100', '100'], ['0.001', '0.001'], ['999999999.999', '999999999.999'],
])('displays quantity %s as %s without numeric conversion', (value, expected) => {
  expect(formatQty(value)).toBe(expected)
})
