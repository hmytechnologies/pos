import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { ToastProvider, useToast } from './Toast'

function Actions() {
  const toast = useToast()
  return <>
    <button onClick={() => toast('Product saved')}>Save</button>
    <button onClick={() => toast('Could not save. Try again.', 'error')}>Fail</button>
  </>
}

afterEach(() => { cleanup(); vi.useRealTimers() })

it('announces success politely, replaces it with an assertive error, and dismisses', () => {
  render(<ToastProvider><Actions /></ToastProvider>)
  fireEvent.click(screen.getByText('Save'))
  expect(screen.getByRole('status').textContent).toBe('Product saved')
  fireEvent.click(screen.getByText('Fail'))
  expect(screen.queryByText('Product saved')).toBeNull()
  expect(screen.getByRole('alert').textContent).toBe('Could not save. Try again.')
  fireEvent.click(screen.getByRole('button', { name: 'Dismiss notification' }))
  expect(screen.queryByRole('alert')).toBeNull()
})

it('auto-dismisses after four seconds, but not while hovered or focused', () => {
  vi.useFakeTimers()
  render(<ToastProvider><Actions /></ToastProvider>)
  fireEvent.click(screen.getByText('Save'))
  act(() => vi.advanceTimersByTime(3999))
  expect(screen.getByText('Product saved')).toBeDefined()
  fireEvent.mouseEnter(screen.getByText('Product saved').parentElement!)
  act(() => vi.advanceTimersByTime(5000))
  expect(screen.getByText('Product saved')).toBeDefined()
  const dismiss = screen.getByRole('button', { name: 'Dismiss notification' })
  fireEvent.focus(dismiss)
  fireEvent.mouseLeave(screen.getByText('Product saved').parentElement!)
  act(() => vi.advanceTimersByTime(5000))
  expect(screen.getByText('Product saved')).toBeDefined()
  fireEvent.blur(dismiss)
  act(() => vi.advanceTimersByTime(4000))
  expect(screen.queryByText('Product saved')).toBeNull()
})

it('keeps the notification and dismiss button inside an open modal', async () => {
  render(<ToastProvider><dialog open aria-label="Edit product"><Actions /></dialog></ToastProvider>)
  await act(async () => {})
  fireEvent.click(screen.getByText('Save'))
  const dialog = screen.getByRole('dialog')
  expect(within(dialog).getByText('Product saved')).toBeDefined()
  fireEvent.click(within(dialog).getByRole('button', { name: 'Dismiss notification' }))
  expect(screen.queryByText('Product saved')).toBeNull()
})
