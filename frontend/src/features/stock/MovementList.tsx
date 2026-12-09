import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Alert, Card, Field, buttonClass, inputClass } from '../../components/ui'
import { apiErrors } from '../../lib/api'
import { formatDateTime, parseDate } from '../../lib/format'
import { movementsQuery, type MovementFilters } from './api'
import { formatQty, MOVEMENT_TYPES } from './format'
import { Pagination } from './Pagination'
import { ProductPicker } from './ProductPicker'

const initialFilters: MovementFilters = { product: '', type: '', date_from: '', date_to: '', offset: 0 }

export function MovementList() {
  const [draft, setDraft] = useState(initialFilters)
  const [filters, setFilters] = useState(initialFilters)
  const movements = useQuery(movementsQuery(filters))
  const errors = movements.error ? apiErrors(movements.error) : undefined
  const [submitted, setSubmitted] = useState(false)
  const dateError = (field: 'date_from' | 'date_to') =>
    submitted && draft[field].trim() && !parseDate(draft[field]) ? 'Enter a date as DD/MM/YYYY.' : errors?.fields[field]
  return (
    <div className="movement-list">
      <h2 className="mb-4 text-[17px] font-extrabold">Movements</h2>
      {errors?.message && <div className="mb-4"><Alert>{errors.message}</Alert></div>}
      <Card className="overflow-hidden">
        <form className="movement-filters grid items-end gap-4 border-b border-line p-4 sm:grid-cols-2 sm:p-5 xl:grid-cols-[minmax(220px,1.4fr)_1fr_1fr_1fr_auto]" onSubmit={(event) => { event.preventDefault(); setSubmitted(true); if (['date_from', 'date_to'].every((field) => !draft[field as 'date_from'].trim() || parseDate(draft[field as 'date_from']))) setFilters({ ...draft, date_from: parseDate(draft.date_from) ?? '', date_to: parseDate(draft.date_to) ?? '', offset: 0 }) }}>
          <ProductPicker value={draft.product} onChange={(product) => setDraft({ ...draft, product })} optional error={errors?.fields.product} />
          <Field label="Movement type" error={errors?.fields.type}><select className={inputClass} value={draft.type} onChange={(event) => setDraft({ ...draft, type: event.target.value as MovementFilters['type'] })} aria-invalid={!!errors?.fields.type}>
            <option value="">All types</option>
            {Object.entries(MOVEMENT_TYPES).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select></Field>
          <Field label="Date from (DD/MM/YYYY)" error={dateError('date_from')}><input className={inputClass} inputMode="numeric" placeholder="DD/MM/YYYY" value={draft.date_from} onChange={(event) => setDraft({ ...draft, date_from: event.target.value })} aria-invalid={!!dateError('date_from')} /></Field>
          <Field label="Date to (DD/MM/YYYY)" error={dateError('date_to')}><input className={inputClass} inputMode="numeric" placeholder="DD/MM/YYYY" value={draft.date_to} onChange={(event) => setDraft({ ...draft, date_to: event.target.value })} aria-invalid={!!dateError('date_to')} /></Field>
          <button className={`${buttonClass} h-11`} type="submit">Apply filters</button>
        </form>
        <div className="overflow-x-auto" role="region" aria-label="Stock movements" tabIndex={0}>
          <table className="product-table movement-table w-full border-collapse text-left text-xs" role="table">
            <thead role="rowgroup"><tr role="row" className="bg-[#f8fafc] text-muted">{['Date / time', 'Product', 'Type', 'Quantity change', 'Before / after', 'Reference', 'User'].map((label) => <th role="columnheader" scope="col" key={label}>{label}</th>)}</tr></thead>
            <tbody role="rowgroup">
              {movements.isPending && <tr role="row"><td role="cell" colSpan={7} className="product-empty text-muted">Loading movements...</td></tr>}
              {movements.data?.results.length === 0 && <tr role="row"><td role="cell" colSpan={7} className="product-empty"><p className="font-bold">No movements found</p><p className="mt-1 text-muted">Change your filters, or record opening stock or a goods receipt.</p></td></tr>}
              {movements.data?.results.map((movement) => <tr role="row" key={movement.id}>
                <td role="cell" data-label="Date / time" className="whitespace-nowrap tabular-nums"><time dateTime={movement.created_at}>{formatDateTime(movement.created_at)}</time></td>
                <td role="cell" className="product-name font-bold">{movement.product_name}<span className="mt-1 block font-normal text-muted">{movement.sku}</span></td>
                <td role="cell" data-label="Type">{MOVEMENT_TYPES[movement.type]}</td>
                <td role="cell" data-label="Quantity change" className="font-bold tabular-nums">{movement.qty_delta.startsWith('-') ? '' : '+'}{formatQty(movement.qty_delta)}</td>
                <td role="cell" data-label="Before / after" className="tabular-nums">{formatQty(movement.qty_before)} → {formatQty(movement.qty_after)}</td>
                <td role="cell" data-label="Reference">{movement.reference_id ? `${movement.reference_type} #${movement.reference_id}` : '-'}</td>
                <td role="cell" data-label="User">{movement.username}</td>
              </tr>)}
            </tbody>
          </table>
        </div>
        <Pagination count={movements.data?.count ?? 0} offset={filters.offset} pending={movements.isFetching} onChange={(offset) => setFilters({ ...filters, offset })} />
      </Card>
    </div>
  )
}
