import { Link } from '@tanstack/react-router'
import type { Schemas } from '../../lib/api'
import { formatDate, formatDateTime, formatTZS } from '../../lib/format'
import { formatQty } from '../stock/format'

const amount = (value: string) => formatTZS(value).replace('TZS ', '')

export function SalesTotals({ totals }: { totals: Schemas['SalesTotals'] }) {
  return <dl className="report-totals">
    <div><dt>Net sales</dt><dd>{formatTZS(totals.net)}</dd></div>
    <div><dt>Gross sales</dt><dd>{formatTZS(totals.gross)}</dd></div>
    <div><dt>Transactions</dt><dd>{totals.transaction_count}<small>Sales recorded: {totals.sale_count}</small></dd></div>
    <div><dt>Discounts</dt><dd>{formatTZS(totals.discounts)}</dd></div>
    <div><dt>Voids</dt><dd>{formatTZS(totals.voids)}<small>Voided sales: {totals.void_count}</small></dd></div>
    <div><dt>VAT in net sales</dt><dd>{formatTZS(totals.vat)}</dd></div>
  </dl>
}

export function PaymentTable({ payments, compact = false }: { payments: Schemas['PaymentMethodTotal'][]; compact?: boolean }) {
  const headers = compact ? ['Payment method', 'Net (TZS)'] : ['Payment method', 'Sales', 'Received (TZS)', 'Reversed (TZS)', 'Net (TZS)']
  return <div className="report-scroll" role="region" aria-label={compact ? 'Payment mix' : 'Payments'} tabIndex={0}>
    <table className={`report-table ${compact ? 'payment-mix-table' : ''}`}>
      <caption className="sr-only">{compact ? 'Payment mix' : 'Payment summary'}. Amounts in TZS.</caption>
      <thead><tr>{headers.map((label) => <th key={label} scope="col">{label}</th>)}</tr></thead>
      <tbody>
        {payments.length === 0 && <tr><td colSpan={headers.length} className="report-empty">No payments in this period.</td></tr>}
        {payments.map((payment) => <tr key={payment.method}>
          <th scope="row" className="report-name">{payment.name}</th>
          {!compact && <><td data-label="Sales">{payment.sale_count}</td><td data-label="Received (TZS)">{amount(payment.received)}</td><td data-label="Reversed (TZS)">{amount(payment.reversed)}</td></>}
          <td data-label="Net (TZS)" className="report-net">{amount(payment.net)}</td>
        </tr>)}
      </tbody>
    </table>
  </div>
}

export function TopProducts({ products }: { products: Schemas['TopProduct'][] }) {
  return <div className="report-scroll" role="region" aria-label="Top products" tabIndex={0}>
    <table className="report-table top-products-table">
      <caption className="sr-only">Top 10 products. Quantities use each product's selling unit. Values in TZS, after discounts.</caption>
      <thead><tr><th scope="col">Product</th><th scope="col">Qty / unit</th><th scope="col">Value (TZS)</th></tr></thead>
      <tbody>
        {products.length === 0 && <tr><td colSpan={3} className="report-empty">No products sold today.</td></tr>}
        {products.map((product) => <tr key={product.product}>
          <th scope="row" className="report-name">{product.name}<small>{product.sku}</small></th>
          <td data-label="Qty / unit">{formatQty(product.qty)} <span className="text-muted">{product.unit_code}</span></td>
          <td data-label="Value (TZS)" className="report-net">{amount(product.value)}</td>
        </tr>)}
      </tbody>
    </table>
  </div>
}

export function DailyTable({ summary }: { summary: Schemas['DailySummary'] }) {
  const cells = (totals: Schemas['SalesTotals']) => <>
    <td data-label="Sales">{totals.sale_count}</td>
    <td data-label="Transactions">{totals.transaction_count}</td>
    <td data-label="Voided sales">{totals.void_count}</td>
    <td data-label="Gross (TZS)">{amount(totals.gross)}</td>
    <td data-label="Discounts (TZS)">{amount(totals.discounts)}</td>
    <td data-label="Voids (TZS)">{amount(totals.voids)}</td>
    <td data-label="Net (TZS)" className="report-net">{amount(totals.net)}</td>
    <td data-label="VAT in net (TZS)">{amount(totals.vat)}</td>
  </>
  return <div className="report-scroll" role="region" aria-label="Daily sales summary" tabIndex={0}>
    <table className="report-table daily-report-table">
      <caption className="sr-only">Daily sales summary. Dates in EAT, amounts in TZS.</caption>
      <thead><tr>{['Date (EAT)', 'Sales', 'Transactions', 'Voided sales', 'Gross (TZS)', 'Discounts (TZS)', 'Voids (TZS)', 'Net (TZS)', 'VAT in net (TZS)'].map((label) => <th key={label} scope="col">{label}</th>)}</tr></thead>
      <tbody>{summary.days.map((day) => <tr key={day.date}><th scope="row" className="report-name"><time dateTime={day.date}>{formatDate(day.date)}</time></th>{cells(day)}</tr>)}</tbody>
      <tfoot><tr><th scope="row" className="report-name">Period total</th>{cells(summary.totals)}</tr></tfoot>
    </table>
  </div>
}

export function SalesDetailTable({ sales }: { sales: Schemas['SalesDetailRow'][] }) {
  return <div className="report-scroll" role="region" aria-label="Sales detail" tabIndex={0}>
    <table className="report-table sales-detail-table">
      <caption className="sr-only">Sales detail. Dates and times in EAT, amounts in TZS. Voided sales have zero net sales.</caption>
      <thead><tr>{['Sale number', 'Date / time (EAT)', 'Cashier', 'Status', 'Gross (TZS)', 'Discount (TZS)', 'Net (TZS)', 'Recorded VAT (TZS)'].map((label) => <th key={label} scope="col">{label}</th>)}</tr></thead>
      <tbody>
        {sales.length === 0 && <tr><td colSpan={8} className="report-empty">No sales in this period. Change the dates or cashier to see other sales.</td></tr>}
        {sales.map((sale) => <tr key={sale.id}>
          <th scope="row" className="report-name"><Link to="/sales/$saleId" params={{ saleId: sale.id }} className="text-accent-ink hover:underline">{sale.number}</Link></th>
          <td data-label="Date / time (EAT)"><time dateTime={sale.created_at}>{formatDateTime(sale.created_at)}</time></td>
          <td data-label="Cashier" className="report-cashier">{sale.cashier_username}</td>
          <td data-label="Status">{sale.status === 'voided' ? 'Voided' : 'Completed'}</td>
          <td data-label="Gross (TZS)">{amount(sale.gross)}</td>
          <td data-label="Discount (TZS)">{amount(sale.discount)}</td>
          <td data-label="Net (TZS)" className="report-net">{amount(sale.net)}</td>
          <td data-label="Recorded VAT (TZS)">{amount(sale.vat)}</td>
        </tr>)}
      </tbody>
    </table>
  </div>
}
