import { render, screen } from '@testing-library/react'
import { expect, it } from 'vitest'
import type { Schemas } from '../../lib/api'
import { StockTable } from './StockList'

const row: Schemas['StockRow'] = {
  product: 1, sku: 'RICE-1', name: 'Rice', unit_code: 'kg', allows_fraction: true,
  is_active: true, min_stock: '5.000', qty: '50.000', last_cost: '900.00', stock_value: '45000.00',
}

it('does not render costs or stock values without view_cost_profit, even if supplied', () => {
  render(<StockTable rows={[row]} showCosts={false} />)
  expect(screen.queryByRole('columnheader', { name: 'Last cost' })).toBeNull()
  expect(screen.queryByRole('columnheader', { name: 'Stock value' })).toBeNull()
  expect(screen.queryByText('TZS 900')).toBeNull()
  expect(screen.queryByText('TZS 45,000')).toBeNull()
  expect(screen.getByRole('cell', { name: '50' })).toBeDefined()
})

it('renders server stock values only when cost access is granted', () => {
  render(<StockTable rows={[row]} showCosts />)
  expect(screen.getByRole('columnheader', { name: 'Last cost' })).toBeDefined()
  expect(screen.getByRole('columnheader', { name: 'Stock value' })).toBeDefined()
  expect(screen.getByText('TZS 45,000')).toBeDefined()
})
