import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { ToastProvider } from '../../components/Toast'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeAll, expect, it, vi } from 'vitest'
import { AxiosError, AxiosHeaders } from 'axios'
import { api } from '../../lib/api'
import { PinSetup } from './PinSetup'

beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function () { this.setAttribute('open', '') }
  HTMLDialogElement.prototype.close = function () { this.removeAttribute('open') }
})
afterEach(() => { cleanup(); vi.restoreAllMocks() })

function setup() {
  const client = new QueryClient()
  const invalidate = vi.spyOn(client, 'invalidateQueries')
  render(<QueryClientProvider client={client}><ToastProvider><PinSetup onClose={vi.fn()} /></ToastProvider></QueryClientProvider>)
  return invalidate
}

it('sets a private PIN with the current password and refreshes user and session data', async () => {
  const post = vi.spyOn(api, 'post').mockResolvedValue({ data: {} })
  const invalidate = setup()
  fireEvent.change(screen.getByLabelText('New PIN'), { target: { value: '483920' } })
  fireEvent.change(screen.getByLabelText('Current password'), { target: { value: 'manager-password' } })
  fireEvent.click(screen.getByRole('button', { name: 'Save PIN' }))
  expect(await screen.findByText(/Your PIN is set/)).toBeDefined()
  expect(post).toHaveBeenCalledWith('/auth/pin', { pin: '483920', password: 'manager-password' })
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ['auth', 'me'] })
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ['users'] })
})

it('validates the PIN locally and displays password refusal next to the password field', async () => {
  const post = vi.spyOn(api, 'post').mockRejectedValue(new AxiosError('bad', 'ERR', undefined, undefined, {
    status: 400, statusText: '', data: { password: ['Incorrect current password.'] }, headers: {}, config: { headers: new AxiosHeaders() },
  }))
  setup()
  fireEvent.click(screen.getByRole('button', { name: 'Save PIN' }))
  expect(screen.getByText('Enter a 4-6 digit PIN.')).toBeDefined()
  expect(post).not.toHaveBeenCalled()
  fireEvent.change(screen.getByLabelText('New PIN', { exact: false }), { target: { value: '1234' } })
  fireEvent.change(screen.getByLabelText('Current password', { exact: false }), { target: { value: 'wrong-password' } })
  fireEvent.click(screen.getByRole('button', { name: 'Save PIN' }))
  expect(await screen.findByText('Incorrect current password.')).toBeDefined()
  await waitFor(() => expect(screen.getByLabelText(/Current password/).getAttribute('aria-invalid')).toBe('true'))
})
