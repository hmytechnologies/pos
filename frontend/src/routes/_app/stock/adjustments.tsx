import { createFileRoute } from '@tanstack/react-router'
import { can } from '../../../features/auth/permissions'
import { Adjustments } from '../../../features/stock/Adjustments'

export const Route = createFileRoute('/_app/stock/adjustments')({
  validateSearch: (search: Record<string, unknown>): { product?: number } => {
    const product = Number(search.product)
    return Number.isSafeInteger(product) && product > 0 ? { product } : {}
  },
  component: AdjustmentsPage,
})

function AdjustmentsPage() {
  const { user } = Route.useRouteContext()
  const { product } = Route.useSearch()
  return <Adjustments key={product ?? ''} initialProduct={product} needsApproval={!can(user, 'stock_adjust')} />
}
