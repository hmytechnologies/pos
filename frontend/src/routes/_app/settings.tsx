import { createFileRoute, redirect } from '@tanstack/react-router'
import { can } from '../../features/auth/permissions'
import { SettingsLayout } from '../../features/settings/SettingsLayout'

export const Route = createFileRoute('/_app/settings')({
  beforeLoad: ({ context }) => {
    if (!can(context.user, 'manage_settings')) throw redirect({ to: '/' })
  },
  component: SettingsLayout,
})
