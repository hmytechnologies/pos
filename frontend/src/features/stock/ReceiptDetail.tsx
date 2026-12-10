import { useState } from 'react'
import { useSuspenseQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { Alert, Card, Pill, buttonClass, primaryButtonClass } from '../../components/ui'
import { apiErrors } from '../../lib/api'
import { formatDateTime, formatTZS } from '../../lib/format'
import { receiptQuery, useConfirmReceipt } from './api'
import { formatQty } from './format'

export function ReceiptDetail({ id }: { id: number }) {
  const { data: receipt } = useSuspenseQuery(receiptQuery(id))
  const confirm = useConfirmReceipt(id)
  const [reviewing, setReviewing] = useState(false)
  const errors = confirm.error ? apiErrors(confirm.error) : undefined
  return (
    <div className="receipt-detail max-w-[1080px]">
      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-[17px] font-extrabold">Goods receipt #{receipt.id}</h2>
        <Pill tone={receipt.status === 'confirmed' ? 'success' : 'muted'}>{receipt.status === 'confirmed' ? 'Confirmed' : 'Draft'}</Pill>
      </div>
      {errors && <div className="mb-4"><Alert>{errors.message ?? Object.values(errors.fields).join(' ')}</Alert></div>}
      <Card className="receipt-record overflow-hidden">
        <dl className="receipt-summary grid gap-5 border-b border-line p-5 sm:grid-cols-2 sm:p-6 lg:grid-cols-4">
          <div><dt className="mb-1.5 text-xs text-muted">Supplier</dt><dd className="font-bold [overflow-wrap:anywhere]">{receipt.supplier_name}</dd></div>
          <div><dt className="mb-1.5 text-xs text-muted">Reference</dt><dd className="font-semibold [overflow-wrap:anywhere]">{receipt.reference || '-'}</dd></div>
          <div><dt className="mb-1.5 text-xs text-muted">Created</dt><dd className="text-xs tabular-nums"><time dateTime={receipt.created_at}>{formatDateTime(receipt.created_at)}</time></dd></div>
          <div><dt className="mb-1.5 text-xs text-muted">Created by</dt><dd className="text-xs [overflow-wrap:anywhere]">{receipt.username}</dd></div>
        </dl>
        <div className="overflow-x-auto" role="region" aria-label="Receipt lines" tabIndex={0}>
          <table className="product-table w-full border-collapse text-left text-xs" role="table">
            <thead role="rowgroup"><tr role="row" className="bg-[#f8fafc] text-muted">{['Product', 'SKU', 'Received', 'Received unit cost', 'Stock quantity', 'Sale-unit cost'].map((label) => <th role="columnheader" scope="col" key={label}>{label}</th>)}</tr></thead>
            <tbody role="rowgroup">{receipt.lines.map((line, index) => <tr role="row" key={index}>
              <td role="cell" className="product-name font-bold">{line.name}</td>
              <td role="cell" data-label="SKU">{line.sku}</td>
              <td role="cell" data-label="Received" className="font-bold tabular-nums">{formatQty(line.qty)} {line.unit_code}</td>
              <td role="cell" data-label="Received unit cost" className="tabular-nums">{formatTZS(line.unit_cost, 2)} / {line.unit_code}</td>
              <td role="cell" data-label="Stock quantity" className="tabular-nums">
                <p className="font-bold">{formatQty(line.sale_qty)} sale units</p>
                {line.in_purchase_unit && <p className="mt-1 text-muted">1 {line.unit_code} = {formatQty(line.factor)} sale units</p>}
              </td>
              <td role="cell" data-label="Sale-unit cost" className="tabular-nums">{formatTZS(line.sale_unit_cost, 2)}</td>
            </tr>)}</tbody>
          </table>
        </div>
        <div className="receipt-confirm border-t border-line p-5 sm:p-6">
          {receipt.status === 'confirmed' ? <p className="text-xs text-muted">Confirmed{receipt.confirmed_at && <> on <time dateTime={receipt.confirmed_at}>{formatDateTime(receipt.confirmed_at)}</time></>}. Stock has been updated. This receipt is read-only.</p> : <>
            <p className="mb-4 max-w-[65ch] text-xs leading-relaxed text-muted">{reviewing ? 'Confirming adds every delivery quantity to stock and updates each product’s last cost. This cannot be undone here.' : 'Draft only. Stock has not changed. Check the delivery lines before confirming.'}</p>
            {reviewing ? <div className="flex flex-wrap gap-3">
              <button type="button" className={primaryButtonClass} disabled={confirm.isPending} onClick={() => confirm.mutate()}>{confirm.isPending ? 'Confirming...' : 'Confirm and update stock'}</button>
              <button type="button" className={buttonClass} disabled={confirm.isPending} onClick={() => setReviewing(false)}>Cancel</button>
            </div> : <button type="button" className={primaryButtonClass} onClick={() => setReviewing(true)}>Confirm receipt</button>}
          </>}
        </div>
      </Card>
      <Link to="/stock/receipts" className="mt-5 inline-flex rounded-sm text-xs font-bold text-muted hover:text-primary">Back to goods receiving</Link>
    </div>
  )
}
