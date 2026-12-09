import { useQuery, useSuspenseQuery } from '@tanstack/react-query'
import { Link, useNavigate } from '@tanstack/react-router'
import { Icon } from '../../components/Icon'
import { Alert, Card, PageHeading, Pill } from '../../components/ui'
import { apiErrors } from '../../lib/api'
import { formatDateTime, formatTZS } from '../../lib/format'
import { priceHistoryQuery, productQuery, useSaveProduct, type Product } from './api'
import { ProductForm } from './ProductForm'

export function NewProduct() {
  return <ProductEditor />
}

export function EditProduct({ id }: { id: number }) {
  const { data: product } = useSuspenseQuery(productQuery(id))
  return <ProductEditor product={product} />
}

function ProductEditor({ product }: { product?: Product }) {
  const save = useSaveProduct(product?.id)
  const navigate = useNavigate()
  return (
    <>
      <Link to="/products" className="mb-4 inline-flex items-center gap-2 rounded-sm text-xs text-muted hover:text-primary">
        <Icon name="arrow" className="size-3.5 rotate-180" />Products
      </Link>
      <PageHeading
        title={product?.name ?? 'Add product'}
        subtitle={product ? `SKU: ${product.sku}` : 'Set up the details used at the till and in your stock records.'}
        actions={product && <Pill tone={product.is_active ? 'success' : 'muted'}>{product.is_active ? 'Active' : 'Inactive'}</Pill>}
      />
      <div className={`product-editor grid items-start gap-5 ${product ? 'lg:grid-cols-[minmax(0,1fr)_330px]' : 'max-w-[960px]'}`}>
        <Card className="product-form-card min-w-0 p-5 sm:p-6">
          {save.isSuccess && <div className="mb-4"><Alert tone="success">Saved.</Alert></div>}
          <ProductForm
            key={JSON.stringify(product)}
            product={product}
            pending={save.isPending}
            error={save.error}
            onSubmit={(values) => save.mutate(values, {
              onSuccess: (saved) => {
                if (!product) void navigate({ to: '/products/$productId', params: { productId: saved.id } })
              },
            })}
          />
        </Card>
        {product && <PriceHistory id={product.id} />}
      </div>
    </>
  )
}

function PriceHistory({ id }: { id: number }) {
  const history = useQuery(priceHistoryQuery(id))
  return (
    <Card className="product-history min-w-0">
      <div className="border-b border-line px-5 py-4">
        <h2 className="text-[15px] font-extrabold">Price history</h2>
        <p className="mt-1 text-xs text-muted">Retail price, wholesale price and cost changes, newest first.</p>
      </div>
      {history.isError && <div className="p-5"><Alert>{apiErrors(history.error).message}</Alert></div>}
      {history.isPending && <p className="p-5 text-xs text-muted">Loading price history...</p>}
      {history.data?.length === 0 && <p className="p-5 text-xs leading-relaxed text-muted">No price changes yet. Changes to retail price, wholesale price or cost will appear here.</p>}
      <ol className="divide-y divide-line" aria-label="Price changes">
        {history.data?.map((entry) => <li key={entry.id} className="px-5 py-4 text-xs">
          <p className="font-bold">{{ retail_price: 'Retail price', wholesale_price: 'Wholesale price', last_cost: 'Cost' }[entry.field]}</p>
          <p className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 tabular-nums">
            <span className="text-muted">{entry.old_value === null ? 'Not set' : formatTZS(entry.old_value)}</span><span aria-label="to">→</span><span className="font-bold">{entry.new_value === null ? 'Not set' : formatTZS(entry.new_value)}</span>
          </p>
          <p className="mt-2 break-words text-muted">{entry.username}<span aria-hidden> · </span><time dateTime={entry.created_at} className="tabular-nums">{formatDateTime(entry.created_at)}</time></p>
        </li>)}
      </ol>
    </Card>
  )
}
