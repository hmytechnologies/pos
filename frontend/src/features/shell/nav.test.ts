import { expect, it } from 'vitest'
import { visibleNav } from './nav'

it('shows Products only with manage_products, before Users', () => {
  expect(visibleNav(['resume_held']).map((item) => item.label)).not.toContain('Products')
  expect(visibleNav(['manage_products']).map((item) => item.label)).toEqual(['Home', 'Sell', 'Sales', 'Sessions', 'Products'])
  expect(visibleNav(['manage_users', 'manage_products']).map((item) => item.label)).toEqual(['Home', 'Sell', 'Sales', 'Sessions', 'Products', 'Users'])
})

it('hides Users from a cashier and shows it to an owner', () => {
  expect(visibleNav(['resume_held']).map((i) => i.label)).toEqual(['Home', 'Sell', 'Sales', 'Sessions'])
  expect(visibleNav(['manage_users']).map((i) => i.label)).toEqual(['Home', 'Sell', 'Sales', 'Sessions', 'Users'])
})

it('shows Stock after Products only with receive_stock', () => {
  expect(visibleNav(['manage_products']).map((item) => item.label)).not.toContain('Stock')
  expect(visibleNav(['receive_stock']).map((item) => item.label)).toEqual(['Home', 'Sell', 'Sales', 'Sessions', 'Stock'])
  expect(visibleNav(['manage_products', 'receive_stock', 'manage_users']).map((item) => item.label)).toEqual(['Home', 'Sell', 'Sales', 'Sessions', 'Products', 'Stock', 'Users'])
})

it('only shows Settings with manage_settings', () => {
  expect(visibleNav(['manage_users']).map((item) => item.label)).not.toContain('Settings')
  expect(visibleNav(['manage_users', 'manage_settings']).map((item) => item.label)).toEqual(['Home', 'Sell', 'Sales', 'Sessions', 'Users', 'Settings'])
  expect(visibleNav(['manage_settings']).map((item) => item.label)).toEqual(['Home', 'Sell', 'Sales', 'Sessions', 'Settings'])
})

it('shows Sell immediately after Home without any permissions', () => {
  expect(visibleNav([]).map((item) => item.label)).toEqual(['Home', 'Sell', 'Sales', 'Sessions'])
})

it('shows Reports only with view_reports, including managers without stock access', () => {
  expect(visibleNav(['receive_stock']).map((item) => item.label)).not.toContain('Reports')
  expect(visibleNav(['view_reports']).map((item) => item.label)).toEqual(['Home', 'Sell', 'Sales', 'Sessions', 'Reports'])
  const labels = visibleNav(['view_reports', 'receive_stock', 'manage_settings']).map((item) => item.label)
  expect(labels).toEqual(['Home', 'Sell', 'Sales', 'Sessions', 'Stock', 'Reports', 'Settings'])
})
