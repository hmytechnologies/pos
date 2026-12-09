import { createFileRoute, redirect } from '@tanstack/react-router'
import { can } from '../../features/auth/permissions'
import { Reports } from '../../features/reports/Reports'
import { reportSearch } from '../../features/reports/api'

export const Route = createFileRoute('/_app/reports')({
  validateSearch: (search) => reportSearch(search),
  beforeLoad: ({ context }) => {
    if (!can(context.user, 'view_reports')) throw redirect({ to: '/' })
  },
  component: Reports,
})
