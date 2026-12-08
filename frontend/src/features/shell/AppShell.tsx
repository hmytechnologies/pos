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

/** Layout from the Duka reference: navy rail, white top bar, light canvas. */
export function AppShell() {
  const { user } = route.useRouteContext()
  const health = useQuery(healthQuery)
  const logout = useLogout()
  const expire = useCallback(() => location.assign(`/login?redirect=${encodeURIComponent(location.pathname)}`), [])
  const { warning } = useIdleWarning(expire)

  return (
    <div className="grid min-h-screen grid-cols-[90px_minmax(0,1fr)]">
      <aside className="flex flex-col items-center bg-nav px-2.5 pt-[25px] pb-[18px] text-white" aria-label="Main navigation">
        <Link to="/" className="mb-[38px] grid justify-items-center gap-[5px]" aria-label="Home">
          <Icon name="store" className="size-9" />
          <span className="text-[19px] font-extrabold tracking-[-0.7px]">
            duka<span className="text-[#77c3ed]">.</span>
          </span>
        </Link>
        <nav className="grid w-full gap-2.5" aria-label="Store">
          {visibleNav(user.permissions).map((item) => (
            <Link
              key={item.to}
              to={item.to}
              activeOptions={{ exact: item.to === '/' }}
              className="flex min-h-[68px] w-full flex-col items-center justify-center gap-[7px] rounded-[11px] px-1 py-2.5 text-xs font-semibold text-nav-muted hover:bg-[#24506e] hover:text-white aria-[current=page]:bg-white aria-[current=page]:text-accent-ink"
            >
              <Icon name={item.icon} className="size-[23px]" />
              {item.label}
            </Link>
          ))}
        </nav>
      </aside>

      <div className="min-w-0">
        <header className="flex h-[84px] items-center justify-between gap-5 border-b border-line bg-surface px-[30px]">
          <span />
          <div className="flex items-center gap-[23px]">
            <HealthBadge online={health.isPending ? undefined : health.isSuccess} />
            <div className="flex items-center gap-2.5 border-l border-line pl-[23px]">
              <span aria-hidden className="grid size-9 place-items-center rounded-full bg-[#ffe8d5] text-[11px] font-extrabold text-[#875328] uppercase">
                {user.username.slice(0, 2)}
              </span>
              <span>
                <strong className="block text-xs">{user.username}</strong>
                <small className="block text-[11px] text-muted">{ROLE_LABEL[user.role ?? ''] ?? user.role}</small>
              </span>
              <button type="button" className={`${buttonClass} ml-2`} onClick={() => logout.mutate()} disabled={logout.isPending}>
                Sign out
              </button>
            </div>
          </div>
        </header>

        {warning && (
          <div role="alert" className="flex items-center justify-between gap-4 border-b border-[#f1dcc0] bg-warning-soft px-[30px] py-3 text-xs font-semibold text-warning">
            You'll be signed out in 2 minutes because nothing has happened for a while.
            {/* Any API call resets the server's idle clock, so /auth/me is enough to stay in. */}
            <button type="button" className={primaryButtonClass} onClick={() => void api.get('/auth/me')}>
              Stay signed in
            </button>
          </div>
        )}

        <main className="p-7">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
