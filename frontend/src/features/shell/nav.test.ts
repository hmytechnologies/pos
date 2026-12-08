import { expect, it } from 'vitest'
import { visibleNav } from './nav'

it('shows Products only with manage_products, before Users', () => {
  expect(visibleNav(['resume_held']).map((item) => item.label)).not.toContain('Products')
  expect(visibleNav(['manage_products']).map((item) => item.label)).toEqual(['Home', 'Products'])
  expect(visibleNav(['manage_users', 'manage_products']).map((item) => item.label)).toEqual(['Home', 'Products', 'Users'])
})

it('hides Users from a cashier and shows it to an owner', () => {
  expect(visibleNav(['resume_held']).map((i) => i.label)).toEqual(['Home'])
  expect(visibleNav(['manage_users']).map((i) => i.label)).toEqual(['Home', 'Users'])
})

it('only shows Settings with manage_settings', () => {
  expect(visibleNav(['manage_users']).map((item) => item.label)).not.toContain('Settings')
  expect(visibleNav(['manage_users', 'manage_settings']).map((item) => item.label)).toEqual(['Home', 'Users', 'Settings'])
  expect(visibleNav(['manage_settings']).map((item) => item.label)).toEqual(['Home', 'Settings'])
})
