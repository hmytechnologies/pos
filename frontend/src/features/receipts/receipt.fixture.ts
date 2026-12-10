import type { Schemas } from '../../lib/api'

export const receiptFixture: Schemas['SaleReceipt'] = {
  notice: 'NOT A FISCAL RECEIPT',
  copy_label: '',
  store_name: 'Retail POS',
  address: 'Stone Town, Zanzibar',
  phone: '+255 777 123 456',
  tin: '123-456-789',
  vrn: '400123456',
  header: 'Welcome',
  footer: 'Thank you for shopping with us.',
  sale_number: 'ZNZ1-000001',
  status: 'completed',
  price_tier: 'retail',
  buyer_name: '',
  buyer_id_type: '',
  buyer_id_number: '',
  issued_at: '09/12/2026 10:30 EAT',
  cashier: 'Amina',
  lines: [{
    name: 'Fresh whole milk in a returnable glass bottle from the local dairy, 1 litre',
    qty: '2.000', unit_code: 'piece', unit_price: '1150.25', line_discount: '100.00', line_total: '2300.50',
  }],
  subtotal: '2300.50',
  sale_discount: '50.00',
  discount_total: '150.00',
  vat: [
    { tax_category: 'standard', rate: '15.0000', gross: '2150.50', vat: '280.50' },
    { tax_category: 'zero_rated', rate: '0.0000', gross: '0.00', vat: '0.00' },
  ],
  vat_total: '280.50',
  total: '2150.50',
  payments: [{
    method: 'cash', amount: '2150.50', tendered: '5000.00', change_given: '2849.50', reference: '', manually_recorded: false,
  }],
  change_due: '2849.50',
}
