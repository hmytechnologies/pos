import { expect, it } from 'vitest'
import { visibleNav } from './nav'

it('hides Users from a cashier and shows it to an owner', () => {
  expect(visibleNav(['resume_held']).map((i) => i.label)).toEqual(['Home'])
  expect(visibleNav(['manage_users']).map((i) => i.label)).toEqual(['Home', 'Users'])
})
