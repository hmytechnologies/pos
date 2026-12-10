import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Alert, Field, inputClass } from '../../components/ui'
import { apiErrors, type Schemas } from '../../lib/api'
import { productsQuery } from '../products/api'

export function ProductPicker({ value, onChange, label = 'Product', error, optional = false, selectedProduct }: {
  value: string; onChange: (value: string, product?: Schemas['Product']) => void; label?: string; error?: string; optional?: boolean
  selectedProduct?: Pick<Schemas['Product'], 'id' | 'name' | 'sku' | 'unit_code'>
}) {
  const [search, setSearch] = useState('')
  const products = useQuery(productsQuery({ q: search, status: 'active', category: '', offset: 0 }))
  return (
    <div className="grid min-w-0 content-start gap-3">
      <Field label={`Search ${label.toLowerCase()}`}>
        <input className={inputClass} type="search" placeholder="Name, SKU or barcode" value={search} onChange={(event) => { setSearch(event.target.value); if (!selectedProduct) onChange('') }} />
      </Field>
      <Field label={label} error={error}>
        <select className={inputClass} value={value} onChange={(event) => onChange(event.target.value, products.data?.results.find((product) => String(product.id) === event.target.value))} required={!optional} aria-invalid={!!error} disabled={products.isPending}>
          <option value="">{optional ? 'All products' : 'Select a product'}</option>
          {selectedProduct && !products.data?.results.some((product) => product.id === selectedProduct.id) && <option value={selectedProduct.id}>{selectedProduct.name} / {selectedProduct.sku} / {selectedProduct.unit_code}</option>}
          {products.data?.results.map((product) => <option key={product.id} value={product.id}>{product.name} / {product.sku} / {product.unit_code}</option>)}
        </select>
      </Field>
      {products.isError && <Alert>{apiErrors(products.error).message}</Alert>}
      {products.data?.results.length === 0 && <p className="text-xs text-muted">{selectedProduct ? 'No matching products. The selected product is unchanged.' : 'No products found. Try a different name or SKU.'}</p>}
    </div>
  )
}
