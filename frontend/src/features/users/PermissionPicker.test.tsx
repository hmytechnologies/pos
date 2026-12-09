import { fireEvent, render, screen } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import { PermissionPicker } from './PermissionPicker'

it('moves a code between grants and revokes without duplicating it', () => {
  const onChange = vi.fn()
  render(<PermissionPicker grants={['void_sale']} revokes={[]} onChange={onChange} />)
  fireEvent.change(screen.getByLabelText('Void sales'), { target: { value: 'revoke' } })
  expect(onChange).toHaveBeenLastCalledWith({ grants: [], revokes: ['void_sale'] })
  fireEvent.change(screen.getByLabelText('Void sales'), { target: { value: 'role' } })
  expect(onChange).toHaveBeenLastCalledWith({ grants: [], revokes: [] })
})

it('shows overrides distinctly and keeps each permission select labelled', () => {
  render(<PermissionPicker grants={['void_sale']} revokes={['approve']} onChange={vi.fn()} />)
  expect(screen.getByLabelText('Void sales').getAttribute('data-overridden')).toBe('true')
  expect(screen.getByLabelText('Approve with PIN').getAttribute('data-overridden')).toBe('true')
  expect(screen.getByLabelText('Manage users').getAttribute('data-overridden')).toBe('false')
  expect(screen.getAllByRole('combobox')).toHaveLength(12)
})

it('removes a revoke when the same permission is allowed', () => {
  const onChange = vi.fn()
  render(<PermissionPicker grants={[]} revokes={['void_sale']} onChange={onChange} />)
  fireEvent.change(screen.getByLabelText('Void sales'), { target: { value: 'grant' } })
  expect(onChange).toHaveBeenLastCalledWith({ grants: ['void_sale'], revokes: [] })
})
