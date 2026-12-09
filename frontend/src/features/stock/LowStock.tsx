import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { Alert, Card, buttonClass } from '../../components/ui'
import { apiErrors } from '../../lib/api'
import { lowStockQuery } from './api'
import { formatQty } from './format'
import { Pagination } from './Pagination'

export function LowStock() {
  const [offset, setOffset] = useState(0)
  const stock = useQuery(lowStockQuery(offset))
  return <div className="stock-low">
    <div className="mb-5 flex flex-wrap items-start justify-between gap-3">
      <div><h2 className="text-[17px] font-extrabold">Low stock</h2>
        <p className="stock-help mt-1.5">Active products at or below their minimum. Lowest against their minimum first.</p></div>
      <button type="button" className={buttonClass} disabled={stock.isFetching} onClick={() => void stock.refetch()}>Refresh stock</button>
    </div>
    {stock.isError && <div className="mb-4"><Alert>{apiErrors(stock.error).message ?? 'Could not load low stock.'}</Alert></div>}
    <Card className="overflow-hidden">
      <div role="region" aria-label="Low stock" tabIndex={0} className="overflow-x-auto">
        <table role="table" className="product-table low-stock-table w-full border-collapse text-left text-xs">
          <thead role="rowgroup"><tr role="row" className="bg-[#f8fafc] text-muted">
            {['Product', 'SKU', 'Quantity', 'Minimum stock', 'Unit', 'Action'].map((label) => <th role="columnheader" scope="col" key={label}>{label}</th>)}
          </tr></thead>
          <tbody role="rowgroup">
            {stock.isPending && <tr role="row"><td role="cell" colSpan={6} className="product-empty text-muted">Loading low stock...</td></tr>}
            {stock.data?.results.length === 0 && <tr role="row"><td role="cell" colSpan={6} className="product-empty"><p className="font-bold">No products at or below minimum</p><p className="mt-1 text-muted">All active products are above their minimum stock.</p></td></tr>}
            {stock.data?.results.map((row) => <tr role="row" key={row.product}>
              <td role="cell" className="product-name font-bold">{row.name}</td>
              <td role="cell" data-label="SKU">{row.sku}</td>
              <td role="cell" data-label="Quantity" className="font-bold tabular-nums">{formatQty(row.qty)}{Number(row.qty) <= 0 && <span className="mt-1 block font-semibold text-warning">Out of stock</span>}</td>
              <td role="cell" data-label="Minimum stock" className="tabular-nums">{formatQty(row.min_stock)}</td>
              <td role="cell" data-label="Unit">{row.unit_code}</td>
              <td role="cell" className="low-stock-action"><Link to="/stock/adjustments" search={{ product: row.product }} aria-label={`Adjust ${row.name}`} className="inline-flex min-h-10 items-center font-bold text-accent-ink underline underline-offset-4">Adjust stock</Link></td>
            </tr>)}
          </tbody>
        </table>
      </div>
      <Pagination count={stock.data?.count ?? 0} offset={offset} pending={stock.isFetching} onChange={setOffset} />
    </Card>
  </div>
}
