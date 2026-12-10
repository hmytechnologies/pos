import { QueryClient } from '@tanstack/react-query'
import { afterEach, expect, it, vi } from 'vitest'
import { api } from '../../lib/api'
import { quoteQuery } from './api'
import { resumedFixture } from './held.fixture'

afterEach(() => vi.restoreAllMocks())

it('keys and requests quotes by tier so wholesale cannot reuse a retail quote', async () => {
  const lines = [{ product: 1, qty: '2' }]
  const post = vi.spyOn(api, 'post').mockResolvedValue({ data: resumedFixture.quote })
  const retail = quoteQuery(lines, null, 'retail')
  const wholesale = quoteQuery(lines, null, 'wholesale')
  expect(retail.queryKey).not.toEqual(wholesale.queryKey)
  const client = new QueryClient()
  await client.fetchQuery(wholesale)
  expect(post).toHaveBeenCalledWith('/cart/quote', { lines, price_tier: 'wholesale' }, expect.anything())
  client.clear()
})
