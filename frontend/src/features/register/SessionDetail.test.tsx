import type { ReactNode } from 'react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { api, type Schemas } from '../../lib/api'
import { SessionDetail } from './SessionDetail'
import { closedFixture, sessionFixture } from './register.fixture'

vi.mock('@tanstack/react-router', () => ({
  useRouteContext: () => ({ user: { id: 2, username: 'cashier', permissions: [] } }),
  Link: ({ children, to, className }: { children: ReactNode; to: string; className?: string }) => <a href={to} className={className}>{children}</a>,
}))
afterEach(() => { cleanup(); vi.restoreAllMocks() })

function detail(data: Schemas['RegisterSessionDetail']) {
  vi.spyOn(api, 'get').mockResolvedValue({ data })
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })
  render(<QueryClientProvider client={client}><SessionDetail id={data.id} /></QueryClientProvider>)
}

it('shows and prints the frozen summary without requesting a live X-report', async () => {
  const print = vi.spyOn(window, 'print').mockImplementation(() => {})
  detail(closedFixture)
  await screen.findByRole('heading', { name: 'Closing summary', level: 1 })
  expect(screen.getByText('Closed · read-only')).toBeDefined()
  expect(screen.getByText('Variance · Short')).toBeDefined()
  fireEvent.click(screen.getByRole('button', { name: 'Print' }))
  expect(print).toHaveBeenCalledOnce()
  expect(api.get).toHaveBeenCalledTimes(1)
  expect(api.get).toHaveBeenCalledWith('/register-sessions/7')
  expect(screen.queryByRole('link', { name: 'View X-report' })).toBeNull()
})

it('links only the cashier’s own open session to the current X-report', async () => {
  detail({ ...sessionFixture, summary: null })
  const link = await screen.findByRole('link', { name: 'View X-report' })
  expect(link.getAttribute('href')).toBe('/register/x-report')
  expect(screen.queryByRole('button', { name: 'Print' })).toBeNull()
})

it('does not offer a current X-report for someone else’s open session', async () => {
  detail({ ...sessionFixture, cashier: 3, summary: null })
  await screen.findByText('This register is still open')
  expect(screen.queryByRole('link', { name: 'View X-report' })).toBeNull()
})
