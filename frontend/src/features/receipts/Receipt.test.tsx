import { cleanup, render, screen, within } from '@testing-library/react'
import { afterEach, expect, it } from 'vitest'
import { Receipt } from './Receipt'
import { receiptFixture } from './receipt.fixture'

afterEach(cleanup)

it('prints a voided status and buyer identity while leaving ordinary receipts uncluttered', () => {
  render(<Receipt receipt={{ ...receiptFixture, status: 'voided', buyer_name: 'Zanzibar Supplies', buyer_id_type: 'tin', buyer_id_number: '987654321' }} />)
  expect(screen.getByText('VOIDED')).toBeDefined()
  expect(screen.getByText('Zanzibar Supplies')).toBeDefined()
  const buyer = screen.getByLabelText('Buyer details')
  expect(within(buyer).getByText('TIN')).toBeDefined()
  expect(within(buyer).getByText('987654321')).toBeDefined()
})

it('prints the notice twice, the server date unchanged and exact monetary strings', () => {
  render(<Receipt receipt={receiptFixture} />)
  expect(screen.getAllByText('NOT A FISCAL RECEIPT')).toHaveLength(2)
  expect(screen.getByRole('heading', { name: 'Retail POS' })).toBeDefined()
  expect(screen.getByText(receiptFixture.issued_at)).toBeDefined()
  expect(screen.getByText('1150.25', { exact: false })).toBeDefined()
  expect(screen.getAllByText('2150.50').length).toBeGreaterThan(0)
  expect(screen.queryByText('COPY')).toBeNull()
})

it('shows COPY only for a server-labelled reprint', () => {
  render(<Receipt receipt={{ ...receiptFixture, copy_label: 'COPY' }} />)
  expect(screen.getByText('COPY')).toBeDefined()
})

it('keeps a readable heading when store details are not configured', () => {
  render(<Receipt receipt={{ ...receiptFixture, store_name: '' }} />)
  expect(screen.getByRole('heading', { name: 'Receipt' })).toBeDefined()
})

it('labels manually recorded payments and their references', () => {
  render(<Receipt receipt={{ ...receiptFixture, payments: [{
    ...receiptFixture.payments[0], method: 'mobile_money', reference: 'MP123', manually_recorded: true,
  }] }} />)
  const payments = within(screen.getByRole('region', { name: 'Payments' }))
  expect(payments.getByText('Mobile money')).toBeDefined()
  expect(payments.getByText('manually recorded')).toBeDefined()
  expect(payments.getByText('Reference: MP123')).toBeDefined()
  expect(payments.queryByText('Tendered')).toBeNull()
})

it('consistently shows zero-VAT categories with the server zero amount', () => {
  render(<Receipt receipt={receiptFixture} />)
  const category = screen.getByText('Zero-rated (0%)').parentElement!
  expect(within(category).getAllByText('0.00')).toHaveLength(2)
})

it('shows cash tendered and change without recalculating a discounted line', () => {
  render(<Receipt receipt={receiptFixture} />)
  const payments = within(screen.getByRole('region', { name: 'Payments' }))
  expect(payments.getByText('Tendered').nextElementSibling?.textContent).toBe('5000.00')
  expect(payments.getByText('Change given').nextElementSibling?.textContent).toBe('2849.50')
  expect(screen.getByText('2300.50', { selector: 'strong' })).toBeDefined()
})
