import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { Alert, Card, Pill, primaryButtonClass } from '../../components/ui'
import { apiErrors } from '../../lib/api'
import { formatDateTime } from '../../lib/format'
import { receiptsQuery } from './api'
import { Pagination } from './Pagination'

export function ReceiptList() {
  const [offset, setOffset] = useState(0)
  const receipts = useQuery(receiptsQuery(offset))
  return (
    <div className="receipt-list">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-[17px] font-extrabold">Goods receiving</h2>
        <Link to="/stock/receipts/new" className={primaryButtonClass}>New receipt</Link>
      </div>
      {receipts.isError && <div className="mb-4"><Alert>{apiErrors(receipts.error).message}</Alert></div>}
      <Card className="overflow-hidden">
        <div className="overflow-x-auto" role="region" aria-label="Goods receipts" tabIndex={0}>
          <table className="product-table w-full border-collapse text-left text-xs" role="table">
            <thead role="rowgroup"><tr role="row" className="bg-[#f8fafc] text-muted">{['Supplier', 'Reference', 'Status', 'Created', 'User'].map((label) => <th role="columnheader" scope="col" key={label}>{label}</th>)}</tr></thead>
            <tbody role="rowgroup">
              {receipts.isPending && <tr role="row"><td role="cell" colSpan={5} className="product-empty text-muted">Loading receipts...</td></tr>}
              {receipts.data?.results.length === 0 && <tr role="row"><td role="cell" colSpan={5} className="product-empty"><p className="font-bold">No goods receipts yet</p><p className="mt-1 text-muted">Create a receipt, check the delivery, then confirm it to update stock.</p></td></tr>}
              {receipts.data?.results.map((receipt) => <tr role="row" key={receipt.id}>
                <td role="cell" className="product-name"><Link to="/stock/receipts/$receiptId" params={{ receiptId: receipt.id }} className="rounded-sm font-bold underline-offset-4 hover:text-primary hover:underline">{receipt.supplier_name}</Link></td>
                <td role="cell" data-label="Reference">{receipt.reference || '-'}</td>
                <td role="cell" data-label="Status"><Pill tone={receipt.status === 'confirmed' ? 'success' : 'muted'}>{receipt.status === 'confirmed' ? 'Confirmed' : 'Draft'}</Pill></td>
                <td role="cell" data-label="Created" className="tabular-nums"><time dateTime={receipt.created_at}>{formatDateTime(receipt.created_at)}</time></td>
                <td role="cell" data-label="User">{receipt.username}</td>
              </tr>)}
            </tbody>
          </table>
        </div>
        <Pagination count={receipts.data?.count ?? 0} offset={offset} pending={receipts.isFetching} onChange={setOffset} />
      </Card>
    </div>
  )
}
