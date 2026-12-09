import { type FormEvent, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { Alert, Card, Field, buttonClass, inputClass, primaryButtonClass } from '../../components/ui'
import { apiErrors, type Schemas } from '../../lib/api'
import { formatTZS } from '../../lib/format'
import { stockQuery, type StockFilters } from './api'
import { formatQty } from './format'
import { Pagination } from './Pagination'

export function StockTable({ rows, showCosts, pending = false }: { rows: Schemas['StockRow'][]; showCosts: boolean; pending?: boolean }) {
  return (
    <div className="overflow-x-auto" role="region" aria-label="Stock on hand" tabIndex={0}>
      <table className="product-table stock-table w-full border-collapse text-left text-xs" role="table">
        <thead role="rowgroup"><tr role="row" className="bg-[#f8fafc] text-muted">
          {['Product', 'SKU', 'Unit', 'Quantity', 'Minimum stock', ...(showCosts ? ['Last cost', 'Stock value'] : [])].map((label) => <th role="columnheader" scope="col" key={label}>{label}</th>)}
        </tr></thead>
        <tbody role="rowgroup">
          {pending && <tr role="row"><td role="cell" colSpan={showCosts ? 7 : 5} className="product-empty text-muted">Loading stock...</td></tr>}
          {!pending && rows.length === 0 && <tr role="row"><td role="cell" colSpan={showCosts ? 7 : 5} className="product-empty"><p className="font-bold">No stock found</p><p className="mt-1 text-muted">Try another search or include inactive products.</p></td></tr>}
          {rows.map((row) => <tr role="row" key={row.product}>
            <td role="cell" className="product-name font-bold">{row.name}{!row.is_active && <span className="mt-1 block font-normal text-muted">Inactive</span>}</td>
            <td role="cell" data-label="SKU">{row.sku}</td>
            <td role="cell" data-label="Unit">{row.unit_code}</td>
            <td role="cell" data-label="Quantity" className="font-bold tabular-nums">{formatQty(row.qty)}</td>
            <td role="cell" data-label="Minimum stock" className="tabular-nums">{formatQty(row.min_stock)}</td>
            {showCosts && <td role="cell" data-label="Last cost" className="whitespace-nowrap tabular-nums">{row.last_cost === undefined ? '-' : formatTZS(row.last_cost)}</td>}
            {showCosts && <td role="cell" data-label="Stock value" className="font-semibold whitespace-nowrap tabular-nums">{row.stock_value === undefined ? '-' : formatTZS(row.stock_value)}</td>}
          </tr>)}
        </tbody>
      </table>
    </div>
  )
}

export function StockList({ showCosts }: { showCosts: boolean }) {
  const [search, setSearch] = useState('')
  const [filters, setFilters] = useState<StockFilters>({ q: '', include_inactive: false, offset: 0 })
  const stock = useQuery(stockQuery(filters))
  const applySearch = (event: FormEvent) => {
    event.preventDefault()
    setFilters({ ...filters, q: search.trim(), offset: 0 })
  }
  return (
    <div className="stock-on-hand">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-[17px] font-extrabold">Stock on hand</h2>
        <Link to="/stock/receipts/new" className={primaryButtonClass}>Receive goods</Link>
      </div>
      {stock.isError && <div className="mb-4"><Alert>{apiErrors(stock.error).message}</Alert></div>}
      <Card className="stock-list overflow-hidden">
        <form onSubmit={applySearch} className="stock-filters flex flex-wrap items-end justify-between gap-4 border-b border-line p-4 sm:p-5">
          <div className="flex min-w-0 flex-1 items-end gap-2 sm:max-w-[540px]">
            <div className="min-w-0 flex-1"><Field label="Search stock"><input className={inputClass} type="search" value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Product name or SKU" /></Field></div>
            <button type="submit" className={`${buttonClass} h-11`}>Search</button>
          </div>
          <label className="flex min-h-11 items-center gap-2 text-xs font-semibold"><input type="checkbox" className="size-4" checked={filters.include_inactive} onChange={(event) => setFilters({ ...filters, include_inactive: event.target.checked, offset: 0 })} />Show inactive</label>
        </form>
        <StockTable rows={stock.data?.results ?? []} showCosts={showCosts} pending={stock.isPending} />
        <Pagination count={stock.data?.count ?? 0} offset={filters.offset} pending={stock.isFetching} onChange={(offset) => setFilters({ ...filters, offset })} />
      </Card>
    </div>
  )
}
