import { expect, it } from 'vitest'
import { visibleNav } from './nav'

it('shows Products only with manage_products, before Users', () => {
  expect(visibleNav(['resume_held']).map((item) => item.label)).not.toContain('Products')
  expect(visibleNav(['manage_products']).map((item) => item.label)).toEqual(['Home', 'Sell', 'Products'])
  expect(visibleNav(['manage_users', 'manage_products']).map((item) => item.label)).toEqual(['Home', 'Sell', 'Products', 'Users'])
})

it('hides Users from a cashier and shows it to an owner', () => {
  expect(visibleNav(['resume_held']).map((i) => i.label)).toEqual(['Home', 'Sell'])
  expect(visibleNav(['manage_users']).map((i) => i.label)).toEqual(['Home', 'Sell', 'Users'])
})

it('shows Stock after Products only with receive_stock', () => {
  expect(visibleNav(['manage_products']).map((item) => item.label)).not.toContain('Stock')
  expect(visibleNav(['receive_stock']).map((item) => item.label)).toEqual(['Home', 'Sell', 'Stock'])
  expect(visibleNav(['manage_products', 'receive_stock', 'manage_users']).map((item) => item.label)).toEqual(['Home', 'Sell', 'Products', 'Stock', 'Users'])
})

it('only shows Settings with manage_settings', () => {
  expect(visibleNav(['manage_users']).map((item) => item.label)).not.toContain('Settings')
  expect(visibleNav(['manage_users', 'manage_settings']).map((item) => item.label)).toEqual(['Home', 'Sell', 'Users', 'Settings'])
  expect(visibleNav(['manage_settings']).map((item) => item.label)).toEqual(['Home', 'Sell', 'Settings'])
})

it('shows Sell immediately after Home without any permissions', () => {
  expect(visibleNav([]).map((item) => item.label)).toEqual(['Home', 'Sell'])
})
