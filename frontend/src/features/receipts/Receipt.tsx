import type { Schemas } from '../../lib/api'
import { CATEGORIES } from '../settings/labels'
import { BUYER_ID_LABELS } from '../sell/buyer'
import './receipt.css'

const METHODS: Record<Schemas['PaymentMethodTypeEnum'], string> = {
  cash: 'Cash',
  mobile_money: 'Mobile money',
  card: 'Card',
  bank_transfer: 'Bank transfer',
}

export function Receipt({ receipt }: { receipt: Schemas['SaleReceipt'] }) {
  return (
    <article className="receipt" aria-label={`Receipt ${receipt.sale_number}`}>
      {receipt.status === 'voided' && <p className="receipt-copy">VOIDED</p>}
      <p className="receipt-notice">{receipt.notice}</p>
      {receipt.copy_label && <p className="receipt-copy">{receipt.copy_label}</p>}
      <header className="receipt-store">
        <h1>{receipt.store_name || 'Receipt'}</h1>
        {receipt.address && <p>{receipt.address}</p>}
        {receipt.phone && <p>Tel: {receipt.phone}</p>}
        {receipt.tin && <p>TIN: {receipt.tin}</p>}
        {receipt.vrn && <p>VRN: {receipt.vrn}</p>}
        {receipt.header && <p className="receipt-message">{receipt.header}</p>}
      </header>
      <dl className="receipt-section receipt-meta">
        <div><dt>Sale</dt><dd data-receipt-sale>{receipt.sale_number}</dd></div>
        <div><dt>Issued</dt><dd data-receipt-issued>{receipt.issued_at}</dd></div>
        <div><dt>Cashier</dt><dd data-receipt-cashier>{receipt.cashier}</dd></div>
      </dl>
      {(receipt.buyer_name || receipt.buyer_id_type || receipt.buyer_id_number) && <dl className="receipt-section receipt-meta" aria-label="Buyer details">
        {receipt.buyer_name && <div><dt>Buyer</dt><dd>{receipt.buyer_name}</dd></div>}
        {(receipt.buyer_id_type || receipt.buyer_id_number) && <div><dt>{receipt.buyer_id_type ? BUYER_ID_LABELS[receipt.buyer_id_type] : 'ID'}</dt><dd>{receipt.buyer_id_number}</dd></div>}
      </dl>}
      <section className="receipt-section" aria-label="Items">
        <p className="receipt-currency">Amounts in TZS</p>
        <ol className="receipt-items">
          {receipt.lines.map((line, index) => <li key={index}>
            <p className="receipt-item-name">{line.name}</p>
            <div className="receipt-row">
              <span>{line.qty} {line.unit_code} @ {line.unit_price}</span>
              <strong>{line.line_total}</strong>
            </div>
            <div className="receipt-row"><span>Item discount</span><span>{line.line_discount}</span></div>
          </li>)}
        </ol>
      </section>
      <dl className="receipt-section receipt-totals">
        <div><dt>Subtotal</dt><dd>{receipt.subtotal}</dd></div>
        <div><dt>Sale discount</dt><dd>{receipt.sale_discount}</dd></div>
        <div><dt>Discounts total</dt><dd>{receipt.discount_total}</dd></div>
      </dl>
      <section className="receipt-section" aria-label="VAT breakdown">
        <h2>VAT included</h2>
        <dl>
          {receipt.vat.map((group) => <div className="receipt-vat-group" key={`${group.tax_category}-${group.rate}`}>
            <dt>{CATEGORIES[group.tax_category]} ({Number(group.rate)}%)</dt>
            <dd>
              <div className="receipt-row"><span>Gross</span><span>{group.gross}</span></div>
              <div className="receipt-row"><span>VAT</span><span>{group.vat}</span></div>
            </dd>
          </div>)}
        </dl>
        <div className="receipt-row"><span>VAT total</span><span>{receipt.vat_total}</span></div>
      </section>
      <div className="receipt-section receipt-row receipt-total"><span>TOTAL TZS</span><strong>{receipt.total}</strong></div>
      <section className="receipt-section" aria-label="Payments">
        <h2>Payments</h2>
        {receipt.payments.map((payment, index) => <div className="receipt-payment" key={index}>
          <div className="receipt-row"><strong>{METHODS[payment.method]}</strong><strong>{payment.amount}</strong></div>
          {payment.manually_recorded && <p>manually recorded</p>}
          {payment.reference && <p>Reference: {payment.reference}</p>}
          {payment.method === 'cash' && <>
            <div className="receipt-row"><span>Tendered</span><span>{payment.tendered}</span></div>
            <div className="receipt-row"><span>Change given</span><span>{payment.change_given}</span></div>
          </>}
        </div>)}
        <div className="receipt-row receipt-change"><strong>Change due</strong><strong>{receipt.change_due}</strong></div>
      </section>
      <footer className="receipt-section">
        {receipt.footer && <p className="receipt-message">{receipt.footer}</p>}
        <p className="receipt-notice">{receipt.notice}</p>
      </footer>
    </article>
  )
}
