import { useQuery } from '@tanstack/react-query'
import { Link, useRouteContext } from '@tanstack/react-router'
import { Alert, Card, PageHeading, buttonClass } from '../../components/ui'
import { apiErrors } from '../../lib/api'
import { formatDateTime, formatTZS } from '../../lib/format'
import { sessionQuery } from './api'
import { ReportPrint, ReportTotals } from './Report'

export function SessionDetail({ id }: { id: number }) {
  const { user } = useRouteContext({ from: '/_app' })
  const session = useQuery(sessionQuery(id))
  if (session.isPending) return <p role="status">Loading register session...</p>
  if (session.isError) return <Alert>{apiErrors(session.error).message ?? 'Could not load this session.'} <button className="underline" onClick={() => void session.refetch()}>Retry session</button></Alert>
  const data = session.data
  const summary = data.summary
  return <div className="register-screen">
    <Link className="register-back" to="/sessions">Back to sessions</Link>
    <PageHeading title={data.status === 'closed' ? 'Closing summary' : 'Open register session'}
      subtitle={`${data.register_name} (${data.register_code}) · ${data.cashier_username} · Session #${data.id}`}
      actions={<div className="flex flex-wrap gap-2">{summary && <button type="button" className={buttonClass} onClick={() => window.print()}>Print</button>}<Link to="/sell" className={buttonClass}>Back to till</Link></div>} />
    {summary ? <>
      <Card className="register-section register-record">
        <h2>{summary.store_name ? `${summary.store_name} · ` : ''}Branch {summary.branch_code}</h2>
        {!summary.store_name && <p className="register-help mb-5">Store name was not configured when this session closed.</p>}<dl>
          <div><dt>Status</dt><dd>Closed · read-only</dd></div>
          <div><dt>Opened (EAT)</dt><dd>{formatDateTime(summary.opened_at)}</dd></div>
          <div><dt>Closed (EAT)</dt><dd>{formatDateTime(summary.closed_at)}</dd></div>
          <div><dt>Variance threshold</dt><dd>{formatTZS(summary.variance_threshold)}</dd></div>
          <div><dt>Note</dt><dd>{summary.close_note || 'No note required'}</dd></div>
          <div><dt>Variance accepted by</dt><dd>{summary.variance_approver || 'No approval required'}</dd></div>
        </dl>
      </Card><ReportTotals report={summary} /><ReportPrint report={summary} />
    </> : <Card className="register-section"><h2>{data.status === 'open' ? 'This register is still open' : 'Closing summary unavailable'}</h2>
      <p className="register-help">Opened {formatDateTime(data.opened_at)} EAT.{data.status === 'open' ? ' Final cash totals are recorded when the cashier closes the register.' : ' The server did not return a closing summary. Retry the session or contact your manager.'}</p>
      {data.status === 'open' && data.cashier === user.id && <Link className={`${buttonClass} mt-4`} to="/register/x-report">View X-report</Link>}
    </Card>}
  </div>
}
