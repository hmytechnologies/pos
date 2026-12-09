import { createFileRoute, redirect } from '@tanstack/react-router'
import { can } from '../../features/auth/permissions'
import { StockLayout } from '../../features/stock/StockLayout'

export const Route = createFileRoute('/_app/stock')({
  beforeLoad: ({ context }) => {
    if (!can(context.user, 'receive_stock')) throw redirect({ to: '/' })
  },
  component: StockLayout,
})
