import { Link, Outlet } from '@tanstack/react-router'
import { PageHeading } from '../../components/ui'

export function SettingsLayout() {
  return (
    <>
      <PageHeading title="Settings" subtitle="Store details, receipt preferences and tax configuration." />
      <nav aria-label="Settings" className="mb-6 flex gap-5 overflow-x-auto border-b border-line sm:gap-7">
        {[
          { to: '/settings', label: 'Store profile' },
          { to: '/settings/receipt', label: 'Receipt and till' },
          { to: '/settings/tax', label: 'Tax rates' },
          { to: '/settings/setup', label: 'Setup checklist' },
        ].map((item) => (
          <Link
            key={item.to}
            to={item.to}
            activeOptions={{ exact: true }}
            className="shrink-0 border-b-2 border-transparent px-0.5 pt-1 pb-3 text-xs font-bold text-muted hover:text-ink aria-[current=page]:border-primary aria-[current=page]:text-accent-ink"
          >
            {item.label}
          </Link>
        ))}
      </nav>
      <Outlet />
    </>
  )
}
