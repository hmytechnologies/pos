import { useState } from 'react'
import { isAxiosError } from 'axios'
import { Link, useNavigate } from '@tanstack/react-router'
import { Alert, Card, Field, buttonClass, inputClass, primaryButtonClass } from '../../components/ui'
import { apiErrors } from '../../lib/api'
import { useCreateReceipt } from './api'
import { ProductPicker } from './ProductPicker'

type Line = { key: number; product: string; qty: string; unit_cost: string }

export function ReceiptForm() {
  const [supplier, setSupplier] = useState('')
  const [reference, setReference] = useState('')
  const [lines, setLines] = useState<Line[]>([{ key: 0, product: '', qty: '', unit_cost: '' }])
  const save = useCreateReceipt()
  const navigate = useNavigate()
  const errors = save.error ? apiErrors(save.error) : undefined
  const rawLines: unknown = isAxiosError(save.error) ? save.error.response?.data?.lines : undefined
  const lineError = (index: number, field: string): string | undefined => {
    const value: unknown = Array.isArray(rawLines) ? rawLines[index]?.[field] : undefined
    return Array.isArray(value) ? value.join(' ') : typeof value === 'string' ? value : errors?.fields[field]
  }
  const updateLine = (key: number, field: 'product' | 'qty' | 'unit_cost', value: string) => {
    setLines(lines.map((line) => line.key === key ? { ...line, [field]: value } : line))
  }
  return (
    <div className="receipt-editor max-w-[1080px]">
      <h2 className="text-[17px] font-extrabold">New goods receipt</h2>
      <p className="mt-1.5 mb-5 text-xs leading-relaxed text-muted">Save the delivery as a draft. Stock changes only when you confirm the receipt.</p>
      <form className="grid gap-5" onSubmit={(event) => {
        event.preventDefault()
        save.mutate({ supplier_name: supplier.trim(), reference: reference.trim(), lines: lines.map((line) => ({ product: Number(line.product), qty: line.qty, unit_cost: line.unit_cost, in_purchase_unit: false })) }, {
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
            <button type="button" className={buttonClass} onClick={() => { save.reset(); setLines([...lines, { key: Math.max(...lines.map((line) => line.key)) + 1, product: '', qty: '', unit_cost: '' }]) }}>Add line</button>
          </div>
          {lines.map((line, index) => <fieldset key={line.key} className="receipt-line grid min-w-0 gap-4 border-b border-line p-5 last:border-0 sm:p-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)_minmax(0,1fr)_auto] lg:items-end">
            <legend className="sr-only">Line {index + 1}</legend>
            <ProductPicker label={`Product (line ${index + 1})`} value={line.product} onChange={(value) => updateLine(line.key, 'product', value)} error={lineError(index, 'product')} />
            <Field label={`Quantity (line ${index + 1})`} error={lineError(index, 'qty')}><input className={inputClass} type="number" inputMode="decimal" min="0.001" step="0.001" value={line.qty} onChange={(event) => updateLine(line.key, 'qty', event.target.value)} required aria-invalid={!!lineError(index, 'qty')} /></Field>
            <Field label={`Unit cost (TZS, line ${index + 1})`} error={lineError(index, 'unit_cost')}><input className={inputClass} type="number" inputMode="decimal" min="0" step="0.01" value={line.unit_cost} onChange={(event) => updateLine(line.key, 'unit_cost', event.target.value)} required aria-invalid={!!lineError(index, 'unit_cost')} /></Field>
            <button type="button" className={`${buttonClass} h-11`} disabled={lines.length === 1} aria-label={`Remove line ${index + 1}`} onClick={() => { save.reset(); setLines(lines.filter((item) => item.key !== line.key)) }}>Remove</button>
          </fieldset>)}
        </Card>
        <div className="flex flex-wrap gap-3">
          <button className={primaryButtonClass} disabled={save.isPending}>{save.isPending ? 'Saving...' : 'Save draft'}</button>
          <Link to="/stock/receipts" className={buttonClass}>Cancel</Link>
        </div>
      </form>
    </div>
  )
}
