import type { ReactNode } from 'react'
import { ToastProvider } from '../../components/Toast'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeAll, expect, it, vi } from 'vitest'
import { UserList } from './UserList'
import { type User, usersQuery } from './api'
import { meQuery } from '../auth/api'
import { api } from '../../lib/api'

vi.mock('@tanstack/react-router', () => ({
  Link: ({ children, to }: { children: ReactNode; to: string }) => <a href={to}>{children}</a>,
}))

beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function () { this.setAttribute('open', '') }
  HTMLDialogElement.prototype.close = function () { this.removeAttribute('open') }
})
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.useRealTimers() })

function renderUsers(users: User[], owner = false) {
  const client = new QueryClient({ defaultOptions: { queries: { enabled: false } } })
  client.setQueryData(usersQuery.queryKey, users)
  client.setQueryData(meQuery.queryKey, { id: 1, username: 'owner', role: owner ? 'owner' : 'manager', permissions: [], has_pin: false })
  render(<QueryClientProvider client={client}><ToastProvider><UserList /></ToastProvider></QueryClientProvider>)
  return client
}

it('explains how to start an empty users list', () => {
  renderUsers([])
  expect(screen.getByText('0 accounts')).toBeDefined()
  expect(screen.getByText('No users yet. Add a user to create a staff account.')).toBeDefined()
  expect(screen.getByRole('link', { name: 'Add user' })).toBeDefined()
})

const pinUser: User = {
  id: 9, username: 'Grace', phone: null, role: 'manager', discount_limit_pct: '100.00', is_active: true, last_login: null,
  has_pin: true, pin_locked_until: '2099-01-01T00:00:00Z', permission_grants: [], permission_revokes: [], effective_permissions: [],
}

it('shows PIN and lock state and lets only the owner reset the PIN after confirmation', async () => {
  const post = vi.spyOn(api, 'post').mockResolvedValue({ data: {} })
  const client = renderUsers([pinUser], true)
  const invalidate = vi.spyOn(client, 'invalidateQueries')
  expect(screen.getByText('PIN set')).toBeDefined()
  expect(screen.getByText(/Locked until/)).toBeDefined()
  fireEvent.click(screen.getByRole('button', { name: 'Reset PIN for Grace' }))
  expect(screen.getByRole('dialog').textContent).toContain('Reset PIN for Grace?')
  fireEvent.click(screen.getByRole('button', { name: 'Reset PIN' }))
  await waitFor(() => expect(post).toHaveBeenCalledWith('/users/9/reset-pin'))
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ['auth', 'me'] })
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ['users'] })
})

it('does not offer PIN resets to a manager', () => {
  renderUsers([pinUser])
  expect(screen.queryByRole('button', { name: 'Reset PIN for Grace' })).toBeNull()
})

it('clears an expired PIN lock label without refreshing the user API', () => {
  vi.useFakeTimers()
  vi.setSystemTime(new Date('2026-12-09T09:00:00Z'))
  renderUsers([{ ...pinUser, pin_locked_until: '2026-12-09T09:01:00Z' }])
  expect(screen.getByText(/Locked until/)).toBeDefined()
  act(() => vi.advanceTimersByTime(60000))
  expect(screen.queryByText(/Locked until/)).toBeNull()
  expect(screen.getByText('PIN set')).toBeDefined()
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
