import { useEffect, useRef, useState, type SubmitEvent } from 'react'
import { createPortal } from 'react-dom'
import { useQuery } from '@tanstack/react-query'
import { isAxiosError } from 'axios'
import { ConfirmDialog } from '../../components/ConfirmDialog'
import { Alert, buttonClass, Field, inputClass, primaryButtonClass } from '../../components/ui'
import { apiErrors, type Schemas } from '../../lib/api'
import { formatTZS } from '../../lib/format'
import { Receipt } from '../receipts/Receipt'
import { saleReceiptQuery } from '../receipts/api'
import { paymentMethodsQuery } from '../settings/api'
import { useCheckout } from './api'
import { cartLines, type CartLine, type PriceTier } from './cart'
import { approvalProblem } from './approvals'
import { checkoutRequest, clearPendingCheckout, prepareCheckout, type PendingCheckout } from './pendingCheckout'
import { PAYMENT_LABELS, remainingBalance } from './payments'
import { BUYER_ID_LABELS, EMPTY_BUYER, type Buyer } from './buyer'

function checkoutError(error: unknown, cart: CartLine[]) {
  if (isAxiosError(error) && error.response?.data?.lines && typeof error.response.data.lines === 'object') {
    const errors = Object.entries(error.response.data.lines).flatMap(([index, fields]) =>
      fields && typeof fields === 'object'
        ? Object.values(fields).map((messages) => `${cart[Number(index)]?.snapshot.name ?? `Item ${Number(index) + 1}`}: ${Array.isArray(messages) ? messages.join(' ') : String(messages)}`)
        : [])
    if (errors.length) return errors.join(' ')
  }
  const errors = apiErrors(error)
  return errors.message ?? (Object.values(errors.fields).join(' ') || 'Could not complete the sale. Try again.')
}

