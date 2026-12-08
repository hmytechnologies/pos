import { Link, Outlet } from '@tanstack/react-router'
import { PageHeading } from '../../components/ui'
import '../products/products.css'
import './stock.css'

export function StockLayout() {
  return (
    <>
      <PageHeading title="Stock" subtitle="Track stock on hand, record opening balances and receive goods." />
      <nav aria-label="Stock" className="mb-6 flex gap-5 overflow-x-auto border-b border-line sm:gap-7">
        {[
          { to: '/stock', label: 'Stock on hand', exact: true },
          { to: '/stock/movements', label: 'Movements', exact: true },
          { to: '/stock/receipts', label: 'Goods receiving', exact: false },
          { to: '/stock/opening', label: 'Opening stock', exact: true },
        ].map((item) => <Link key={item.to} to={item.to} activeOptions={{ exact: item.exact }} className="shrink-0 border-b-2 border-transparent px-0.5 pt-1 pb-3 text-xs font-bold text-muted hover:text-ink aria-[current=page]:border-primary aria-[current=page]:text-accent-ink">{item.label}</Link>)}
      </nav>
      <Outlet />
    </>
  )
}
