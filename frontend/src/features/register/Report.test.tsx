import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, expect, it } from 'vitest'
import { ReportPrint, ReportTotals } from './Report'
import { reportFixture, summaryFixture } from './register.fixture'

afterEach(cleanup)

it('includes all cash, payment, tax and sales/void totals on screen', () => {
  render(<ReportTotals report={reportFixture} />)
  for (const title of ['Cash drawer', 'Sales and voids', 'By payment method', 'By tax category']) expect(screen.getByRole('heading', { name: title })).toBeDefined()
  for (const label of ['Opening float', 'Cash received', 'Change given', 'Cash voided', 'Expected cash', 'Sales gross', 'Sales VAT', 'Voided gross', 'Voided VAT', 'Net gross', 'Net VAT']) expect(screen.getByText(label, { exact: false })).toBeDefined()
})

it('prints the frozen summary, metadata, note and approver using the receipt print portal', () => {
  const summary = { ...summaryFixture, close_note: 'Counted twice.', variance_approver: 'manager' }
  render(<ReportPrint report={summary} />)
  const print = document.querySelector('.receipt-print-only')!
  for (const text of ['Retail POS test store', 'Closing summary', 'Branch: ZNZ1', 'Till: TILL1 / Till 1', 'cashier',
    '10:00', '16:00', '50000.00', '120000.00', '8000.00', '2000.00', '160000.00', '159500.00', '-500.00', '1000.00',
    'Counted twice.', 'manager', 'Cash', 'Standard (15%)', 'Sale count', 'Void count', 'Net total (TZS)']) expect(print.textContent).toContain(text)
})

it('makes a missing frozen store name explicit rather than inventing one', () => {
  render(<ReportPrint report={{ ...summaryFixture, store_name: '' }} />)
  expect(screen.getByRole('heading', { name: 'Store name not recorded' })).toBeDefined()
})
