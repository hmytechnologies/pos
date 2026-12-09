import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link, useNavigate, useRouteContext } from '@tanstack/react-router'
import { Alert, Card, Field, PageHeading, buttonClass, inputClass } from '../../components/ui'
import { apiErrors } from '../../lib/api'
import { formatDateTime, formatTZS } from '../../lib/format'
import { can } from '../auth/permissions'
import { registersQuery } from '../sell/api'
import { Pagination } from '../stock/Pagination'
import { usersQuery } from '../users/api'
import { EMPTY_FILTERS, sessionFilters, sessionsQuery } from './api'
import { varianceLabel } from './Report'
import '../products/products.css'
import './register.css'

export function SessionList() {
  const { user } = useRouteContext({ from: '/_app' })
  const navigate = useNavigate()
  const [draft, setDraft] = useState(EMPTY_FILTERS)
  const [filters, setFilters] = useState(EMPTY_FILTERS)
  const [fields, setFields] = useState<Record<string, string>>({})
  const sessions = useQuery(sessionsQuery(filters))
  const registers = useQuery(registersQuery)
  // shortcut: managers cannot list users, switch to a session-cashiers endpoint when the backend provides one
  const cashiers = useQuery({ ...usersQuery, enabled: can(user, 'manage_users') })
  const errors = { ...apiErrors(sessions.error).fields, ...fields }
  return <div className="register-screen">
    <PageHeading title="Register sessions" subtitle={`${can(user, 'view_reports') ? 'Browse all register sessions' : 'Browse your register sessions'} and reprint closing summaries. All dates and times are EAT.`} />
    {sessions.isError && <div className="mb-4"><Alert>{apiErrors(sessions.error).message ?? 'Could not load register sessions.'} <button className="underline" onClick={() => void sessions.refetch()}>Retry sessions</button></Alert></div>}
    <Card className="session-workspace">
      <form className="session-filters" noValidate onSubmit={(event) => {
        event.preventDefault()
        const result = sessionFilters(draft)
        setFields(result.errors)
        if (!Object.keys(result.errors).length) setFilters(result.filters)
      }}>
        {(['date_from', 'date_to'] as const).map((field) => <Field key={field} label={`Date ${field === 'date_from' ? 'from' : 'to'} (DD/MM/YYYY)`} error={errors[field]}>
          <input className={inputClass} value={draft[field]} placeholder="DD/MM/YYYY" inputMode="numeric" aria-invalid={Boolean(errors[field])}
            onChange={(event) => setDraft({ ...draft, [field]: event.target.value })} />
        </Field>)}
        <Field label="Till" error={errors.register}><select className={inputClass} value={draft.register}
          disabled={registers.isPending || registers.isError} aria-invalid={Boolean(errors.register)}
          onChange={(event) => setDraft({ ...draft, register: event.target.value })}>
          <option value="">{registers.isPending ? 'Loading tills...' : 'All tills'}</option>
          {registers.data?.map((register) => <option value={register.id} key={register.id}>{register.name}</option>)}
        </select></Field>
        <Field label="Status" error={errors.status}><select className={inputClass} value={draft.status} aria-invalid={Boolean(errors.status)}
          onChange={(event) => setDraft({ ...draft, status: event.target.value as typeof draft.status })}>
          <option value="">All statuses</option><option value="open">Open</option><option value="closed">Closed</option>
        </select></Field>
        {can(user, 'manage_users') && <Field label="Cashier" error={errors.cashier}><select className={inputClass} value={draft.cashier}
          disabled={cashiers.isPending || cashiers.isError} aria-invalid={Boolean(errors.cashier)}
          onChange={(event) => setDraft({ ...draft, cashier: event.target.value })}>
          <option value="">{cashiers.isPending ? 'Loading cashiers...' : 'All cashiers'}</option>
          {cashiers.data?.map((cashier) => <option value={cashier.id} key={cashier.id}>{cashier.username}</option>)}
        </select></Field>}
        <div className="session-filter-actions"><button type="submit" className={buttonClass}>Apply filters</button>
          <button type="button" className="min-h-10 px-2 text-xs font-bold underline underline-offset-4"
            onClick={() => { setDraft(EMPTY_FILTERS); setFilters(EMPTY_FILTERS); setFields({}) }}>Clear</button></div>
        {registers.isError && <Alert>Tills could not load. <button type="button" className="underline" onClick={() => void registers.refetch()}>Retry tills</button></Alert>}
        {can(user, 'manage_users') && cashiers.isError && <Alert>Cashiers could not load. <button type="button" className="underline" onClick={() => void cashiers.refetch()}>Retry cashiers</button></Alert>}
      </form>
      <div className="session-results">
        <div className="overflow-x-auto" role="region" aria-label="Register session history" tabIndex={0}>
          <table className="product-table session-table w-full border-collapse text-left text-xs">
            <thead><tr className="bg-[#f8fafc] text-muted">{['Till / session', 'Cashier', 'Opened (EAT)', 'Closed (EAT)', 'Status', 'Expected (TZS)', 'Counted (TZS)', 'Variance (TZS)'].map((label) => <th scope="col" key={label}>{label}</th>)}</tr></thead>
            <tbody>
              {sessions.isPending && <tr><td className="product-empty text-muted" colSpan={8} role="status">Loading register sessions...</td></tr>}
              {sessions.data?.results.length === 0 && <tr><td className="product-empty" colSpan={8}><p className="font-bold">No sessions found</p><p className="mt-1 text-muted">Change your filters or open a register from Sell.</p></td></tr>}
              {sessions.data?.results.map((session) => <tr className="cursor-pointer" key={session.id} onClick={(event) => {
                if (!(event.target as HTMLElement).closest('a') && !window.getSelection()?.toString()) void navigate({ to: '/sessions/$sessionId', params: { sessionId: session.id } })
              }}>
                <td data-label="Till / session"><Link className="font-extrabold text-primary underline-offset-4 hover:underline" to="/sessions/$sessionId" params={{ sessionId: session.id }}>{session.register_name}<span className="block mt-1 text-muted font-normal">#{session.id} · {session.register_code}</span></Link></td>
                <td data-label="Cashier">{session.cashier_username}</td>
                <td data-label="Opened (EAT)" className="tabular-nums"><time dateTime={session.opened_at}>{formatDateTime(session.opened_at)}</time></td>
                <td data-label="Closed (EAT)" className="tabular-nums">{session.closed_at ? <time dateTime={session.closed_at}>{formatDateTime(session.closed_at)}</time> : 'Not closed'}</td>
                <td data-label="Status" className="font-bold">{session.status === 'open' ? 'Open' : 'Closed'}</td>
                <td data-label="Expected (TZS)" className="session-amount">{session.expected_cash === null ? 'Pending' : formatTZS(session.expected_cash).replace('TZS ', '')}</td>
                <td data-label="Counted (TZS)" className="session-amount">{session.counted_cash === null ? 'Pending' : formatTZS(session.counted_cash).replace('TZS ', '')}</td>
                <td data-label="Variance (TZS)" className="session-amount font-bold">{session.variance === null ? 'Pending' : <>{formatTZS(session.variance).replace('TZS ', '')}<span className="block mt-1 text-muted font-normal">{varianceLabel(session.variance)}</span></>}</td>
              </tr>)}
            </tbody>
          </table>
        </div>
        <Pagination count={sessions.data?.count ?? 0} offset={filters.offset} pending={sessions.isFetching} onChange={(offset) => setFilters({ ...filters, offset })} />
      </div>
    </Card>
  </div>
}
