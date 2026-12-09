import type { Schemas } from '../../lib/api'

export const sessionFixture: Schemas['RegisterSession'] = {
  id: 7, register: 1, register_code: 'TILL1', register_name: 'Till 1', cashier: 2, cashier_username: 'cashier',
  opening_float: '50000.00', status: 'open', opened_at: '2026-12-09T07:00:00Z', closed_at: null,
  expected_cash: null, counted_cash: null, variance: null, close_note: '', variance_approver_username: null,
}
export const reportFixture: Schemas['XReport'] = {
  session: 7, register_code: 'TILL1', cashier_username: 'cashier', opened_at: sessionFixture.opened_at, generated_at: '2026-12-09T13:00:00Z',
  opening_float: '50000.00', cash_received: '120000.00', change_given: '8000.00', cash_voided: '2000.00', expected_cash: '160000.00',
  variance_threshold: '1000.00', counted_cash: null, variance: null, needs_note: null, needs_approval: null,
  sale_count: 3, sales_total: '112000.00', void_count: 1, voids_total: '2000.00', net_total: '110000.00',
  by_method: [{ method: 'cash', name: 'Cash', received: '112000.00', reversed: '2000.00', net: '110000.00' }],
  by_tax: [{ tax_category: 'standard', rate: '15.0000', gross: '112000.00', vat: '14608.70', voided_gross: '2000.00',
    voided_vat: '260.87', net_gross: '110000.00', net_vat: '14347.83' }],
}
export const summaryFixture: Schemas['ClosingSummary'] = {
  opening_float: reportFixture.opening_float, cash_received: reportFixture.cash_received, change_given: reportFixture.change_given,
  cash_voided: reportFixture.cash_voided, expected_cash: reportFixture.expected_cash, sale_count: reportFixture.sale_count,
  sales_total: reportFixture.sales_total, void_count: reportFixture.void_count, voids_total: reportFixture.voids_total,
  net_total: reportFixture.net_total, by_method: reportFixture.by_method, by_tax: reportFixture.by_tax,
  store_name: 'Retail POS test store', branch_code: 'ZNZ1', register_code: 'TILL1', register_name: 'Till 1', cashier: 'cashier',
  opened_at: sessionFixture.opened_at, closed_at: '2026-12-09T13:00:00Z', counted_cash: '159500.00', variance: '-500.00',
  variance_threshold: '1000.00', close_note: '', variance_approver: '',
}
export const closedFixture: Schemas['RegisterSessionDetail'] = {
  ...sessionFixture, status: 'closed', closed_at: summaryFixture.closed_at, expected_cash: '160000.00', counted_cash: '159500.00', variance: '-500.00', summary: summaryFixture,
}
