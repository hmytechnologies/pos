import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link, useNavigate, useRouteContext } from '@tanstack/react-router'
import { Alert, Card, Field, PageHeading, buttonClass, inputClass } from '../../components/ui'
import { apiErrors } from '../../lib/api'
import { formatDateTime, formatTZS } from '../../lib/format'
import { can } from '../auth/permissions'
import { usersQuery } from '../users/api'
import { Pagination } from '../stock/Pagination'
import { EMPTY_FILTERS, historyFilters, salesQuery } from './api'
import '../products/products.css'
import './sales.css'

export function SalesList() {
  const { user } = useRouteContext({ from: '/_app' })
  const navigate = useNavigate()
  const [draft, setDraft] = useState(EMPTY_FILTERS)
  const [filters, setFilters] = useState(EMPTY_FILTERS)
  const [fields, setFields] = useState<Record<string, string>>({})
  const sales = useQuery(salesQuery(filters))
  // shortcut: managers cannot list users, switch to GET /api/sales/cashiers when the backend PR merges
  const cashiers = useQuery({ ...usersQuery, enabled: can(user, 'manage_users') })
  const errors = { ...apiErrors(sales.error).fields, ...fields }
  const textFilter = (field: 'date_from' | 'date_to' | 'number' | 'min_total' | 'max_total', label: string, placeholder?: string) =>
    <Field label={label} error={errors[field]}><input className={inputClass} value={draft[field]} placeholder={placeholder}
      maxLength={field === 'number' ? 30 : undefined} inputMode={field.startsWith('date') ? 'numeric' : field.includes('total') ? 'decimal' : 'text'}
      aria-invalid={Boolean(errors[field])} onChange={(event) => setDraft({ ...draft, [field]: event.target.value })} /></Field>

  return <div className="sales-history">
    <PageHeading title="Sales" subtitle="Find a sale, view its receipt, or void a same-day transaction. All dates and times are EAT." />
    {sales.isError && <div className="mb-4"><Alert>{apiErrors(sales.error).message ?? 'Could not load sales.'} <button type="button" className="underline" onClick={() => void sales.refetch()}>Retry sales</button></Alert></div>}
    <Card className="sales-workspace">
      <form className="sales-filters" noValidate onSubmit={(event) => {
        event.preventDefault()
        const result = historyFilters(draft)
        setFields(result.errors)
        if (!Object.keys(result.errors).length) setFilters(result.filters)
      }}>
        {textFilter('number', 'Sale number', 'Search sale number')}
        <Field label="Status" error={errors.status}><select className={inputClass} value={draft.status} aria-invalid={Boolean(errors.status)}
          onChange={(event) => setDraft({ ...draft, status: event.target.value as typeof draft.status })}>
          <option value="">All statuses</option><option value="completed">Completed</option><option value="voided">Voided</option>
        </select></Field>
        {textFilter('date_from', 'Date from (DD/MM/YYYY)', 'DD/MM/YYYY')}
        {textFilter('date_to', 'Date to (DD/MM/YYYY)', 'DD/MM/YYYY')}
        {can(user, 'manage_users') && <Field label="Cashier" error={errors.cashier}><select className={inputClass} value={draft.cashier}
          disabled={cashiers.isPending || cashiers.isError} aria-invalid={Boolean(errors.cashier)}
          onChange={(event) => setDraft({ ...draft, cashier: event.target.value })}>
          <option value="">{cashiers.isPending ? 'Loading cashiers...' : 'All cashiers'}</option>
          {cashiers.data?.map((cashier) => <option key={cashier.id} value={cashier.id}>{cashier.username}</option>)}
        </select></Field>}
        {textFilter('min_total', 'Minimum total (TZS)', 'No minimum')}
        {textFilter('max_total', 'Maximum total (TZS)', 'No maximum')}
        <div className="sales-filter-actions">
          <button className={buttonClass} type="submit">Apply filters</button>
          <button className="text-xs font-bold underline underline-offset-4 min-h-10 px-2" type="button"
            onClick={() => { setDraft(EMPTY_FILTERS); setFilters(EMPTY_FILTERS); setFields({}) }}>Clear</button>
        </div>
        {cashiers.isError && can(user, 'manage_users') && <Alert>Cashiers could not load. <button className="underline" type="button" onClick={() => void cashiers.refetch()}>Retry cashiers</button></Alert>}
      </form>
      <div className="sales-results">
        <div className="overflow-x-auto" role="region" aria-label="Sales history" tabIndex={0}>
          <table className="product-table sales-table w-full border-collapse text-left text-xs">
            <thead><tr className="bg-[#f8fafc] text-muted">{['Sale number', 'Date / time (EAT)', 'Cashier', 'Buyer', 'Status', 'Total (TZS)'].map((label) => <th key={label} scope="col">{label}</th>)}</tr></thead>
            <tbody>
              {sales.isPending && <tr><td colSpan={6} className="product-empty text-muted" role="status">Loading sales...</td></tr>}
              {sales.data?.results.length === 0 && <tr><td colSpan={6} className="product-empty"><p className="font-bold">No sales found</p><p className="mt-1 text-muted">Change your filters or complete a sale at the till.</p></td></tr>}
              {sales.data?.results.map((sale) => <tr key={sale.id} className="cursor-pointer" onClick={(event) => {
                if (!(event.target as HTMLElement).closest('a') && !window.getSelection()?.toString()) void navigate({ to: '/sales/$saleId', params: { saleId: sale.id } })
              }}>
                <td data-label="Sale number"><Link className="font-extrabold text-primary underline-offset-4 hover:underline" to="/sales/$saleId" params={{ saleId: sale.id }}>{sale.number}</Link></td>
                <td data-label="Date / time (EAT)" className="tabular-nums whitespace-nowrap"><time dateTime={sale.created_at}>{formatDateTime(sale.created_at)}</time></td>
                <td data-label="Cashier">{sale.cashier_username}</td>
                <td data-label="Buyer">{sale.buyer_name || 'Not recorded'}</td>
                <td data-label="Status" className="font-bold">{sale.status === 'voided' ? 'Voided' : 'Completed'}</td>
                <td data-label="Total (TZS)" className="font-extrabold tabular-nums whitespace-nowrap">{formatTZS(sale.total).replace('TZS ', '')}</td>
              </tr>)}
            </tbody>
          </table>
        </div>
        <Pagination count={sales.data?.count ?? 0} offset={filters.offset} pending={sales.isFetching} onChange={(offset) => setFilters({ ...filters, offset })} />
      </div>
    </Card>
  </div>
}
