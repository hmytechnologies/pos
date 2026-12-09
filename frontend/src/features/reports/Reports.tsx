import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link, useNavigate, useRouteContext, useSearch } from '@tanstack/react-router'
import { Alert, Card, Field, PageHeading, buttonClass, inputClass } from '../../components/ui'
import { apiErrors } from '../../lib/api'
import { formatDate } from '../../lib/format'
import { can } from '../auth/permissions'
import { saleCashiersQuery } from '../sales/api'
import { Pagination } from '../stock/Pagination'
import { dailySalesQuery, paymentsQuery, reportDraft, reportFilters, reportSearch, salesDetailQuery, type ReportFilters, type ReportSearch } from './api'
import { DailyTable, PaymentTable, SalesDetailTable, SalesTotals } from './ReportTables'
import './reports.css'

export function Reports() {
  const search = useSearch({ from: '/_app/reports' })
  const navigate = useNavigate({ from: '/reports' })
  const { user } = useRouteContext({ from: '/_app' })
  const validation = reportFilters(reportDraft(search))
  const valid = Object.keys(validation.errors).length === 0
  const updateSearch = (next: ReportSearch) => void navigate({ search: next })
  return <div className="reports-screen">
    <PageHeading title="Reports" subtitle="Review sales and payments. Date ranges include both days, in East Africa Time (EAT)." />
    <nav aria-label="Other reports" className="other-reports">
      <span>Other reports</span>
      {can(user, 'receive_stock') && <><Link to="/stock">Stock on hand</Link><Link to="/stock/movements">Stock movements</Link></>}
      <Link to="/sessions">Register sessions</Link>
    </nav>
    <nav aria-label="Sales reports" className="report-tabs">
      {([{ tab: 'daily', label: 'Daily summary' }, { tab: 'sales', label: 'Sales detail' }, { tab: 'payments', label: 'Payments' }] as const).map((item) =>
        <Link key={item.tab} to="/reports" search={{ ...search, tab: item.tab, offset: 0 }} aria-current={search.tab === item.tab ? 'page' : undefined}>{item.label}</Link>)}
    </nav>
    <Card className="reports-workspace">
      <ReportFilterForm key={`${search.date_from}|${search.date_to}|${search.cashier}`} search={search} onApply={updateSearch} initialErrors={validation.errors} />
      {!valid ? <p className="p-5 text-xs text-muted">Apply a valid date range and cashier to load this report.</p> : <>
        <div className="report-period"><span><strong>{formatDate(search.date_from)} – {formatDate(search.date_to)}</strong> · EAT</span><span>All amounts in TZS</span></div>
        {search.tab === 'daily' && <DailyReport filters={search} />}
        {search.tab === 'sales' && <SalesReport filters={search} onPage={(offset) => updateSearch({ ...search, offset })} />}
        {search.tab === 'payments' && <PaymentsReport filters={search} />}
      </>}
    </Card>
    <p className="report-definition mt-4">Gross includes VAT, before discounts and voids. Net = gross − discounts − voids. VAT is included in net sales.</p>
  </div>
}

function ReportFilterForm({ search, onApply, initialErrors }: { search: ReportSearch; onApply: (search: ReportSearch) => void; initialErrors: Record<string, string> }) {
  const [draft, setDraft] = useState(reportDraft(search))
  const [errors, setErrors] = useState(initialErrors)
  const cashiers = useQuery(saleCashiersQuery)
  return <form className="report-filters" noValidate onSubmit={(event) => {
    event.preventDefault()
    const result = reportFilters(draft)
    setErrors(result.errors)
    if (!Object.keys(result.errors).length) onApply({ ...search, ...result.filters })
  }}>
    {(['date_from', 'date_to'] as const).map((field) => <Field key={field} label={`Date ${field === 'date_from' ? 'from' : 'to'} (DD/MM/YYYY)`} error={errors[field]}>
      <input className={inputClass} value={draft[field]} placeholder="DD/MM/YYYY" inputMode="numeric" aria-invalid={Boolean(errors[field])}
        onChange={(event) => setDraft({ ...draft, [field]: event.target.value })} />
    </Field>)}
    <Field label="Cashier" error={errors.cashier}><select className={inputClass} value={draft.cashier} aria-invalid={Boolean(errors.cashier)}
      onChange={(event) => setDraft({ ...draft, cashier: event.target.value })}>
      <option value="">All cashiers</option>
      {cashiers.data?.map((cashier) => <option key={cashier.id} value={cashier.id}>{cashier.username}</option>)}
      {draft.cashier && !cashiers.data?.some((cashier) => String(cashier.id) === draft.cashier) && <option value={draft.cashier}>Cashier #{draft.cashier}</option>}
    </select></Field>
    <div className="report-filter-actions">
      <button type="submit" className={buttonClass}>Apply filters</button>
      <button type="button" className="min-h-10 px-2 text-xs font-bold underline underline-offset-4" onClick={() => {
        const today = { ...reportSearch({}), tab: search.tab }
        setDraft(reportDraft(today))
        setErrors({})
        onApply(today)
      }}>Today</button>
    </div>
    {cashiers.isError && <div className="report-filter-error"><Alert>Cashiers could not load. <button className="underline" type="button" onClick={() => void cashiers.refetch()}>Retry cashiers</button></Alert></div>}
  </form>
}

function ReportError({ error, retry }: { error: unknown; retry: () => void }) {
  const errors = apiErrors(error)
  return <div className="p-5"><Alert>{errors.message ?? (Object.values(errors.fields).join(' ') || 'Could not load this report.')} <button className="underline" onClick={retry}>Retry report</button></Alert></div>
}

function DailyReport({ filters }: { filters: ReportFilters }) {
  const summary = useQuery(dailySalesQuery(filters))
  if (summary.isPending) return <p role="status" className="report-loading">Loading daily summary...</p>
  if (summary.isError) return <ReportError error={summary.error} retry={() => void summary.refetch()} />
  return <DailyTable summary={summary.data} />
}

function SalesReport({ filters, onPage }: { filters: ReportFilters; onPage: (offset: number) => void }) {
  const sales = useQuery(salesDetailQuery(filters))
  if (sales.isPending) return <p role="status" className="report-loading">Loading sales detail...</p>
  if (sales.isError) return <ReportError error={sales.error} retry={() => void sales.refetch()} />
  return <>
    <div className="sales-report-totals"><h2>Totals for all matching sales</h2><SalesTotals totals={sales.data.totals} /></div>
    <p className="report-table-note">Voided sales have zero net sales. Recorded VAT is the original sale's VAT; the totals show VAT in net sales.</p>
    <SalesDetailTable sales={sales.data.results} />
    <Pagination count={sales.data.count} offset={filters.offset} pending={sales.isFetching} onChange={onPage} />
  </>
}

function PaymentsReport({ filters }: { filters: ReportFilters }) {
  const payments = useQuery(paymentsQuery(filters))
  if (payments.isPending) return <p role="status" className="report-loading">Loading payment summary...</p>
  if (payments.isError) return <ReportError error={payments.error} retry={() => void payments.refetch()} />
  return <>
    <p className="report-table-note">Received is applied to sales, after cash change. Reversed is returned by voids. Split payments can count one sale in more than one method.</p>
    <PaymentTable payments={payments.data} />
  </>
}
