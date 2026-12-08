import { Outlet, createFileRoute, redirect } from '@tanstack/react-router'
import { can } from '../../features/auth/permissions'

export const Route = createFileRoute('/_app/products')({
  beforeLoad: ({ context }) => {
    if (!can(context.user, 'manage_products')) throw redirect({ to: '/' })
  },
  component: Outlet,
})
