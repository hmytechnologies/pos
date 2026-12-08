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
