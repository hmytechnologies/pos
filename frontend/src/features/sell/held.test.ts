import { afterEach, expect, it, vi } from 'vitest'
import { api } from '../../lib/api'
import { heldCartLines, isEarlierEATDay } from './held'
import { heldProduct, resumedFixture } from './held.fixture'
import { validQty } from './cart'

afterEach(() => vi.restoreAllMocks())

it('compares calendar days in EAT, including the midnight UTC boundary', () => {
  const now = new Date('2026-12-09T21:00:00Z')
  expect(isEarlierEATDay('2026-12-09T20:59:59Z', now)).toBe(true)
  expect(isEarlierEATDay('2026-12-09T21:00:00Z', now)).toBe(false)
  expect(isEarlierEATDay('2026-12-10T01:00:00Z', now)).toBe(false)
})

it('rebuilds till lines from the resume quote alone, with exact quantities', () => {
  const get = vi.spyOn(api, 'get')
  const lines = heldCartLines(resumedFixture.quote)
  expect(lines).toEqual([{ product: 1, qty: '2', snapshot: { ...heldProduct, wholesale_price: undefined } }])
  expect(validQty(lines[0].qty, lines[0].snapshot.allows_fraction)).toBe(true)
  const fractional = { ...resumedFixture.quote, lines: [{ ...resumedFixture.quote.lines[0], allows_fraction: true, qty: '0.125' }] }
  expect(heldCartLines(fractional)[0].qty).toBe('0.125')
  expect(heldCartLines({ ...resumedFixture.quote, lines: [] })).toEqual([])
  expect(get).not.toHaveBeenCalled()
})
