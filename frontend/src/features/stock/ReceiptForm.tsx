import { useState } from 'react'
import { isAxiosError } from 'axios'
import { Link, useNavigate } from '@tanstack/react-router'
import { Alert, Card, Field, buttonClass, inputClass, primaryButtonClass } from '../../components/ui'
import { apiErrors, type Schemas } from '../../lib/api'
import { formatTZS } from '../../lib/format'
import { useCreateReceipt } from './api'
import { receiptConversion } from './conversion'
import { formatQty } from './format'
import { ProductPicker } from './ProductPicker'

type Line = { key: number; product: string; selectedProduct?: Schemas['Product']; qty: string; unit_cost: string; in_purchase_unit: boolean }

export function ReceiptForm() {
  const [supplier, setSupplier] = useState('')
  const [reference, setReference] = useState('')
  const [lines, setLines] = useState<Line[]>([{ key: 0, product: '', qty: '', unit_cost: '', in_purchase_unit: false }])
  const save = useCreateReceipt()
  const navigate = useNavigate()
  const errors = save.error ? apiErrors(save.error) : undefined
  const rawLines: unknown = isAxiosError(save.error) ? save.error.response?.data?.lines : undefined
  const lineError = (index: number, field: string): string | undefined => {
    const value: unknown = Array.isArray(rawLines) ? rawLines[index]?.[field] : undefined
    return Array.isArray(value) ? value.join(' ') : typeof value === 'string' ? value : errors?.fields[field]
  }
  const updateLine = (key: number, values: Partial<Line>) => {
    save.reset()
    setLines(lines.map((line) => line.key === key ? { ...line, ...values } : line))
  }
  return (
    <div className="receipt-editor max-w-[1080px]">
      <h2 className="text-[17px] font-extrabold">New goods receipt</h2>
      <p className="mt-1.5 mb-5 text-xs leading-relaxed text-muted">Save the delivery as a draft. Stock changes only when you confirm the receipt.</p>
      <form className="grid gap-5" onSubmit={(event) => {
        event.preventDefault()
        save.mutate({ supplier_name: supplier.trim(), reference: reference.trim(), lines: lines.map((line) => ({ product: Number(line.product), qty: line.qty, unit_cost: line.unit_cost, in_purchase_unit: line.in_purchase_unit })) }, {
          onSuccess: (receipt) => { void navigate({ to: '/stock/receipts/$receiptId', params: { receiptId: receipt.id } }) },
        })
      }}>
        {errors?.message && <Alert>{errors.message}</Alert>}
        {errors?.fields.lines && !Array.isArray(rawLines) && <Alert>{errors.fields.lines}</Alert>}
        {Array.isArray(rawLines) && rawLines.some((value) => typeof value === 'string') && <Alert>{errors?.fields.lines}</Alert>}
        <Card className="receipt-metadata grid gap-4 p-5 sm:grid-cols-2 sm:p-6">
          <Field label="Supplier name" error={errors?.fields.supplier_name}><input className={inputClass} value={supplier} onChange={(event) => setSupplier(event.target.value)} maxLength={200} required aria-invalid={!!errors?.fields.supplier_name} /></Field>
          <Field label="Reference (optional)" error={errors?.fields.reference}><input className={inputClass} value={reference} onChange={(event) => setReference(event.target.value)} maxLength={100} aria-invalid={!!errors?.fields.reference} /></Field>
        </Card>
        <Card className="receipt-lines overflow-hidden">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-5 py-4">
            <h3 className="text-[15px] font-extrabold">Delivery lines</h3>
            <button type="button" className={buttonClass} onClick={() => { save.reset(); setLines([...lines, { key: Math.max(...lines.map((line) => line.key)) + 1, product: '', qty: '', unit_cost: '', in_purchase_unit: false }]) }}>Add line</button>
          </div>
          {lines.map((line, index) => {
            const product = line.selectedProduct
            const hasConversion = !!product?.purchase_unit && !!product.conversion_factor
            const unitCode = line.in_purchase_unit ? product?.purchase_unit_code : product?.unit_code
            const preview = hasConversion ? receiptConversion(line.qty, line.unit_cost, line.in_purchase_unit ? product.conversion_factor! : '1') : null
            const qtyError = lineError(index, 'qty')
            const costError = lineError(index, 'unit_cost')
            const unitError = lineError(index, 'in_purchase_unit')
            return <fieldset key={line.key} className={`receipt-line ${hasConversion ? 'receipt-line-conversion' : ''} grid min-w-0 gap-4 border-b border-line p-5 last:border-0 sm:p-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,2fr)_auto] lg:items-end`}>
            <legend className="sr-only">Line {index + 1}</legend>
            <ProductPicker label={`Product (line ${index + 1})`} value={line.product} selectedProduct={product} onChange={(value, selectedProduct) => updateLine(line.key, { product: value, selectedProduct, in_purchase_unit: false, qty: '', unit_cost: '' })} error={lineError(index, 'product')} />
            <div className="receipt-line-entry grid min-w-0 gap-3">
              {hasConversion && <fieldset className="receipt-unit-choice" aria-describedby={unitError ? `receipt-unit-error-${line.key}` : undefined} aria-invalid={!!unitError}>
                <legend className="text-xs font-bold">Receiving unit (line {index + 1})</legend>
                <div className="flex flex-wrap gap-x-5">
                  {[false, true].map((purchase) => <label key={String(purchase)} className="inline-flex min-h-11 items-center gap-2 text-xs font-semibold">
                    <input type="radio" className="size-4 accent-primary" name={`receiving-unit-${line.key}`} checked={line.in_purchase_unit === purchase} onChange={() => updateLine(line.key, { in_purchase_unit: purchase, qty: '', unit_cost: '' })} />
                    {purchase ? `${product.purchase_unit_code} (purchase)` : `${product.unit_code} (sale)`}
                  </label>)}
                </div>
                {unitError && <p id={`receipt-unit-error-${line.key}`} className="text-xs text-danger">{unitError}</p>}
              </fieldset>}
              <div className="grid gap-4 sm:grid-cols-2">
                <Field label={`Quantity (${unitCode ? `${unitCode}, ` : ''}line ${index + 1})`} error={qtyError} errorId={`receipt-qty-error-${line.key}`}><input className={inputClass} type="number" inputMode="decimal" min="0.001" step="0.001" value={line.qty} onChange={(event) => updateLine(line.key, { qty: event.target.value })} required aria-invalid={!!qtyError} aria-describedby={qtyError ? `receipt-qty-error-${line.key}` : undefined} /></Field>
                <Field label={`Unit cost (TZS${unitCode ? `/${unitCode}` : ''}, line ${index + 1})`} error={costError} errorId={`receipt-cost-error-${line.key}`}><input className={inputClass} type="number" inputMode="decimal" min="0" step="0.01" value={line.unit_cost} onChange={(event) => updateLine(line.key, { unit_cost: event.target.value })} required aria-invalid={!!costError} aria-describedby={costError ? `receipt-cost-error-${line.key}` : undefined} /></Field>
              </div>
            </div>
            <button type="button" className={`${buttonClass} h-11`} disabled={lines.length === 1} aria-label={`Remove line ${index + 1}`} onClick={() => { save.reset(); setLines(lines.filter((item) => item.key !== line.key)) }}>Remove</button>
            {hasConversion && <div className="receipt-conversion-preview text-xs" role="status" aria-label={`Stock preview (line ${index + 1})`}>
              <p className="text-muted">1 {product.purchase_unit_code} = {formatQty(product.conversion_factor!)} {product.unit_code}</p>
              {preview ? <div className="mt-2 flex flex-wrap gap-x-6 gap-y-2 font-semibold tabular-nums">
                <p>Stock increase: <strong>+{formatQty(preview.saleQty)} {product.unit_code}</strong></p>
                <p>Cost per {product.unit_code}: <strong>{formatTZS(preview.saleUnitCost, 2)}</strong></p>
              </div> : <p className="mt-2 text-muted">Enter quantity and unit cost to preview the stock increase.</p>}
              <p className="mt-2 text-muted">Applied when this receipt is confirmed.</p>
            </div>}
          </fieldset>})}
        </Card>
        <div className="flex flex-wrap gap-3">
          <button className={primaryButtonClass} disabled={save.isPending}>{save.isPending ? 'Saving...' : 'Save draft'}</button>
          <Link to="/stock/receipts" className={buttonClass}>Cancel</Link>
        </div>
      </form>
    </div>
  )
}
