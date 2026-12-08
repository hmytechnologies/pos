import { Outlet, createFileRoute, redirect } from '@tanstack/react-router'
import { can } from '../../features/auth/permissions'

// The API refuses these calls with 403 anyway; this keeps people without the permission off the screens.
export const Route = createFileRoute('/_app/users')({
  beforeLoad: ({ context }) => {
    if (!can(context.user, 'manage_users')) throw redirect({ to: '/' })
  },
  component: Outlet,
})
