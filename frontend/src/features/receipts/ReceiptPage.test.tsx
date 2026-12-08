import { StrictMode, type ReactNode } from 'react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { api } from '../../lib/api'
import { ReceiptPage } from './ReceiptPage'
import { receiptFixture } from './receipt.fixture'

vi.mock('@tanstack/react-router', () => ({
  Link: ({ children }: { children: ReactNode }) => <a href="/sell">{children}</a>,
}))

afterEach(() => { cleanup(); vi.restoreAllMocks() })

it('posts one audited reprint under StrictMode and does not repeat on refetch or rerender', async () => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })
  const get = vi.spyOn(api, 'get')
  const post = vi.spyOn(api, 'post').mockResolvedValue({ data: { ...receiptFixture, copy_label: 'COPY' } })
  const view = () => <StrictMode><QueryClientProvider client={client}><ReceiptPage saleId={1} copy /></QueryClientProvider></StrictMode>
  const rendered = render(view())
  expect(await screen.findByText('COPY')).toBeDefined()
  rendered.rerender(view())
  await client.refetchQueries()
  expect(post).toHaveBeenCalledTimes(1)
  expect(post).toHaveBeenCalledWith('/sales/1/receipt/reprint')
  expect(get).not.toHaveBeenCalled()
})

it('loads an original without writing a reprint and prints only on request', async () => {
  vi.spyOn(api, 'get').mockResolvedValue({ data: receiptFixture })
  const post = vi.spyOn(api, 'post')
  const print = vi.spyOn(window, 'print').mockImplementation(() => {})
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })
  render(<QueryClientProvider client={client}><ReceiptPage saleId={1} copy={false} /></QueryClientProvider>)
  await screen.findByRole('heading', { name: 'Retail POS' })
  expect(print).not.toHaveBeenCalled()
  fireEvent.click(screen.getByRole('button', { name: 'Print' }))
  expect(print).toHaveBeenCalledTimes(1)
  expect(post).not.toHaveBeenCalled()
})

it('offers an explicit retry after a failed reprint, never an automatic POST retry', async () => {
  const post = vi.spyOn(api, 'post').mockRejectedValueOnce(new Error('Offline'))
    .mockResolvedValue({ data: { ...receiptFixture, copy_label: 'COPY' } })
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })
  render(<QueryClientProvider client={client}><ReceiptPage saleId={1} copy /></QueryClientProvider>)
  await screen.findByRole('alert')
  expect(post).toHaveBeenCalledTimes(1)
  fireEvent.click(screen.getByRole('button', { name: 'Retry receipt' }))
  await waitFor(() => expect(screen.getByText('COPY')).toBeDefined())
  expect(post).toHaveBeenCalledTimes(2)
})
