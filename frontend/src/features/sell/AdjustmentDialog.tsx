import { useEffect, useRef, useState, type SubmitEvent } from 'react'
import { Alert, buttonClass, Field, inputClass, primaryButtonClass } from '../../components/ui'
import type { Schemas } from '../../lib/api'
import { formatTZS } from '../../lib/format'
import { tierPrice, type CartLine, type PriceTier } from './cart'

export type AdjustmentTarget = { product: number | null; tab: 'discount' | 'price_override' }

export function AdjustmentDialog({ name, line, priceTier, listPrice, saleDiscount, tab: initialTab, errors, onApply, onCancel }: {
  name: string
  line?: CartLine
  priceTier: PriceTier
  listPrice?: string
  saleDiscount?: Schemas['DiscountIn'] | null
  tab: AdjustmentTarget['tab']
  errors: Record<string, string>
  onApply: (field: AdjustmentTarget['tab'], value: Schemas['DiscountIn'] | Schemas['PriceOverrideIn'] | null) => void
  onCancel: () => void
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [tab, setTab] = useState(initialTab)
  const discount = line ? line.discount : saleDiscount
  const [kind, setKind] = useState<Schemas['DiscountIn']['kind']>(discount?.kind ?? 'percent')
  const [discountValue, setDiscountValue] = useState(discount?.value ?? '')
  const [discountReason, setDiscountReason] = useState(discount?.reason ?? '')
  const [price, setPrice] = useState(line?.price_override?.unit_price ?? '')
  const [priceReason, setPriceReason] = useState(line?.price_override?.reason ?? '')
  const [local, setLocal] = useState<Record<string, string>>({})
  const prefix = `${tab}.`
  const fieldErrors = { ...Object.fromEntries(Object.entries(errors).filter(([key]) => key.startsWith(prefix)).map(([key, value]) => [key.slice(prefix.length), value])), ...local }
  const reason = tab === 'discount' ? discountReason : priceReason
  const value = tab === 'discount' ? discountValue : price
  const currentPrice = listPrice ?? (line ? tierPrice(line.snapshot, priceTier) : null)

  useEffect(() => {
    const element = dialog.current
    element?.showModal()
    element?.querySelector<HTMLInputElement>('input')?.focus()
    return () => element?.close()
  }, [])

  function submit(event: SubmitEvent) {
    event.preventDefault()
    const missing: Record<string, string> = {}
    if (!value.trim()) missing[tab === 'discount' ? 'value' : 'unit_price'] = 'Enter a value.'
    if (!reason.trim()) missing.reason = 'Enter a reason for this change.'
    setLocal(missing)
    if (Object.keys(missing).length) return
    onApply(tab, tab === 'discount' ? { kind, value: value.trim(), reason: reason.trim(), approval: '' } : { unit_price: value.trim(), reason: reason.trim(), approval: '' })
  }

  return <dialog ref={dialog} className="checkout-dialog adjustment-dialog" aria-labelledby="adjustment-title" onCancel={(event) => { event.preventDefault(); onCancel() }}>
    <form className="adjustment-form" onSubmit={submit} noValidate>
      <div className="checkout-heading"><h2 id="adjustment-title">{line ? 'Adjust item' : 'Sale discount'}</h2><button type="button" className={buttonClass} onClick={onCancel}>Cancel</button></div>
      <div className="adjustment-context"><strong>{name}</strong>{line && <span>{priceTier === 'wholesale' ? 'Wholesale' : 'Retail'} list price {currentPrice === null ? '—' : formatTZS(currentPrice)}</span>}</div>
      {line && <div className="adjustment-tabs" aria-label="Adjustment type">
        <button type="button" aria-pressed={tab === 'discount'} onClick={() => { setTab('discount'); setLocal({}) }}>Item discount</button>
        <button type="button" aria-pressed={tab === 'price_override'} onClick={() => { setTab('price_override'); setLocal({}) }}>Price override</button>
      </div>}
      {tab === 'discount' ? <div className="adjustment-values">
        <Field label="Discount type" error={fieldErrors.kind}><select className={inputClass} value={kind} aria-invalid={Boolean(fieldErrors.kind)} onChange={(event) => setKind(event.target.value as Schemas['DiscountIn']['kind'])}><option value="percent">Percent (%)</option><option value="amount">Amount (TZS)</option></select></Field>
        <Field label="Discount value" error={fieldErrors.value}><input className={inputClass} type="text" inputMode="decimal" value={discountValue} autoComplete="off" aria-invalid={Boolean(fieldErrors.value)} onChange={(event) => setDiscountValue(event.target.value)} /></Field>
      </div> : <Field label="New unit price (TZS)" error={fieldErrors.unit_price}><input className={inputClass} type="text" inputMode="decimal" value={price} autoComplete="off" aria-invalid={Boolean(fieldErrors.unit_price)} onChange={(event) => setPrice(event.target.value)} /></Field>}
      <Field label="Reason" error={fieldErrors.reason}><input className={inputClass} value={reason} maxLength={200} autoComplete="off" aria-invalid={Boolean(fieldErrors.reason)}
        onChange={(event) => tab === 'discount' ? setDiscountReason(event.target.value) : setPriceReason(event.target.value)} /></Field>
      {(fieldErrors.non_field_errors || errors[tab]) && <Alert>{fieldErrors.non_field_errors ?? errors[tab]}</Alert>}
      <p className="checkout-help">Totals are confirmed by the server. Manager approval is requested only when required.</p>
      <div className="adjustment-actions">{(tab === 'discount' ? discount : line?.price_override) && <button type="button" className={buttonClass} onClick={() => onApply(tab, null)}>Remove {tab === 'discount' ? 'discount' : 'override'}</button>}
        <button type="submit" className={primaryButtonClass}>Apply changes</button></div>
    </form>
  </dialog>
}
