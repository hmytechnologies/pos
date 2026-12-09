import type { Schemas } from '../../lib/api'

export const totalsFixture: Schemas['SalesTotals'] = {
  sale_count: 3, transaction_count: 2, void_count: 1, gross: '17000.00', discounts: '1000.00', voids: '5000.00', net: '11000.00', vat: '1434.78',
}

export const paymentsFixture: Schemas['PaymentMethodTotal'][] = [
  { method: 'cash', name: 'Cash', sale_count: 3, received: '13000.00', reversed: '5000.00', net: '8000.00' },
  { method: 'mobile_money', name: 'Mobile money', sale_count: 1, received: '3000.00', reversed: '0.00', net: '3000.00' },
]

export const dashboardFixture: Schemas['Dashboard'] = {
  date: '2026-12-09', totals: totalsFixture, payment_mix: paymentsFixture, low_stock_count: 4,
  top_by_qty: [{ product: 1, name: 'Rice', sku: 'RICE-1', unit_code: 'kg', qty: '3.500', value: '7000.00' }],
  top_by_value: [{ product: 2, name: 'Soap', sku: 'SOAP-1', unit_code: 'piece', qty: '2.000', value: '8000.00' }],
}

export const salesFixture: Schemas['SalesDetailPage'] = {
  count: 53, next: '?offset=50', previous: null, totals: totalsFixture,
  results: [{ id: 3, number: 'ZNZ1-000003', created_at: '2026-12-08T22:30:00Z', cashier: 2, cashier_username: 'cashier',
    status: 'voided', gross: '5000.00', discount: '0.00', total: '5000.00', vat: '652.17', net: '0.00' }],
}

export const checklistFixture: Schemas['SetupChecklist'] = {
  ready: false,
  items: [
    { key: 'store_profile', title: 'Store profile', done: false, missing: ['Legal name', 'Address'] },
    { key: 'tax_rates', title: 'Tax rates', done: true, missing: [] },
    { key: 'payment_methods', title: 'Payment methods', done: true, missing: [] },
    { key: 'products', title: 'Products', done: false, missing: ['Add at least one active product.'] },
    { key: 'users', title: 'Users', done: true, missing: [] },
    { key: 'registers', title: 'Registers', done: false, missing: ['Create a register.'] },
  ],
}
