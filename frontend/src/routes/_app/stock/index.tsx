import { createFileRoute } from '@tanstack/react-router'
import { can } from '../../../features/auth/permissions'
import { StockList } from '../../../features/stock/StockList'

export const Route = createFileRoute('/_app/stock/')({
  component: StockPage,
})

function StockPage() {
  const { user } = Route.useRouteContext()
  return <StockList showCosts={can(user, 'view_cost_profit')} />
}
