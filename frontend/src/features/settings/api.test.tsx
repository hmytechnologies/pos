import type { ReactNode } from 'react'
import { ToastProvider } from '../../components/Toast'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, renderHook } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { api } from '../../lib/api'
import { profileQuery, useUpdateProfile } from './api'

afterEach(() => vi.restoreAllMocks())

it('invalidates the profile and both jurisdiction tables after changing the store jurisdiction', async () => {
  const client = new QueryClient()
  const invalidate = vi.spyOn(client, 'invalidateQueries').mockResolvedValue()
  const patch = vi.spyOn(api, 'patch').mockResolvedValue({ data: {} })
  const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}><ToastProvider>{children}</ToastProvider></QueryClientProvider>
  const { result } = renderHook(useUpdateProfile, { wrapper })
  await act(() => result.current.mutateAsync({ jurisdiction: 'TZ_MAINLAND' }))
  expect(patch).toHaveBeenCalledWith('/store/profile', { jurisdiction: 'TZ_MAINLAND' })
  expect(invalidate).toHaveBeenCalledWith({ queryKey: profileQuery.queryKey })
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ['tax', 'rates'] })
})
