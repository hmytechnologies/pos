import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link, useRouteContext } from '@tanstack/react-router'
import { Alert, Card, PageHeading, buttonClass } from '../../components/ui'
import { apiErrors } from '../../lib/api'
import { formatDate } from '../../lib/format'
import { can } from '../auth/permissions'
import { dashboardQuery, reportSearch } from './api'
import { PaymentTable, SalesTotals, TopProducts } from './ReportTables'
import { SetupStatus } from './SetupChecklist'
import './reports.css'

export function Dashboard() {
  const { user } = useRouteContext({ from: '/_app' })
  const dashboard = useQuery(dashboardQuery())
  const [rank, setRank] = useState<'qty' | 'value'>('qty')
  return <div className="dashboard-screen">
    <PageHeading title="Today at a glance" subtitle={dashboard.data ? `${formatDate(dashboard.data.date)} · East Africa Time (EAT). All amounts in TZS.` : 'Today in East Africa Time (EAT). All amounts in TZS.'}
      actions={<Link to="/reports" search={reportSearch({})} className={buttonClass}>View reports</Link>} />
    {can(user, 'manage_settings') && <SetupStatus />}
    {dashboard.isPending && <p role="status" className="report-loading">Loading today's sales...</p>}
    {dashboard.isError && <Alert>{apiErrors(dashboard.error).message ?? "Could not load today's sales."} <button className="underline" onClick={() => void dashboard.refetch()}>Retry dashboard</button></Alert>}
    {dashboard.data && <>
      <Card className="mb-5"><SalesTotals totals={dashboard.data.totals} /></Card>
      <p className="report-definition">Gross includes VAT, before discounts and voids. Net = gross − discounts − voids. VAT is included in net sales.</p>
      <div className="dashboard-analysis">
        <div className="grid content-start gap-5">
          <Card>
            <div className="report-section-heading"><div><h2>Payment mix</h2><p>Net received by payment method, after reversals.</p></div></div>
            <PaymentTable payments={dashboard.data.payment_mix} compact />
          </Card>
          <Card className="low-stock-summary">
            <h2>Low stock</h2>
            <p><strong>{dashboard.data.low_stock_count}</strong> products at or below minimum stock.</p>
            {can(user, 'receive_stock') && <Link to="/stock/low-stock" className="report-text-link">View low stock</Link>}
          </Card>
        </div>
        <Card>
          <div className="report-section-heading">
            <div><h2>Top 10 products</h2><p>Completed sales only. Values after discounts.</p></div>
            <div className="report-switch" role="group" aria-label="Rank top products">
              <button type="button" aria-pressed={rank === 'qty'} onClick={() => setRank('qty')}>By quantity</button>
              <button type="button" aria-pressed={rank === 'value'} onClick={() => setRank('value')}>By value</button>
            </div>
          </div>
          <TopProducts products={rank === 'qty' ? dashboard.data.top_by_qty : dashboard.data.top_by_value} />
        </Card>
      </div>
    </>}
  </div>
}
