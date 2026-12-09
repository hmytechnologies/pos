import { useState } from 'react'
import { Link } from '@tanstack/react-router'
import { Alert, Card, Field, buttonClass, inputClass, primaryButtonClass } from '../../components/ui'
import { apiErrors } from '../../lib/api'
import { useOpeningStock } from './api'
import { ProductPicker } from './ProductPicker'

export function OpeningStock() {
  const [product, setProduct] = useState('')
  const [qty, setQty] = useState('')
  const save = useOpeningStock()
  const errors = save.error ? apiErrors(save.error) : undefined
  return (
    <div className="opening-stock max-w-[640px]">
      <h2 className="text-[17px] font-extrabold">Opening stock</h2>
      <p className="mt-1.5 mb-5 text-xs leading-relaxed text-muted">Set the starting quantity once per product, before it has any stock history.</p>
      <Card className="p-5 sm:p-6">
        <form className="grid gap-5" onSubmit={(event) => { event.preventDefault(); save.mutate({ product: Number(product), qty }) }}>
          {errors?.message && <Alert>{errors.message}</Alert>}
          {save.isSuccess && <Alert tone="success">Opening stock recorded. The stock balance is updated.</Alert>}
          <ProductPicker value={product} onChange={(value) => { setProduct(value); save.reset() }} error={errors?.fields.product} />
          <Field label="Opening quantity" error={errors?.fields.qty}><input className={inputClass} type="number" inputMode="decimal" min="0.001" step="0.001" value={qty} onChange={(event) => setQty(event.target.value)} required aria-invalid={!!errors?.fields.qty} /></Field>
          <div className="flex flex-wrap gap-3 border-t border-line pt-5">
            <button className={primaryButtonClass} disabled={save.isPending || save.isSuccess}>{save.isPending ? 'Recording...' : 'Record opening stock'}</button>
            <Link to="/stock" className={buttonClass}>View stock</Link>
          </div>
        </form>
      </Card>
    </div>
  )
}
