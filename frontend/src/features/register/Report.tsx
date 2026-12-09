import { createPortal } from 'react-dom'
import { Card } from '../../components/ui'
import type { Schemas } from '../../lib/api'
import { formatDateTime, formatTZS } from '../../lib/format'
import { CATEGORIES } from '../settings/labels'
import '../receipts/receipt.css'
import './register.css'

type Report = Schemas['XReport'] | Schemas['ClosingSummary']

export function varianceLabel(variance: string) {
  return Number(variance) < 0 ? 'Short' : Number(variance) > 0 ? 'Over' : 'Balanced'
}

export function CashDrawer({ report }: { report: Report }) {
  return <dl className="register-amounts">
    <div><dt>Opening float</dt><dd>{formatTZS(report.opening_float)}</dd></div>
    <div><dt>Cash received <span>(before change)</span></dt><dd>{formatTZS(report.cash_received)}</dd></div>
    <div><dt>Change given</dt><dd>- {formatTZS(report.change_given)}</dd></div>
    <div><dt>Cash voided</dt><dd>- {formatTZS(report.cash_voided)}</dd></div>
    <div className="register-total"><dt>Expected cash</dt><dd>{formatTZS(report.expected_cash)}</dd></div>
  </dl>
}

export function Reconciliation({ expected, counted, variance }: { expected: string; counted: string; variance: string }) {
  return <dl className="register-reconciliation" aria-label="Cash reconciliation" aria-live="polite">
    <div><dt>Expected</dt><dd>{formatTZS(expected)}</dd></div>
    <div><dt>Counted</dt><dd>{formatTZS(counted)}</dd></div>
    <div className={Number(variance) === 0 ? '' : 'text-warning'}><dt>Variance · {varianceLabel(variance)}</dt><dd>{formatTZS(variance)}</dd></div>
  </dl>
}

export function ReportTotals({ report }: { report: Report }) {
  return <div className="register-report-grid">
    <Card className="register-section"><h2>Cash drawer</h2><CashDrawer report={report} />
      {report.counted_cash !== null && report.variance !== null && <Reconciliation expected={report.expected_cash} counted={report.counted_cash} variance={report.variance} />}
    </Card>
    <Card className="register-section"><h2>Sales and voids</h2><dl className="register-amounts">
      <div><dt>Sales <span>({report.sale_count})</span></dt><dd>{formatTZS(report.sales_total)}</dd></div>
      <div><dt>Voids <span>({report.void_count})</span></dt><dd>- {formatTZS(report.voids_total)}</dd></div>
      <div className="register-total"><dt>Net total</dt><dd>{formatTZS(report.net_total)}</dd></div>
    </dl><p className="register-help">Sales include transactions later voided. Voids are reversals made during this session.</p></Card>
    <Card className="register-breakdown"><div className="register-section-heading"><h2>By payment method</h2><span>Amounts in TZS</span></div>
      <div className="overflow-x-auto" role="region" aria-label="Payment method totals" tabIndex={0}>
        <table className="register-totals-table"><thead><tr><th scope="col">Method</th><th scope="col">Received</th><th scope="col">Reversed</th><th scope="col">Net</th></tr></thead>
          <tbody>{report.by_method.length ? report.by_method.map((method, index) => <tr key={index}><th scope="row">{method.name}</th>
            {[method.received, method.reversed, method.net].map((amount, index) => <td key={index}>{formatTZS(amount).replace('TZS ', '')}</td>)}</tr>)
            : <tr><td colSpan={4} className="text-muted">No payments in this session.</td></tr>}</tbody></table>
      </div>
    </Card>
    <Card className="register-breakdown register-tax"><div className="register-section-heading"><h2>By tax category</h2><span>Amounts in TZS</span></div>
      <div className="overflow-x-auto" role="region" aria-label="Tax category totals" tabIndex={0}>
        <table className="register-totals-table"><thead><tr>{['Category / rate', 'Sales gross', 'Sales VAT', 'Voided gross', 'Voided VAT', 'Net gross', 'Net VAT'].map((label) => <th key={label} scope="col">{label}</th>)}</tr></thead>
          <tbody>{report.by_tax.length ? report.by_tax.map((tax) => <tr key={`${tax.tax_category}-${tax.rate}`}><th scope="row">{CATEGORIES[tax.tax_category]} · {Number(tax.rate)}%</th>
            {[tax.gross, tax.vat, tax.voided_gross, tax.voided_vat, tax.net_gross, tax.net_vat].map((amount, index) => <td key={index}>{formatTZS(amount).replace('TZS ', '')}</td>)}</tr>)
            : <tr><td colSpan={7} className="text-muted">No taxable transactions in this session.</td></tr>}</tbody></table>
      </div>
    </Card>
  </div>
}

