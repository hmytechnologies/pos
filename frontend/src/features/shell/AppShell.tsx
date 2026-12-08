import { useCallback } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link, Outlet, getRouteApi } from '@tanstack/react-router'
import { Icon } from '../../components/Icon'
import { buttonClass, primaryButtonClass } from '../../components/ui'
import { api } from '../../lib/api'
import { useLogout } from '../auth/api'
import { useIdleWarning } from '../auth/useIdleWarning'
import { healthQuery } from '../health/api'
import { HealthBadge } from '../health/HealthBadge'
import { visibleNav } from './nav'

const route = getRouteApi('/_app')

const ROLE_LABEL: Record<string, string> = {
  owner: 'Store owner',
  manager: 'Manager',
  cashier: 'Cashier',
  stock_keeper: 'Stock keeper',
}

export function AppShell() {
  const { user } = route.useRouteContext()
  const health = useQuery(healthQuery)
  const logout = useLogout()
  const expire = useCallback(() => location.assign(`/login?redirect=${encodeURIComponent(location.pathname)}`), [])
  const { warning } = useIdleWarning(expire)

  return (
    <div className="grid min-h-dvh grid-cols-1 grid-rows-[auto_1fr] sm:grid-cols-[90px_minmax(0,1fr)] sm:grid-rows-1">
      <a href="#main-content" className="sr-only z-10 rounded-control bg-surface px-4 py-3 font-bold focus:not-sr-only focus:absolute focus:top-3 focus:left-3">
        Skip to content
      </a>
      <aside className="flex items-center justify-between gap-5 bg-nav px-4 py-3 text-white sm:flex-col sm:justify-start sm:gap-0 sm:px-2.5 sm:pt-[25px] sm:pb-[18px]" aria-label="Main navigation">
        <Link to="/" className="flex shrink-0 items-center gap-2 sm:mb-[35px] sm:grid sm:justify-items-center sm:gap-2" aria-label="Retail POS home">
          <Icon name="grid" className="size-7 sm:size-[30px]" />
          <span className="text-sm font-extrabold tracking-[-0.3px] sm:text-[11px] sm:tracking-normal">Retail POS</span>
        </Link>
        <nav className="flex gap-2 sm:grid sm:w-full sm:gap-2.5" aria-label="Store">
          {visibleNav(user.permissions).map((item) => (
            <Link
              key={item.to}
              to={item.to}
              activeOptions={{ exact: item.to === '/' }}
              className="flex min-h-11 flex-col items-center justify-center gap-1 rounded-control px-3 py-2 text-xs font-semibold text-nav-muted hover:bg-[#24506e] hover:text-white aria-[current=page]:bg-white aria-[current=page]:text-accent-ink sm:min-h-[68px] sm:w-full sm:gap-[7px] sm:px-1 sm:py-2.5"
            >
              <Icon name={item.icon} className="size-[19px] sm:size-[23px]" />
              {item.label}
            </Link>
          ))}
        </nav>
      </aside>

      <div className="min-w-0">
        <header className="flex min-h-20 items-center justify-between gap-4 border-b border-line bg-surface px-5 sm:px-7">
          <span className="hidden text-sm font-extrabold sm:block">Retail POS</span>
          <div className="flex min-w-0 flex-1 items-center justify-between gap-4 sm:flex-none sm:justify-end sm:gap-5">
            <HealthBadge online={health.isPending ? undefined : health.isSuccess} />
            <div className="flex min-w-0 items-center gap-2.5 sm:border-l sm:border-line sm:pl-5">
              <span aria-hidden className="hidden size-9 shrink-0 place-items-center rounded-full bg-secondary text-[11px] font-extrabold text-nav uppercase sm:grid">
                {user.username.slice(0, 2)}
              </span>
              <span className="min-w-0">
                <strong className="block max-w-40 truncate text-xs" title={user.username}>{user.username}</strong>
                <small className="block text-[11px] text-muted">{ROLE_LABEL[user.role ?? ''] ?? user.role}</small>
              </span>
              <button type="button" className={`${buttonClass} ml-2`} onClick={() => logout.mutate()} disabled={logout.isPending}>
                Sign out
              </button>
            </div>
          </div>
        </header>

        {warning && (
          <div role="alert" className="flex flex-wrap items-center justify-between gap-3 border-b border-[#f1dcc0] bg-warning-soft px-5 py-4 text-xs font-semibold text-warning sm:px-7">
            <p>Your session has been idle. You'll be signed out in 2 minutes.</p>
            {/* Any API call resets the server's idle clock, so /auth/me is enough to stay in. */}
            <button type="button" className={primaryButtonClass} onClick={() => void api.get('/auth/me')}>
              Stay signed in
            </button>
          </div>
        )}

        <main id="main-content" tabIndex={-1} className="px-5 py-6 sm:p-7">
          <div className="mx-auto max-w-[1320px]">
            <Outlet />
          </div>
        </main>
      </div>
    </div>
  )
}
