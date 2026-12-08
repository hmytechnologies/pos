import type { ReactNode } from 'react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import { UserList } from './UserList'
import { type User, usersQuery } from './api'

vi.mock('@tanstack/react-router', () => ({
  Link: ({ children, to }: { children: ReactNode; to: string }) => <a href={to}>{children}</a>,
}))

function renderUsers(users: User[]) {
  const client = new QueryClient({ defaultOptions: { queries: { enabled: false } } })
  client.setQueryData(usersQuery.queryKey, users)
  render(<QueryClientProvider client={client}><UserList /></QueryClientProvider>)
}

it('explains how to start an empty users list', () => {
  renderUsers([])
  expect(screen.getByText('0 accounts')).toBeDefined()
  expect(screen.getByText('No users yet. Add a user to create a staff account.')).toBeDefined()
  expect(screen.getByRole('link', { name: 'Add user' })).toBeDefined()
})

it('shows real account details and the existing sign-in fallback', () => {
  renderUsers([{
    id: 4,
    username: 'cashier',
    phone: null,
    role: 'cashier',
    discount_limit_pct: '0.00',
    is_active: true,
    last_login: null,
    has_pin: false,
    pin_locked_until: null,
    permission_grants: [],
    permission_revokes: [],
    effective_permissions: ['resume_held'],
  }])
  expect(screen.getByRole('link', { name: 'cashier' })).toBeDefined()
  expect(screen.getByText('1 account')).toBeDefined()
  expect(screen.getByText('Cashier')).toBeDefined()
  expect(screen.getByText('Never')).toBeDefined()
  expect(screen.getByText('Active')).toBeDefined()
})