export function ReportPrint({ report }: { report: Report }) {
  const closed = 'closed_at' in report
  return createPortal(<div className="receipt-print-only"><article className="receipt" aria-label={closed ? 'Printed closing summary' : 'Printed X-report'}>
    <header className="receipt-store"><h1>{closed ? report.store_name || 'Store name not recorded' : 'Retail POS'}</h1>
      <h2>{closed ? 'Closing summary' : 'X-report - register remains open'}</h2>
      {closed && <p>Branch: {report.branch_code}</p>}
      <p>Till: {report.register_code}{closed && ` / ${report.register_name}`}</p>
    </header>
    <dl className="receipt-section receipt-meta">
      <div><dt>Cashier</dt><dd>{closed ? report.cashier : report.cashier_username}</dd></div>
      <div><dt>Opened (EAT)</dt><dd>{formatDateTime(report.opened_at)}</dd></div>
      <div><dt>{closed ? 'Closed' : 'Generated'} (EAT)</dt><dd>{formatDateTime(closed ? report.closed_at : report.generated_at)}</dd></div>
    </dl>
    <section className="receipt-section"><h2>Cash drawer (TZS)</h2><dl className="receipt-totals">
      {([['Opening float', report.opening_float], ['Cash received', report.cash_received], ['Change given', report.change_given], ['Cash voided', report.cash_voided], ['Expected cash', report.expected_cash]]).map(([label, value]) =>
        <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
      {closed && <><div><dt>Counted cash</dt><dd>{report.counted_cash}</dd></div><div><dt>Variance ({varianceLabel(report.variance)})</dt><dd>{report.variance}</dd></div></>}
      <div><dt>Variance threshold</dt><dd>{report.variance_threshold}</dd></div>
    </dl></section>
    {closed && <section className="receipt-section"><p>Note: {report.close_note || 'None'}</p><p>Approver: {report.variance_approver || 'Not required'}</p></section>}
    <section className="receipt-section"><h2>Payment methods (TZS)</h2>
      {!report.by_method.length && <p>No payments.</p>}
      {report.by_method.map((method, index) => <div className="receipt-payment" key={index}><strong>{method.name}</strong>
        <div className="receipt-row"><span>Received</span><span>{method.received}</span></div><div className="receipt-row"><span>Reversed</span><span>{method.reversed}</span></div>
        <div className="receipt-row"><span>Net</span><span>{method.net}</span></div></div>)}
    </section>
    <section className="receipt-section"><h2>Tax categories (TZS)</h2>
      {!report.by_tax.length && <p>No tax totals.</p>}
      {report.by_tax.map((tax) => <div className="receipt-vat-group" key={`${tax.tax_category}-${tax.rate}`}><strong>{CATEGORIES[tax.tax_category]} ({Number(tax.rate)}%)</strong>
        {([['Sales gross', tax.gross], ['Sales VAT', tax.vat], ['Voided gross', tax.voided_gross], ['Voided VAT', tax.voided_vat], ['Net gross', tax.net_gross], ['Net VAT', tax.net_vat]]).map(([label, value]) =>
          <div className="receipt-row" key={label}><span>{label}</span><span>{value}</span></div>)}</div>)}
    </section>
    <dl className="receipt-section receipt-totals">
      <div><dt>Sale count</dt><dd>{report.sale_count}</dd></div><div><dt>Sales total (TZS)</dt><dd>{report.sales_total}</dd></div>
      <div><dt>Void count</dt><dd>{report.void_count}</dd></div><div><dt>Voids total (TZS)</dt><dd>{report.voids_total}</dd></div>
      <div className="receipt-total"><dt>Net total (TZS)</dt><dd>{report.net_total}</dd></div>
    </dl>
  </article></div>, document.body)
}
