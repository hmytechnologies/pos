import { act, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { apiActivity } from '../../lib/api'
import { IDLE_LIMIT_MS, IDLE_WARN_MS, useIdleWarning } from './useIdleWarning'

beforeEach(() => vi.useFakeTimers())
afterEach(() => vi.useRealTimers())

it('warns at 28 minutes and expires at 30', () => {
  const onExpire = vi.fn()
  const { result } = renderHook(() => useIdleWarning(onExpire))
  act(() => vi.advanceTimersByTime(IDLE_WARN_MS - 1))
  expect(result.current.warning).toBe(false)
  act(() => vi.advanceTimersByTime(1))
  expect(result.current.warning).toBe(true)
  act(() => vi.advanceTimersByTime(IDLE_LIMIT_MS - IDLE_WARN_MS))
  expect(onExpire).toHaveBeenCalledOnce()
})

it('restarts the clock on every API response', () => {
  const onExpire = vi.fn()
  const { result } = renderHook(() => useIdleWarning(onExpire))
  act(() => vi.advanceTimersByTime(IDLE_WARN_MS))
  expect(result.current.warning).toBe(true)
  act(() => {
    apiActivity.dispatchEvent(new Event('response'))
  })
  expect(result.current.warning).toBe(false)
  act(() => vi.advanceTimersByTime(IDLE_LIMIT_MS - 1))
  expect(onExpire).not.toHaveBeenCalled()
})
