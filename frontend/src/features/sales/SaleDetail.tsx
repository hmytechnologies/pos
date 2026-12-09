import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link, useRouteContext } from '@tanstack/react-router'
import { Alert, Card, PageHeading, buttonClass } from '../../components/ui'
import { apiErrors } from '../../lib/api'
import { formatDateTime, formatTZS } from '../../lib/format'
import { can } from '../auth/permissions'
import { BUYER_ID_LABELS } from '../sell/buyer'
import { PAYMENT_LABELS } from '../sell/payments'
import { formatQty } from '../stock/format'
import { saleQuery } from './api'
import { VoidSale } from './VoidSale'
import '../products/products.css'
import './sales.css'

export function SaleDetail({ id }: { id: number }) {
  const { user } = useRouteContext({ from: '/_app' })
  const sale = useQuery(saleQuery(id))
  const [voidOpen, setVoidOpen] = useState(false)
  if (sale.isPending) return <p role="status">Loading sale...</p>
  if (sale.isError) return <Alert>{apiErrors(sale.error).message ?? 'Could not load this sale.'} <button className="underline" onClick={() => void sale.refetch()}>Retry sale</button></Alert>
  const data = sale.data
  return <div className="sale-detail">
    <Link className="mb-4 inline-block text-xs font-bold text-primary hover:underline underline-offset-4" to="/sales">Back to sales</Link>
    <PageHeading title={data.number} subtitle={`${formatDateTime(data.created_at)} EAT · ${data.cashier_username}`} actions={<div className="flex flex-wrap gap-2">
      <Link className={buttonClass} to="/receipts/$saleId" params={{ saleId: id }} search={{ copy: false }}>Open receipt</Link>
      <Link className={buttonClass} to="/receipts/$saleId" params={{ saleId: id }} search={{ copy: true }}>Reprint receipt</Link>
      {data.status === 'completed' && <button className={`${buttonClass} text-danger`} onClick={() => setVoidOpen(true)}>Void sale</button>}
    </div>} />
    <div className="sale-detail-grid">
      <div className="grid content-start gap-5 min-w-0">
        <Card className="overflow-hidden">
          <div className="sale-section-heading"><h2>Items</h2><span>Amounts in TZS</span></div>
          <div className="overflow-x-auto" role="region" aria-label="Sale items" tabIndex={0}>
            <table className="product-table w-full text-xs text-left border-collapse">
              <thead><tr className="bg-[#f8fafc] text-muted">{['Item', 'Quantity', 'Unit price', 'Net total'].map((label) => <th key={label} scope="col">{label}</th>)}</tr></thead>
              <tbody>{data.lines.map((line) => <tr key={line.line_no}>
                <td className="product-name font-bold">{line.name}<span className="mt-1 block text-muted font-normal">{line.sku}</span></td>
                <td data-label="Quantity" className="tabular-nums">{formatQty(line.qty)} {line.unit_code}</td>
                <td data-label="Unit price" className="tabular-nums">{formatTZS(line.unit_price).replace('TZS ', '')}</td>
                <td data-label="Net total" className="tabular-nums font-bold">{formatTZS(line.net_total).replace('TZS ', '')}</td>
              </tr>)}</tbody>
            </table>
          </div>
          <dl className="sale-detail-totals">
            <div><dt>Subtotal</dt><dd>{formatTZS(data.subtotal)}</dd></div>
            <div><dt>Discount</dt><dd>{formatTZS(data.discount_total)}</dd></div>
            <div><dt>VAT included</dt><dd>{formatTZS(data.vat_total)}</dd></div>
            <div className="sale-grand-total"><dt>Total</dt><dd>{formatTZS(data.total)}</dd></div>
          </dl>
        </Card>
        <Card>
          <div className="sale-section-heading"><h2>Payments</h2></div>
          <div className="sale-payments">{data.payments.map((payment, index) => <div className="sale-payment" key={index}>
            <div><strong>{PAYMENT_LABELS[payment.method]}{payment.is_reversal ? ' — Reversal' : ''}</strong>
              {payment.reference && <p className="text-muted mt-1">Reference: {payment.reference}</p>}
              {payment.manually_recorded && <p className="text-muted mt-1">Manually recorded</p>}
              {payment.method === 'cash' && !payment.is_reversal && <p className="text-muted mt-1">Tendered: {formatTZS(payment.tendered)} · Change: {formatTZS(payment.change_given)}</p>}
            </div><strong className="tabular-nums">{payment.is_reversal ? '-' : ''}{formatTZS(payment.amount)}</strong>
          </div>)}</div>
        </Card>
      </div>
      <div className="grid content-start gap-5 min-w-0">
        <Card className="sale-record"><h2>Sale record</h2><dl>
          <div><dt>Status</dt><dd className="font-extrabold">{data.status === 'voided' ? 'Voided' : 'Completed'}</dd></div>
          <div><dt>Cashier</dt><dd>{data.cashier_username}</dd></div>
          <div><dt>Register session</dt><dd>#{data.register_session}</dd></div>
          <div><dt>Price tier</dt><dd>{data.price_tier === 'retail' ? 'Retail' : 'Wholesale'}</dd></div>
        </dl></Card>
        <Card className="sale-record"><h2>Buyer details</h2>
          {data.buyer_name || data.buyer_id_type || data.buyer_id_number ? <dl>
            {data.buyer_name && <div><dt>Name</dt><dd>{data.buyer_name}</dd></div>}
            {data.buyer_id_type && <div><dt>{BUYER_ID_LABELS[data.buyer_id_type]}</dt><dd>{data.buyer_id_number}</dd></div>}
          </dl> : <p className="text-xs text-muted">No buyer details recorded.</p>}
        </Card>
        {data.void && <Card className="sale-record"><h2>Void record</h2><p className="text-xs leading-relaxed whitespace-pre-wrap break-words">{data.void.reason}</p><dl>
          <div><dt>Voided by</dt><dd>{data.void.user_username}</dd></div>
          <div><dt>Approved by</dt><dd>{data.void.manager_username}</dd></div>
          <div><dt>Voided at (EAT)</dt><dd>{formatDateTime(data.void.created_at)}</dd></div>
        </dl></Card>}
      </div>
    </div>
    {voidOpen && <VoidSale sale={data} needsApproval={!can(user, 'void_sale')} onCancel={() => setVoidOpen(false)} onComplete={() => setVoidOpen(false)} />}
  </div>
}
