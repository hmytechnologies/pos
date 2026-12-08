import { expect, it } from 'vitest'
import { remainingBalance } from './payments'

it('shows remaining balance for blank, partial, three-way and overpaid payments', () => {
  expect(remainingBalance('10000.00', [{ method: 'cash', tendered: '', reference: '' }])).toBe('10000.00')
  expect(remainingBalance('10000.00', [{ method: 'mobile_money', tendered: '6000', reference: 'MP123' }])).toBe('4000.00')
  expect(remainingBalance('10000.00', [
    { method: 'mobile_money', tendered: '6000', reference: 'MP123' },
    { method: 'card', tendered: '1000', reference: 'CARD123' },
    { method: 'cash', tendered: '5000', reference: '' },
  ])).toBe('0.00')
})

it('uses exact minor units for decimal and maximum-sized amounts', () => {
  expect(remainingBalance('0.30', [
    { method: 'cash', tendered: '0.1', reference: '' },
    { method: 'card', tendered: '0.20', reference: 'REF' },
  ])).toBe('0.00')
  expect(remainingBalance('999999999999.99', [{ method: 'cash', tendered: '999999999999.98', reference: '' }])).toBe('0.01')
})

it('does not invent a balance for malformed or unfinished input', () => {
  for (const tendered of ['invalid', '-1', '1e3', '1.234', '.', '1000000000000']) {
    expect(remainingBalance('100.00', [{ method: 'cash', tendered, reference: '' }])).toBeNull()
  }
  expect(remainingBalance('', [])).toBeNull()
})
