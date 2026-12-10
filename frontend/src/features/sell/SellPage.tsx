import { useQuery } from '@tanstack/react-query'
import { getRouteApi } from '@tanstack/react-router'
import { Alert, buttonClass } from '../../components/ui'
import { apiErrors } from '../../lib/api'
import { currentSessionQuery } from './api'
import { OpenRegister } from './OpenRegister'
import { PointOfSale } from './PointOfSale'
import './sell.css'

const route = getRouteApi('/_app')

export function SellPage() {
  const { user } = route.useRouteContext()
  const session = useQuery(currentSessionQuery)
  if (session.isPending) return <p role="status" className="text-muted">Checking your register...</p>
  if (session.isError) return <div className="grid justify-items-start gap-4"><Alert>{apiErrors(session.error).message}</Alert><button type="button" className={buttonClass} onClick={() => void session.refetch()}>Try again</button></div>
  return session.data ? <PointOfSale session={session.data} user={user} /> : <OpenRegister cashier={user.username} />
}
