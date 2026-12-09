import { describe, expect, it } from 'vitest'
import { can, safeRedirect } from './permissions'

describe('can', () => {
  it('checks the resolved permission list from /auth/me', () => {
    expect(can({ permissions: ['manage_users'] }, 'manage_users')).toBe(true)
    expect(can({ permissions: ['resume_held'] }, 'manage_users')).toBe(false)
  })
})

describe('safeRedirect', () => {
  it.each([
    ['/users?x=1', '/users?x=1'],
    [undefined, '/'],
    ['https://evil.example', '/'],
    ['//evil.example', '/'],
    ['/\\evil.example', '/'],
  ])('%s -> %s', (input, expected) => expect(safeRedirect(input)).toBe(expected))
})
