import { type FormEvent, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { Icon } from '../../components/Icon'
import { Alert, Card, Field, PageHeading, Pill, buttonClass, inputClass, primaryButtonClass } from '../../components/ui'
import { apiErrors } from '../../lib/api'
import { formatTZS } from '../../lib/format'
import { CATEGORIES } from '../settings/labels'
import { categoriesQuery, PAGE_SIZE, productsQuery, type ProductFilters } from './api'
import './products.css'

export function ProductList() {
  const [search, setSearch] = useState('')
  const [filters, setFilters] = useState<ProductFilters>({ q: '', status: 'active', category: '', offset: 0 })
  const products = useQuery(productsQuery(filters))
  const categories = useQuery(categoriesQuery)
  const data = products.data
  const applySearch = (event: FormEvent) => {
    event.preventDefault()
    setFilters({ ...filters, q: search.trim(), offset: 0 })
  }

  return (
    <>
      <PageHeading
        title="Products"
        subtitle="Manage your catalog, prices and product details."
        actions={<div className="flex gap-2">
          <Link to="/products/import" className={buttonClass}>Import CSV</Link>
          <Link to="/products/new" className={primaryButtonClass}><Icon name="plus" className="size-4" />Add product</Link>
        </div>}
      />
      {products.isError && <div className="mb-4"><Alert>{apiErrors(products.error).message}</Alert></div>}
      {categories.isError && <div className="mb-4"><Alert>{apiErrors(categories.error).message}</Alert></div>}
      <Card className="product-list overflow-hidden">
        <form onSubmit={applySearch} className="product-filters grid grid-cols-2 items-end gap-4 border-b border-line p-4 sm:grid-cols-[minmax(0,1fr)_150px_180px] sm:p-5">
          <div className="col-span-2 flex items-end gap-2 sm:col-span-1">
            <div className="min-w-0 flex-1"><Field label="Search products">
              <input className={inputClass} type="search" value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Name, SKU or barcode" />
            </Field></div>
            <button className={`${buttonClass} h-11`} type="submit">Search</button>
          </div>
          <Field label="Status">
            <select className={inputClass} value={filters.status} onChange={(event) => setFilters({ ...filters, status: event.target.value as ProductFilters['status'], offset: 0 })}>
              <option value="active">Active</option><option value="inactive">Inactive</option><option value="all">All</option>
            </select>
          </Field>
          <Field label="Category">
            <select className={inputClass} value={filters.category} onChange={(event) => setFilters({ ...filters, category: event.target.value, offset: 0 })}>
              <option value="">All categories</option>
              {categories.data?.map((category) => <option key={category.id} value={category.id}>{category.name}</option>)}
            </select>
          </Field>
        </form>
        <div className="overflow-x-auto" role="region" aria-label="Product catalog" tabIndex={0}>
          <table className="product-table w-full border-collapse text-left text-xs" role="table">
            <thead role="rowgroup"><tr role="row" className="bg-[#f8fafc] text-muted">
              {['Name', 'SKU', 'Category', 'Unit', 'Retail price', 'Cost', 'Tax category', 'Status'].map((label) => <th role="columnheader" scope="col" key={label}>{label}</th>)}
            </tr></thead>
            <tbody role="rowgroup">
              {products.isPending && <tr role="row"><td role="cell" colSpan={8} className="product-empty">Loading products...</td></tr>}
              {data?.results.length === 0 && <tr role="row"><td role="cell" colSpan={8} className="product-empty">
                <p className="font-bold text-ink">No products found</p>
                <p className="mt-1 text-muted">Try a different search or filter, or add your first product.</p>
              </td></tr>}
              {data?.results.map((product) => <tr role="row" key={product.id}>
                <td role="cell" className="product-name"><Link to="/products/$productId" params={{ productId: product.id }} className="rounded-sm font-bold underline-offset-4 hover:text-primary hover:underline">{product.name}</Link></td>
                <td role="cell" data-label="SKU">{product.sku}</td>
                <td role="cell" data-label="Category">{product.category_name || 'Uncategorized'}</td>
                <td role="cell" data-label="Unit">{product.unit_code}</td>
                <td role="cell" data-label="Retail price" className="font-semibold whitespace-nowrap tabular-nums">{formatTZS(product.retail_price)}</td>
                <td role="cell" data-label="Cost" className="whitespace-nowrap tabular-nums">{formatTZS(product.last_cost)}</td>
                <td role="cell" data-label="Tax category">{CATEGORIES[product.tax_category]}</td>
                <td role="cell" className="product-status"><Pill tone={product.is_active ? 'success' : 'muted'}>{product.is_active ? 'Active' : 'Inactive'}</Pill></td>
              </tr>)}
            </tbody>
          </table>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line px-5 py-4 text-xs">
          <p className="text-muted" aria-live="polite">{data ? `Showing ${Math.min(filters.offset + data.results.length, data.count)} of ${data.count}` : 'Loading catalog...'}</p>
          <div className="flex gap-2">
            <button type="button" className={buttonClass} disabled={filters.offset === 0 || products.isFetching} onClick={() => setFilters({ ...filters, offset: Math.max(0, filters.offset - PAGE_SIZE) })}>Previous</button>
            <button type="button" className={buttonClass} disabled={!data?.next || products.isFetching} onClick={() => setFilters({ ...filters, offset: filters.offset + PAGE_SIZE })}>Next</button>
          </div>
        </div>
      </Card>
    </>
  )
}
