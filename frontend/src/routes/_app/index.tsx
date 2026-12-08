import { createFileRoute } from '@tanstack/react-router'
import { Card, PageHeading } from '../../components/ui'

export const Route = createFileRoute('/_app/')({ component: Home })

function Home() {
  const { user } = Route.useRouteContext()
  return (
    <>
      <PageHeading title={`Welcome, ${user.username}`} subtitle="You're signed in to Retail POS." />
      <Card className="px-6 py-7">
        <h2 className="text-[15px] font-extrabold">Your workspace</h2>
        <p className="mt-2 max-w-prose text-xs leading-relaxed text-muted">
          Use the navigation to access the tools available to your account.
        </p>
      </Card>
    </>
  )
}
