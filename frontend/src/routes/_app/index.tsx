import { Link, createFileRoute } from '@tanstack/react-router'
import { PageHeading, buttonClass, primaryButtonClass } from '../../components/ui'
import { can } from '../../features/auth/permissions'
import { Dashboard } from '../../features/reports/Dashboard'
import { SetupStatus } from '../../features/reports/SetupChecklist'

export const Route = createFileRoute('/_app/')({ component: Home })

function Home() {
  const { user } = Route.useRouteContext()
  if (can(user, 'view_reports')) return <Dashboard />
  return <>
    <PageHeading title={`Welcome, ${user.username}`} subtitle="Choose a section from the menu." />
    {can(user, 'manage_settings') && <SetupStatus />}
    <div className="flex flex-wrap gap-3">
      <Link to="/sell" className={primaryButtonClass}>Start selling</Link>
      <Link to="/sales" className={buttonClass}>View sales</Link>
    </div>
  </>
}
