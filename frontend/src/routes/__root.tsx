import type { QueryClient } from '@tanstack/react-query'
import { Outlet, createRootRouteWithContext } from '@tanstack/react-router'
import { useQuery } from '@tanstack/react-query'
import { healthQuery } from '../features/health/api'
import { HealthBadge } from '../features/health/HealthBadge'

export const Route = createRootRouteWithContext<{ queryClient: QueryClient }>()({
  component: AppShell,
})

/** Layout from the Duka reference: navy sidebar, white top bar, light canvas. */
function AppShell() {
  const health = useQuery(healthQuery)
  return (
    <div className="flex min-h-screen">
      <aside className="flex w-[90px] shrink-0 flex-col items-center bg-nav px-2.5 pt-6 pb-4 text-white">
        <span className="text-[19px] font-extrabold tracking-[-0.7px]">
          duka<span className="text-[#77c3ed]">.</span>
        </span>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-[84px] items-center justify-end border-b border-line bg-surface px-[30px]">
          <HealthBadge online={health.isPending ? undefined : health.isSuccess} />
        </header>
        <main className="flex-1 p-7">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
