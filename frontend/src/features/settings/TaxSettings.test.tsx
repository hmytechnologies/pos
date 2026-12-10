import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { ToastProvider } from '../../components/Toast'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { api } from '../../lib/api'
import { TaxSettings } from './TaxSettings'
import { fiscalCodesQuery, profileQuery, taxRatesQuery, type TaxRate } from './api'

afterEach(() => vi.restoreAllMocks())

it('only offers editing for future rates, switches tables and posts plain API dates', async () => {
  const post = vi.spyOn(api, 'post').mockResolvedValue({ data: {} })
  const client = new QueryClient({ defaultOptions: { queries: { enabled: false } } })
  client.setQueryData(profileQuery.queryKey, { jurisdiction: 'ZNZ', fiscal_provider: { label: 'Not configured' } })
  const rates: TaxRate[] = [
    { id: 1, category: 'standard', jurisdiction: 'ZNZ', rate: '15.0000', effective_from: '2020-01-01', effective_to: null },
    { id: 2, category: 'standard', jurisdiction: 'ZNZ', rate: '17.5000', effective_from: '2099-01-01', effective_to: null },
    { id: 3, category: 'standard', jurisdiction: 'ZNZ', rate: '14.0000', effective_from: '2018-01-01', effective_to: '2019-12-31' },
  ]
  client.setQueryData(taxRatesQuery('ZNZ').queryKey, rates)
  client.setQueryData(taxRatesQuery('TZ_MAINLAND').queryKey, [{ ...rates[0], id: 4, jurisdiction: 'TZ_MAINLAND', rate: '18.0000' }])
  client.setQueryData(fiscalCodesQuery.queryKey, [])
  render(<QueryClientProvider client={client}><ToastProvider><TaxSettings /></ToastProvider></QueryClientProvider>)

  expect(screen.getAllByRole('button', { name: /^Edit / })).toHaveLength(1)
  expect(screen.getAllByRole('button', { name: /^Delete / })).toHaveLength(1)
  expect(screen.getByText('Current')).toBeDefined()
  expect(screen.getByText('Scheduled')).toBeDefined()
  expect(screen.getByText('Ended')).toBeDefined()
  fireEvent.click(screen.getByRole('button', { name: /^Edit / }))
  expect(screen.getByLabelText('Rate (%)').getAttribute('value')).toBe('17.5000')
  fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
  fireEvent.change(screen.getByLabelText('View jurisdiction'), { target: { value: 'TZ_MAINLAND' } })
  expect(screen.getByText('18%')).toBeDefined()
  expect(screen.getByText(/Store jurisdiction: Zanzibar/)).toBeDefined()
  expect(screen.queryByText('15%')).toBeNull()
  fireEvent.change(screen.getByLabelText('Rate (%)'), { target: { value: '19.1250' } })
  fireEvent.change(screen.getByLabelText('Effective from (DD/MM/YYYY)'), { target: { value: '31/12/2099' } })
  fireEvent.click(screen.getByRole('button', { name: 'Add rate' }))
  await waitFor(() => expect(post).toHaveBeenCalledWith('/tax/rates', {
    jurisdiction: 'TZ_MAINLAND', category: 'standard', rate: '19.1250', effective_from: '2099-12-31',
  }))
  expect(await screen.findByText('Tax rate added')).toBeDefined()
})