export function Checkout({ session, cart, saleDiscount, priceTier, total, refreshing, quoteReady, recovery, initialBuyer = EMPTY_BUYER, onCancel, onComplete, onNewSale, onRequote, onApproval }: {
  session: number
  cart: CartLine[]
  saleDiscount?: Schemas['DiscountIn'] | null
  priceTier: PriceTier
  total: string
  refreshing: boolean
  quoteReady: boolean
  recovery: PendingCheckout | null
  initialBuyer?: Buyer
  onCancel: () => void
  onComplete: () => void
  onNewSale: () => void
  onRequote: () => Promise<unknown>
  onApproval: (problem: Schemas['ApprovalProblem'], attempt: PendingCheckout) => Promise<void>
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const amountInput = useRef<HTMLInputElement>(null)
  const newSaleButton = useRef<HTMLButtonElement>(null)
  const confirmButton = useRef<HTMLButtonElement>(null)
  const inFlight = useRef(false)
  const [payments, setPayments] = useState<Schemas['PaymentIn'][]>(recovery?.payments ?? [{ method: 'cash', tendered: '', reference: '' }])
  const [fields, setFields] = useState<Record<string, string>>({})
  const [buyer, setBuyer] = useState<Buyer>(recovery ? {
    buyer_name: recovery.buyer_name, buyer_id_type: recovery.buyer_id_type, buyer_id_number: recovery.buyer_id_number,
  } : initialBuyer)
  const [buyerOpen, setBuyerOpen] = useState(false)
  const [pending, setPending] = useState(recovery)
  const [error, setError] = useState('')
  const [confirmDiscard, setConfirmDiscard] = useState(false)
  const [uncertain, setUncertain] = useState(Boolean(recovery))
  const [sale, setSale] = useState<Schemas['Sale']>()
  const mutation = useCheckout()
  const methods = useQuery({ ...paymentMethodsQuery, retry: false })
  const receipt = useQuery({ ...saleReceiptQuery(sale?.id ?? 0), enabled: Boolean(sale) })
  const printedSale = useRef<number | null>(null)
  const busy = mutation.isPending || (refreshing && !pending)
  const due = pending?.expected_total ?? total
  const remaining = remainingBalance(due, payments)
  const availableMethods = methods.isSuccess ? methods.data.filter((method) => method.is_active).map((method) => method.type) : []
  const pureCash = payments.length === 1 && payments[0].method === 'cash'
  const quickAmounts = [5000, 10000, 20000, 50000].filter((amount) => amount >= Number(due) && amount !== Number(due))

  useEffect(() => {
    const element = dialog.current
    element?.showModal()
    if (recovery) confirmButton.current?.focus()
    else amountInput.current?.focus()
    return () => element?.close()
  }, [recovery])

  useEffect(() => {
    if (sale) newSaleButton.current?.focus()
  }, [sale])

  useEffect(() => {
    if (!sale || !receipt.data || printedSale.current === sale.id) return
    const frame = requestAnimationFrame(() => {
      printedSale.current = sale.id
      window.print()
      newSaleButton.current?.focus()
    })
    return () => cancelAnimationFrame(frame)
  }, [sale, receipt.data])

  useEffect(() => {
    if (error && !busy) {
      if (uncertain) confirmButton.current?.focus()
      else {
        const field = dialog.current?.querySelector<HTMLElement>('[aria-invalid="true"]')
        if (field) field.focus()
        else amountInput.current?.focus()
      }
    }
  }, [error, busy, uncertain])

  function cancel() {
    if (inFlight.current || mutation.isPending) return
    clearPendingCheckout()
    onCancel()
  }

  function updatePayment(index: number, patch: Partial<Schemas['PaymentIn']>) {
    setPayments((current) => current.map((payment, position) => position === index ? { ...payment, ...patch } : payment))
    setFields({})
    setError('')
  }

  async function submit(event: SubmitEvent) {
    event.preventDefault()
    if (inFlight.current || busy || sale || (!pending && !quoteReady)) return
    if (!pending) {
      const missing: Record<string, string> = {}
      if (buyer.buyer_id_type && !buyer.buyer_id_number.trim()) missing.buyer_id_number = 'Enter the buyer ID number.'
      if (buyer.buyer_id_number.trim() && !buyer.buyer_id_type) missing.buyer_id_type = 'Choose the buyer ID type.'
      payments.forEach((payment, index) => {
        if (!payment.tendered.trim()) missing[`${index}.tendered`] = 'Enter the amount received in TZS.'
        if (payment.method !== 'cash' && !payment.reference.trim()) missing[`${index}.reference`] = 'Enter the payment reference.'
      })
      if (Object.keys(missing).length) {
        if (missing.buyer_id_type || missing.buyer_id_number) setBuyerOpen(true)
        setFields(missing)
        setError(missing.buyer_id_type || missing.buyer_id_number ? 'Check the buyer details.' : 'Check the payment details.')
        return
      }
    }
    let attempt: PendingCheckout
    try {
      attempt = pending ?? prepareCheckout(session, recovery?.lines ?? cartLines(cart),
        payments.map((payment) => ({ ...payment, tendered: payment.tendered.trim(), reference: payment.reference.trim() })), total, saleDiscount,
        { ...buyer, buyer_name: buyer.buyer_name.trim(), buyer_id_number: buyer.buyer_id_number.trim() }, priceTier)
    } catch {
      setError('Payment could not be saved safely on this till. Enable session storage and try again.')
      return
    }
    inFlight.current = true
    setPending(attempt)
    setError('')
    setFields({})
    try {
      const completed = await mutation.mutateAsync(checkoutRequest(attempt))
      clearPendingCheckout()
      setSale(completed)
      onComplete()
    } catch (failure) {
      const approval = approvalProblem(failure)
      if (approval) {
        try {
          await onApproval(approval, attempt)
          clearPendingCheckout()
        } catch (restoreError) {
          setError(apiErrors(restoreError).message ?? 'Could not restore the sale for approval. Retry when connected.')
        }
        return
      }
      const noResponse = isAxiosError(failure) && !failure.response
      const unknownResult = noResponse || !isAxiosError(failure) || (failure.response?.status ?? 500) >= 500
      setUncertain(unknownResult)
      const buyerFields = Object.fromEntries(Object.entries(apiErrors(failure).fields).filter(([field]) => field.startsWith('buyer_')))
      if (Object.keys(buyerFields).length) {
        setFields(buyerFields)
        setBuyerOpen(true)
      }
      const paymentErrors = isAxiosError(failure) ? failure.response?.data?.payments : null
      const hasPaymentFields = paymentErrors && typeof paymentErrors === 'object'
        && Object.values(paymentErrors).some((value) => value && typeof value === 'object')
      if (isAxiosError(failure) && hasPaymentFields) {
        const nextFields: Record<string, string> = {}
        Object.entries(paymentErrors).forEach(([index, errors]) => {
          if (errors && typeof errors === 'object' && !Array.isArray(errors)) {
            const parsed = apiErrors({ ...failure, isAxiosError: true, response: { data: errors } })
            Object.entries(parsed.fields).forEach(([field, message]) => { nextFields[`${index}.${field}`] = message })
          }
        })
        setFields(nextFields)
      }
      setError(noResponse
        ? 'Connection lost. The sale may already be saved. Check the connection and press Retry.'
        : hasPaymentFields ? 'Check the payment details.' : checkoutError(failure, cart))
      if (!unknownResult) {
        clearPendingCheckout()
        setPending(null)
        if (isAxiosError(failure) && failure.response?.status === 409) await onRequote()
      }
    } finally {
      inFlight.current = false
    }
  }

  return (
    <dialog ref={dialog} className="checkout-dialog" aria-labelledby="checkout-title"
      onCancel={(event) => { event.preventDefault(); if (!uncertain) cancel() }}
      onKeyDown={(event) => {
        if (event.key === 'F9' || (event.key === 'Enter' && event.repeat)) event.preventDefault()
      }}>
      {receipt.data && createPortal(<div className="receipt-print-only"><Receipt receipt={receipt.data} /></div>, document.body)}
      {sale ? <section className="checkout-complete" aria-live="polite" aria-atomic="true">
        <h2 id="checkout-title">Sale complete</h2>
        <p className="checkout-sale-number">{sale.number}</p>
        <div className="checkout-change"><span>Change due</span><strong>{formatTZS(sale.change_due)}</strong></div>
        <dl className="checkout-summary">
          <div><dt>Total</dt><dd>{formatTZS(sale.total)}</dd></div>
          {sale.payments.map((payment, index) => <div key={index}>
            <dt>{payment.method === 'cash' ? 'Cash received' : PAYMENT_LABELS[payment.method]}
              {payment.manually_recorded && <span className="checkout-payment-note">manually recorded</span>}
              {payment.reference && <span className="checkout-payment-note">{payment.reference}</span>}
            </dt>
            <dd>{formatTZS(payment.tendered)}</dd>
          </div>)}
        </dl>
        {receipt.isError && <Alert>The sale is saved, but the receipt could not load. <button type="button" className={buttonClass} onClick={() => void receipt.refetch()}>Retry receipt</button></Alert>}
        <div className="checkout-print-actions">
          <button type="button" className={buttonClass} disabled={!receipt.data} onClick={() => { window.print(); newSaleButton.current?.focus() }}>Print receipt</button>
          <a className={buttonClass} href={`/receipts/${sale.id}?copy=1`}>Reprint (COPY)</a>
        </div>
        <button ref={newSaleButton} type="button" className={`${primaryButtonClass} checkout-confirm`} onClick={onNewSale}>New sale (Enter)</button>
      </section> : <form onSubmit={submit} className="checkout-form" aria-busy={busy} noValidate>
        <div className="checkout-heading">
          <h2 id="checkout-title">{recovery ? 'Finish the last payment' : 'Payment'}</h2>
          {!uncertain && <button type="button" className={buttonClass} disabled={busy} onClick={cancel}>Cancel (Esc)</button>}
        </div>
        {recovery && <p className="checkout-help">A payment was interrupted. Retry it to check the result without creating a duplicate sale.</p>}
        <div className="checkout-due"><span>Total due</span><strong>{formatTZS(due)}</strong></div>
        {methods.isPending && !uncertain && <p className="checkout-help" role="status">Loading payment methods...</p>}
        {methods.isError && !uncertain && <Alert>Could not load payment methods. <button type="button" className={buttonClass} onClick={() => void methods.refetch()}>Retry methods</button></Alert>}
        {payments.map((payment, index) => {
          const id = `payment-${index}`
          const referenceLabel = payment.method === 'mobile_money' ? 'M-Pesa / Lipa Namba ref' : `${PAYMENT_LABELS[payment.method]} reference`
          return <fieldset key={index} className="checkout-payment" disabled={busy || uncertain}>
            <legend>Payment {index + 1}</legend>
            <div className="checkout-payment-fields">
              <div className="checkout-field">
                <label htmlFor={`${id}-method`}>Method</label>
                <select id={`${id}-method`} className={inputClass} value={payment.method}
                  disabled={!availableMethods.length || uncertain}
                  aria-invalid={Boolean(fields[`${index}.method`])} aria-describedby={fields[`${index}.method`] ? `${id}-method-error` : undefined}
                  onChange={(event) => updatePayment(index, { method: event.target.value as Schemas['PaymentIn']['method'], reference: '' })}>
                  {!availableMethods.includes(payment.method) && <option value={payment.method} disabled>{methods.isSuccess ? 'Choose an active method' : PAYMENT_LABELS[payment.method]}</option>}
                  {availableMethods.map((method) => <option key={method} value={method} disabled={payments.some((other, position) => position !== index && other.method === method)}>{PAYMENT_LABELS[method]}</option>)}
                </select>
                {fields[`${index}.method`] && <span id={`${id}-method-error`} className="quantity-error">{fields[`${index}.method`]}</span>}
              </div>
              <div className={`checkout-field${pureCash ? ' checkout-amount' : ''}`}>
                <label htmlFor={`${id}-amount`}>{payment.method === 'cash' ? 'Cash received (TZS)' : 'Amount (TZS)'}</label>
                <input ref={index === 0 ? amountInput : undefined} id={`${id}-amount`} className={inputClass} type="text" inputMode="decimal" autoComplete="off"
                  value={payment.tendered} readOnly={uncertain} required
                  onChange={(event) => updatePayment(index, { tendered: event.target.value })}
                  aria-invalid={Boolean(fields[`${index}.tendered`])} aria-describedby={fields[`${index}.tendered`] ? `${id}-amount-error` : undefined} />
                {fields[`${index}.tendered`] && <span id={`${id}-amount-error`} className="quantity-error">{fields[`${index}.tendered`]}</span>}
              </div>
              {payment.method !== 'cash' && <div className="checkout-field checkout-reference">
                <label htmlFor={`${id}-reference`}>{referenceLabel} (required)</label>
                <input id={`${id}-reference`} className={inputClass} type="text" autoComplete="off" required maxLength={100}
                  value={payment.reference} readOnly={uncertain} onChange={(event) => updatePayment(index, { reference: event.target.value })}
                  aria-invalid={Boolean(fields[`${index}.reference`])} aria-describedby={`${id}-reference-note${fields[`${index}.reference`] ? ` ${id}-reference-error` : ''}`} />
                {fields[`${index}.reference`] && <span id={`${id}-reference-error`} className="quantity-error">{fields[`${index}.reference`]}</span>}
                <p id={`${id}-reference-note`} className="checkout-help">Manually recorded, not proof of settlement.</p>
              </div>}
            </div>
            {payments.length > 1 && !uncertain && <button type="button" className={`${buttonClass} checkout-remove`} aria-label={`Remove payment ${index + 1}`} onClick={() => {
              setPayments(payments.filter((_, position) => position !== index))
              setFields({})
              setError('')
              amountInput.current?.focus()
            }}>Remove</button>}
          </fieldset>
        })}
        {pureCash && !uncertain && <div className="checkout-quick" aria-label="Quick cash amounts">
          {[due, ...quickAmounts.map(String)].map((amount, index) => <button key={amount} type="button" className={buttonClass} disabled={busy}
            onClick={() => { updatePayment(0, { tendered: amount }); amountInput.current?.focus() }}>{index === 0 ? 'Exact' : formatTZS(amount).replace('TZS ', '')}</button>)}
        </div>}
        {!uncertain && availableMethods.some((method) => !payments.some((payment) => payment.method === method)) && <button type="button" className={`${buttonClass} checkout-add`} disabled={busy} onClick={() => {
          const method = availableMethods.find((candidate) => !payments.some((payment) => payment.method === candidate))!
          setPayments([...payments, { method, tendered: '', reference: '' }])
          setFields({})
          setError('')
          requestAnimationFrame(() => dialog.current?.querySelector<HTMLElement>(`#payment-${payments.length}-amount`)?.focus())
        }}>Add payment</button>}
        <details className="checkout-buyer" open={buyerOpen} onToggle={(event) => setBuyerOpen(event.currentTarget.open)}>
          <summary className="text-xs font-bold cursor-pointer">Buyer details <span className="font-normal text-muted">(optional)</span></summary>
          <div className="mt-3 grid gap-3">
            <Field label="Buyer name" error={fields.buyer_name}><input className={inputClass} value={buyer.buyer_name} maxLength={200} readOnly={uncertain || busy}
              aria-invalid={Boolean(fields.buyer_name)} onChange={(event) => setBuyer({ ...buyer, buyer_name: event.target.value })} /></Field>
            <Field label="Buyer ID type" error={fields.buyer_id_type}><select className={inputClass} value={buyer.buyer_id_type} disabled={uncertain || busy}
              aria-invalid={Boolean(fields.buyer_id_type)} onChange={(event) => setBuyer({ ...buyer, buyer_id_type: event.target.value as Buyer['buyer_id_type'] })}>
              <option value="">No ID</option>{Object.entries(BUYER_ID_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select></Field>
            <Field label="Buyer ID number" error={fields.buyer_id_number}><input className={inputClass} value={buyer.buyer_id_number} maxLength={50} readOnly={uncertain || busy}
              aria-invalid={Boolean(fields.buyer_id_number)} onChange={(event) => setBuyer({ ...buyer, buyer_id_number: event.target.value })} /></Field>
          </div>
        </details>
        <div className="checkout-balance" role="status"><span>Remaining balance</span><strong>{remaining === null ? 'Check amounts' : formatTZS(remaining)}</strong></div>
        <p className="checkout-help">Display only. Final amounts and any cash change are confirmed when the sale completes.</p>
        {error && <div id="checkout-error"><Alert>{error}</Alert></div>}
        {!pending && !refreshing && !quoteReady && <p className="checkout-help" role="status">Could not refresh the total. Cancel this payment and retry the quote.</p>}
        <button ref={confirmButton} type="submit" className={`${primaryButtonClass} checkout-confirm`} disabled={busy || (!pending && !quoteReady) || (!uncertain && payments.every((payment) => !payment.tendered.trim()))}>
          {mutation.isPending ? 'Completing sale...' : refreshing ? 'Updating total...' : uncertain ? 'Retry' : 'Complete sale (Enter)'}
        </button>
        {recovery && <button type="button" className={`${buttonClass} checkout-discard`} disabled={busy}
          onClick={() => setConfirmDiscard(true)}>Discard last payment</button>}
        {confirmDiscard && <ConfirmDialog title="Discard the saved payment?" confirmLabel="Discard payment"
          onCancel={() => setConfirmDiscard(false)} onConfirm={() => { setConfirmDiscard(false); cancel() }}>
          It may already have completed. Only discard after checking that no sale was completed.
        </ConfirmDialog>}
      </form>}
    </dialog>
  )
}
