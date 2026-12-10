import { fireEvent, render, screen } from '@testing-library/react'
import { beforeAll, expect, test, vi } from 'vitest'
import { ConfirmDialog } from './ConfirmDialog'

beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function () { this.setAttribute('open', '') }
  HTMLDialogElement.prototype.close = function () { this.removeAttribute('open') }
})

test('confirms or cancels from an in-app dialog', () => {
  const onConfirm = vi.fn()
  const onCancel = vi.fn()
  render(<ConfirmDialog title="Deactivate amina?" confirmLabel="Deactivate user" onConfirm={onConfirm} onCancel={onCancel}>They are signed out.</ConfirmDialog>)
  const dialog = screen.getByRole('dialog', { name: 'Deactivate amina?' })
  fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
  expect(onCancel).toHaveBeenCalledOnce()
  fireEvent.click(screen.getByRole('button', { name: 'Deactivate user' }))
  expect(onConfirm).toHaveBeenCalledOnce()
  expect(dialog.textContent).toContain('They are signed out.')
})
