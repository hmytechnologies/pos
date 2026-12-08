import { useEffect, useRef, useState, type SubmitEvent } from 'react'
import { isAxiosError } from 'axios'
import { Alert, buttonClass, inputClass, primaryButtonClass } from '../../components/ui'
import { apiErrors, type Schemas } from '../../lib/api'
import { formatTZS } from '../../lib/format'
import { useCheckout } from './api'
import type { CartLine } from './cart'
import { checkoutRequest, clearPendingCheckout, prepareCheckout, type PendingCheckout } from './pendingCheckout'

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

export function Checkout({ session, cart, total, refreshing, quoteReady, recovery, onCancel, onComplete, onNewSale, onRequote }: {
  session: number
  cart: CartLine[]
  total: string
  refreshing: boolean
  quoteReady: boolean
  recovery: PendingCheckout | null
  onCancel: () => void
  onComplete: () => void
  onNewSale: () => void
  onRequote: () => Promise<unknown>
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const amountInput = useRef<HTMLInputElement>(null)
  const newSaleButton = useRef<HTMLButtonElement>(null)
  const confirmButton = useRef<HTMLButtonElement>(null)
  const inFlight = useRef(false)
  const [tendered, setTendered] = useState(recovery?.tendered ?? '')
  const [pending, setPending] = useState(recovery)
  const [error, setError] = useState('')
  const [uncertain, setUncertain] = useState(Boolean(recovery))
  const [sale, setSale] = useState<Schemas['Sale']>()
  const mutation = useCheckout()
  const busy = mutation.isPending || (refreshing && !pending)
  const due = pending?.expected_total ?? total
  const quickAmounts = [5000, 10000, 20000, 50000].filter((amount) => amount >= Number(due) && amount !== Number(due))

  useEffect(() => {
    const element = dialog.current
    element?.showModal()
    amountInput.current?.focus()
    return () => element?.close()
  }, [])

  useEffect(() => {
    if (sale) newSaleButton.current?.focus()
  }, [sale])

  useEffect(() => {
    if (error && !busy) {
      if (uncertain) confirmButton.current?.focus()
      else amountInput.current?.focus()
    }
  }, [error, busy, uncertain])

  function cancel() {
    if (inFlight.current || mutation.isPending) return
    clearPendingCheckout()
    onCancel()
  }

  async function submit(event: SubmitEvent) {
    event.preventDefault()
    if (inFlight.current || busy || sale || (!pending && !quoteReady)) return
    if (!pending && !/^\d{1,12}(?:\.\d{1,2})?$/.test(tendered.trim())) {
      setError('Enter the cash received in TZS, with up to 2 decimal places.')
      amountInput.current?.focus()
      return
    }
    let attempt: PendingCheckout
    try {
      attempt = pending ?? prepareCheckout(session, recovery?.lines ?? cart.map(({ product, qty }) => ({ product, qty })), tendered.trim(), total)
    } catch {
      setError('Payment could not be saved safely on this till. Enable session storage and try again.')
      return
    }
    inFlight.current = true
    setPending(attempt)
    setError('')
    try {
      const completed = await mutation.mutateAsync(checkoutRequest(attempt))
      clearPendingCheckout()
      setSale(completed)
      onComplete()
    } catch (failure) {
      const noResponse = isAxiosError(failure) && !failure.response
      const unknownResult = noResponse || !isAxiosError(failure) || (failure.response?.status ?? 500) >= 500
      setUncertain(unknownResult)
      setError(noResponse
        ? 'Connection lost. The sale was not completed. Check the connection and press Retry.'
        : checkoutError(failure, cart))
      if (!unknownResult) {
        clearPendingCheckout()
        setPending(null)
        if (isAxiosError(failure) && failure.response?.status === 409) await onRequote()
        amountInput.current?.focus()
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
      {sale ? <section className="checkout-complete" aria-live="polite" aria-atomic="true">
        <h2 id="checkout-title">Sale complete</h2>
        <p className="checkout-sale-number">{sale.number}</p>
        <div className="checkout-change"><span>Change due</span><strong>{formatTZS(sale.change_due)}</strong></div>
        <dl className="checkout-summary">
          <div><dt>Total</dt><dd>{formatTZS(sale.total)}</dd></div>
          <div><dt>Cash received</dt><dd>{formatTZS(sale.payments[0].tendered)}</dd></div>
        </dl>
        <button ref={newSaleButton} type="button" className={`${primaryButtonClass} checkout-confirm`} onClick={onNewSale}>New sale (Enter)</button>
      </section> : <form onSubmit={submit} className="checkout-form" aria-busy={busy}>
        <div className="checkout-heading">
          <h2 id="checkout-title">{recovery ? 'Finish the last payment' : 'Cash payment'}</h2>
          {!uncertain && <button type="button" className={buttonClass} disabled={busy} onClick={cancel}>Cancel (Esc)</button>}
        </div>
        {recovery && <p className="checkout-help">A payment was interrupted. Retry it to check the result without creating a duplicate sale.</p>}
        <div className="checkout-due"><span>Total due</span><strong>{formatTZS(due)}</strong></div>
        <label className="checkout-amount" htmlFor="cash-received">
          <span>Cash received (TZS)</span>
          <input ref={amountInput} id="cash-received" className={inputClass} type="text" inputMode="decimal" autoComplete="off"
            value={tendered} readOnly={uncertain} disabled={busy}
            onChange={(event) => { setTendered(event.target.value); setError('') }}
            aria-invalid={Boolean(error) && !uncertain} aria-describedby={error ? 'checkout-error' : undefined} />
        </label>
        {!uncertain && <div className="checkout-quick" aria-label="Quick cash amounts">
          {[due, ...quickAmounts.map(String)].map((amount, index) => <button key={amount} type="button" className={buttonClass} disabled={busy}
            onClick={() => { setTendered(amount); setError(''); amountInput.current?.focus() }}>{index === 0 ? 'Exact' : formatTZS(amount).replace('TZS ', '')}</button>)}
        </div>}
        {error && <div id="checkout-error"><Alert>{error}</Alert></div>}
        {!pending && !refreshing && !quoteReady && <p className="checkout-help" role="status">Could not refresh the total. Cancel this payment and retry the quote.</p>}
        <button ref={confirmButton} type="submit" className={`${primaryButtonClass} checkout-confirm`} disabled={busy || (!pending && !quoteReady) || (!uncertain && !tendered.trim())}>
          {mutation.isPending ? 'Completing sale...' : refreshing ? 'Updating total...' : uncertain ? 'Retry' : 'Complete sale (Enter)'}
        </button>
        {recovery && <button type="button" className={`${buttonClass} checkout-discard`} disabled={busy}
          onClick={() => { if (window.confirm('Discard the saved payment? It may already have completed. Only discard after checking that no sale was completed.')) cancel() }}>Discard last payment</button>}
      </form>}
    </dialog>
  )
}
