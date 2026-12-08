import { createFileRoute } from '@tanstack/react-router'
import { PageHeading } from '../../components/ui'

export const Route = createFileRoute('/_app/')({ component: Home })

function Home() {
  const { user } = Route.useRouteContext()
  return <PageHeading title={`Welcome, ${user.username}`} subtitle="The till and reports arrive in the next milestones." />
}
