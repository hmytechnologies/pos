import { type FormEvent, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Alert, Field, buttonClass, inputClass, primaryButtonClass } from '../../components/ui'
import { apiErrors, type Schemas } from '../../lib/api'
import { CATEGORIES } from '../settings/labels'
import { categoriesQuery, unitsQuery, useCreateCategory, type Product } from './api'

type Props = {
  product?: Product
  pending: boolean
  error: unknown
  onSubmit: (values: Schemas['ProductWrite']) => void
}

export function ProductForm({ product, pending, error, onSubmit }: Props) {
  const [name, setName] = useState(product?.name ?? '')
  const [sku, setSku] = useState(product?.sku ?? '')
  const [barcodes, setBarcodes] = useState(product?.barcodes.join('\n') ?? '')
  const [category, setCategory] = useState(product?.category?.toString() ?? '')
  const [unit, setUnit] = useState(product?.unit.toString() ?? '')
  const [cost, setCost] = useState(product?.last_cost ?? '')
  const [price, setPrice] = useState(product?.retail_price ?? '')
  const [tax, setTax] = useState<Schemas['TaxCategoryEnum']>(product?.tax_category ?? 'standard')
  const [minStock, setMinStock] = useState(product?.min_stock ?? '0')
  const [active, setActive] = useState(product?.is_active ?? true)
  const [confirmFree, setConfirmFree] = useState(false)
  const [showCategory, setShowCategory] = useState(false)
  const [categoryName, setCategoryName] = useState('')
  const categories = useQuery(categoriesQuery)
  const units = useQuery(unitsQuery)
  const createCategory = useCreateCategory()
  const errors = error ? apiErrors(error) : undefined
  const categoryErrors = createCategory.error ? apiErrors(createCategory.error) : undefined
  const zeroPrice = /^[+-]?(?:0+(?:\.0*)?|\.0+)$/.test(price.trim())
  const addCategory = () => {
    if (!categoryName.trim() || createCategory.isPending) return
    createCategory.mutate(categoryName.trim(), {
      onSuccess: (created) => { setCategory(String(created.id)); setCategoryName(''); setShowCategory(false) },
    })
  }
  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (zeroPrice && !confirmFree) return
    onSubmit({
      name: name.trim(), sku: sku.trim(), barcodes: barcodes.split(/[,\n]/).map((barcode) => barcode.trim()).filter(Boolean),
      category: category ? Number(category) : null, unit: Number(unit),
      last_cost: cost, retail_price: price, tax_category: tax, min_stock: minStock,
      is_active: active, confirm_zero_price: zeroPrice && confirmFree,
    })
  }

  return (
    <form onSubmit={submit} className="@container/product-form grid gap-6" noValidate>
      {errors?.message && <Alert>{errors.message}</Alert>}
      {categories.isError && <Alert>{apiErrors(categories.error).message}</Alert>}
      {units.isError && <Alert>{apiErrors(units.error).message}</Alert>}
      <fieldset className="grid min-w-0 gap-4">
        <legend className="mb-4 text-[15px] font-extrabold">Product details</legend>
        <div className="grid gap-4 @min-[420px]/product-form:grid-cols-[1.4fr_1fr]">
          <Field label="Name" error={errors?.fields.name}><input className={inputClass} value={name} onChange={(event) => setName(event.target.value)} maxLength={200} required aria-invalid={!!errors?.fields.name} /></Field>
          <Field label="SKU" error={errors?.fields.sku}><input className={inputClass} value={sku} onChange={(event) => setSku(event.target.value)} maxLength={64} required aria-invalid={!!errors?.fields.sku} /></Field>
        </div>
        <div className="grid gap-1.5">
          <Field label="Barcodes (optional)" error={errors?.fields.barcodes}>
            <textarea className={`${inputClass} h-20 resize-y py-3`} value={barcodes} onChange={(event) => setBarcodes(event.target.value)} aria-invalid={!!errors?.fields.barcodes} aria-describedby="barcodes-help" />
          </Field>
          <p id="barcodes-help" className="text-xs text-muted">Separate barcodes with commas or new lines.</p>
        </div>
        <div className="grid gap-4 @min-[420px]/product-form:grid-cols-2">
          <div className="grid content-start gap-2">
            <Field label="Category" error={errors?.fields.category}>
              <select className={inputClass} value={category} onChange={(event) => setCategory(event.target.value)} aria-invalid={!!errors?.fields.category} disabled={categories.isPending}>
                <option value="">Uncategorized</option>
                {categories.data?.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
              </select>
            </Field>
            <button type="button" className="w-fit rounded-sm text-xs font-bold text-primary hover:underline" aria-expanded={showCategory} onClick={() => setShowCategory(!showCategory)}>{showCategory ? 'Cancel new category' : 'New category'}</button>
          </div>
          <Field label="Unit" error={errors?.fields.unit}>
            <select className={inputClass} value={unit} onChange={(event) => setUnit(event.target.value)} required aria-invalid={!!errors?.fields.unit} disabled={units.isPending}>
              <option value="">Select a unit</option>
              {units.data?.map((item) => <option key={item.id} value={item.id}>{item.code}</option>)}
            </select>
          </Field>
        </div>
        {showCategory && <div className="grid gap-3 rounded-control bg-canvas p-4">
          {categoryErrors?.message && <Alert>{categoryErrors.message}</Alert>}
          <Field label="New category name" error={categoryErrors?.fields.name}>
            <input className={inputClass} value={categoryName} onChange={(event) => setCategoryName(event.target.value)} maxLength={100} aria-invalid={!!categoryErrors?.fields.name} onKeyDown={(event) => {
              if (event.key === 'Enter') { event.preventDefault(); addCategory() }
            }} />
          </Field>
          <button type="button" className={`${buttonClass} justify-self-start`} disabled={!categoryName.trim() || createCategory.isPending} onClick={addCategory}>{createCategory.isPending ? 'Adding...' : 'Add category'}</button>
        </div>}
      </fieldset>
      <fieldset className="grid min-w-0 gap-4 border-t border-line pt-5">
        <legend className="float-left mb-4 w-full text-[15px] font-extrabold">Pricing and stock</legend>
        <div className="grid gap-4 @min-[420px]/product-form:grid-cols-2">
          <Field label="Retail price (TZS)" error={errors?.fields.retail_price}>
            <input className={inputClass} inputMode="decimal" value={price} onChange={(event) => { setPrice(event.target.value); setConfirmFree(false) }} required aria-invalid={!!errors?.fields.retail_price} />
          </Field>
          <Field label="Cost (TZS)" error={errors?.fields.last_cost}>
            <input className={inputClass} inputMode="decimal" value={cost} onChange={(event) => setCost(event.target.value)} required aria-invalid={!!errors?.fields.last_cost} />
          </Field>
          <Field label="Tax category" error={errors?.fields.tax_category}>
            <select className={inputClass} value={tax} onChange={(event) => setTax(event.target.value as Schemas['TaxCategoryEnum'])} aria-invalid={!!errors?.fields.tax_category}>
              {Object.entries(CATEGORIES).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
          </Field>
          <Field label="Minimum stock" error={errors?.fields.min_stock}>
            <input className={inputClass} inputMode="decimal" value={minStock} onChange={(event) => setMinStock(event.target.value)} aria-invalid={!!errors?.fields.min_stock} />
          </Field>
        </div>
        {zeroPrice && <div className="grid gap-2 rounded-control border border-line bg-canvas p-4">
          <label className="flex items-center gap-3 text-xs font-semibold">
            <input type="checkbox" className="size-4 shrink-0" checked={confirmFree} onChange={(event) => setConfirmFree(event.target.checked)} required aria-invalid={!!errors?.fields.confirm_zero_price} />
            Sell this product for free (TZS 0)
          </label>
          {errors?.fields.confirm_zero_price && <p className="text-xs text-danger">{errors.fields.confirm_zero_price}</p>}
        </div>}
        {product && <Field label="Availability" error={errors?.fields.is_active}>
          <span className="flex items-center gap-3 py-2 text-xs">
            <input type="checkbox" className="size-4" checked={active} onChange={(event) => setActive(event.target.checked)} aria-invalid={!!errors?.fields.is_active} />
            Active product
          </span>
          <span className="text-xs text-muted">Inactive products are hidden from the till.</span>
        </Field>}
      </fieldset>
      <div className="flex justify-end border-t border-line pt-5">
        <button className={`${primaryButtonClass} w-full sm:w-auto`} type="submit" disabled={pending || units.isPending || units.isError || categories.isPending || categories.isError || (zeroPrice && !confirmFree)}>
          {pending ? 'Saving...' : product ? 'Save changes' : 'Create product'}
        </button>
      </div>
    </form>
  )
}
