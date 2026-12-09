import { useQuery } from '@tanstack/react-query'
import { Link, Navigate, useNavigate } from '@tanstack/react-router'
import { Alert, PageHeading, buttonClass } from '../../components/ui'
import { apiErrors, type Schemas } from '../../lib/api'
import { formatDateTime } from '../../lib/format'
import { currentSessionQuery } from '../sell/api'
import { CloseRegister } from './CloseRegister'
import { xReportQuery } from './api'
import { ReportPrint, ReportTotals } from './Report'

export function CurrentRegister({ close = false }: { close?: boolean }) {
  const session = useQuery(currentSessionQuery)
  const navigate = useNavigate()
  if (session.isPending) return <p role="status">Checking your register...</p>
  if (session.isError) return <Alert>{apiErrors(session.error).message} <button className="underline" onClick={() => void session.refetch()}>Retry register</button></Alert>
  if (!session.data) return <Navigate to="/sell" replace />
  const data = session.data
  return <div className="register-screen">
    <Link to="/sell" className="register-back">Back to till</Link>
    <PageHeading title={close ? 'Close register' : 'X-report'} subtitle={`${data.register_name} (${data.register_code}) · ${data.cashier_username} · Opened ${formatDateTime(data.opened_at)} EAT`}
      actions={!close && <Link to="/register/close" className={buttonClass}>Close register</Link>} />
    {close ? <CloseRegister session={data} onClosed={(detail) => { void navigate({ to: '/sessions/$sessionId', params: { sessionId: detail.id } }) }} />
      : <XReport session={data} />}
  </div>
}

function XReport({ session }: { session: Schemas['RegisterSession'] }) {
  const report = useQuery(xReportQuery(session.id))
  return <>
    <div className="register-toolbar"><p>Running totals. Viewing or printing this report does not close the register.</p><div className="flex gap-2">
      <button className={buttonClass} disabled={report.isFetching} onClick={() => void report.refetch()}>Refresh</button>
      <button className={buttonClass} disabled={!report.data || report.isError} onClick={() => window.print()}>Print</button>
    </div></div>
    {report.isPending && <p role="status">Loading X-report...</p>}
    {report.isError && <Alert>{apiErrors(report.error).message ?? 'Could not load this report.'} <Link className="underline" to="/sessions/$sessionId" params={{ sessionId: session.id }}>View session record</Link></Alert>}
    {report.data && !report.isError && <><p className="register-help mb-4">Generated {formatDateTime(report.data.generated_at)} EAT. Refresh for the latest totals.</p>
      <ReportTotals report={report.data} /><ReportPrint report={report.data} /></>}
  </>
}
