import type { Schemas } from '../../lib/api'

export const heldProduct: Schemas['ProductSearchResult'] = {
  id: 1, sku: 'MILK', name: 'Fresh milk', unit_code: 'piece', allows_fraction: false,
  retail_price: '1400.00', wholesale_price: null, tax_category: 'standard', stock_qty: '', barcodes: [], low_stock: false, image: null,
}

export const heldFixture: Schemas['HeldCart'] = {
  id: 7, created_at: '2026-12-08T22:30:00Z', user: 2, user_username: 'cashier', price_tier: 'retail',
  item_count: 1, total: '2300.00', lines: [{ product: 1, sku: 'MILK', name: 'Fresh milk', qty: '2.000' }],
}

export const resumedFixture: Schemas['ResumedCart'] = {
  id: 7, dropped: [],
  quote: {
    price_tier: 'retail',
    lines: [{ product: 1, sku: 'MILK', name: 'Fresh milk', qty: '2.000', unit_code: 'piece', allows_fraction: false,
      price_tier: 'retail', falls_back: false, list_price: '1400.00', unit_price: '1400.00', tax_category: 'standard',
      tax_rate: '15.0000', line_total: '2800.00', line_discount: '0.00', sale_discount_share: '0.00', net_total: '2800.00' }],
    subtotal: '2800.00', sale_discount: '0.00', discount_total: '0.00', vat_total: '365.22', total: '2800.00',
    vat: [{ tax_category: 'standard', rate: '15.0000', gross: '2800.00', vat: '365.22' }],
  },
}
