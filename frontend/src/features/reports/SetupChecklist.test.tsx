import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen, within } from '@testing-library/react'
import type { ReactNode } from 'react'
import { afterEach, expect, it, vi } from 'vitest'
import { checklistQuery } from './api'
import { SetupChecklist, SetupStatus } from './SetupChecklist'
import { checklistFixture } from './reports.fixture'

vi.mock('@tanstack/react-router', () => ({
  Link: ({ to, children, ...props }: { to: string; children: ReactNode }) => <a href={to} {...props}>{children}</a>,
}))
afterEach(cleanup)

function show(ready = false, compact = false) {
  const client = new QueryClient({ defaultOptions: { queries: { enabled: false, gcTime: 0 } } })
  client.setQueryData(checklistQuery.queryKey, ready ? { ready: true, items: checklistFixture.items.map((item) => ({ ...item, done: true, missing: [] })) } : checklistFixture)
  render(<QueryClientProvider client={client}>{compact ? <SetupStatus /> : <SetupChecklist />}</QueryClientProvider>)
}

it('shows each missing step, done states and specific repair destinations', () => {
  show()
  expect(screen.getByText('Setup is not ready yet.')).toBeDefined()
  const missing = screen.getByRole('list', { name: 'Store profile: missing steps' })
  expect(within(missing).getByText('Legal name')).toBeDefined()
  expect(within(missing).getByText('Address')).toBeDefined()
  expect(screen.getAllByText('Done')).toHaveLength(3)
  for (const [name, path] of [['Store profile', '/settings'], ['Tax rates', '/settings/tax'], ['Payment methods', '/settings/receipt'], ['Products', '/products'], ['Users', '/users'], ['View tills', '/sell']]) {
    expect(screen.getByRole('link', { name }).getAttribute('href')).toBe(path)
  }
  expect(screen.getByText(/Register creation is not available/)).toBeDefined()
})

it('announces ready only from the server flag and keeps completed requirements reviewable', () => {
  show(true)
  expect(screen.getByText('Ready to go live.')).toBeDefined()
  expect(screen.getAllByText('Done')).toHaveLength(6)
  expect(screen.queryByText('Missing', { exact: true })).toBeNull()
})

it('keeps complete setup compact on home with a checklist link', () => {
  show(true, true)
  expect(screen.getByText('Setup complete.')).toBeDefined()
  expect(screen.getByRole('link', { name: 'Review checklist' }).getAttribute('href')).toBe('/settings/setup')
  expect(screen.queryByRole('heading', { name: 'Setup checklist' })).toBeNull()
})
