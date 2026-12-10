import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useToast } from '../../components/Toast'
import { Link } from '@tanstack/react-router'
import { isAxiosError } from 'axios'
import { Icon } from '../../components/Icon'
import { Alert, Card, PageHeading, buttonClass, primaryButtonClass } from '../../components/ui'
import { api, apiErrors, type Schemas } from '../../lib/api'
import { CATEGORIES } from '../settings/labels'
import { Pagination } from '../stock/Pagination'
import { importBody, importColumnsQuery, importPage, sortImportErrors } from './import'
import './products.css'
import './import.css'

export function ProductImport() {
  const toast = useToast()
  const client = useQueryClient()
  const columns = useQuery(importColumnsQuery)
  const [file, setFile] = useState<File | null>(null)
  const [allowZero, setAllowZero] = useState(false)
  const [dropError, setDropError] = useState('')
  const [offset, setOffset] = useState(0)
  const template = useMutation({
    mutationFn: async () => (await api.get<Blob>('/products/import/template', { responseType: 'blob' })).data,
    onSuccess: (blob) => {
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = 'products-template.xlsx'
      link.click()
      URL.revokeObjectURL(url)
    },
  })
  const preview = useMutation({
    mutationFn: async ({ file, allowZero }: { file: File; allowZero: boolean }) =>
      (await api.post<Schemas['ImportPreview']>('/products/import/preview', importBody(file, allowZero))).data,
  })
  const confirm = useMutation({
    mutationFn: async ({ file, allowZero }: { file: File; allowZero: boolean }) =>
      (await api.post<Schemas['ImportResult']>('/products/import/confirm', importBody(file, allowZero))).data,
    onSuccess: async (result) => {
      toast('Products imported')
      await Promise.all([
        client.invalidateQueries({ queryKey: ['products'] }),
        client.invalidateQueries({ queryKey: ['categories'] }),
        ...(result.opening_movements > 0 ? [
          client.invalidateQueries({ queryKey: ['inventory'] }),
          client.invalidateQueries({ queryKey: ['stock'] }),
        ] : []),
      ])
    },
  })
  const busy = preview.isPending || confirm.isPending
  const conflict = isAxiosError(confirm.error) && confirm.error.response?.status === 409
  const data = preview.data

  function chooseFile(selected: File | null) {
    if (busy) return
    preview.reset()
    confirm.reset()
    setOffset(0)
    setDropError('')
    setFile(selected)
  }

  function runPreview(zero = allowZero) {
    if (!file || busy) return
    preview.reset()
    confirm.reset()
    setOffset(0)
    preview.mutate({ file, allowZero: zero })
  }

  function reset() {
    chooseFile(null)
    setAllowZero(false)
  }

  return (
    <>
      <Link to="/products" className="mb-4 inline-flex items-center gap-2 rounded-sm text-xs text-muted hover:text-primary">
        <Icon name="arrow" className="size-3.5 rotate-180" />Products
      </Link>
      <PageHeading title="Import products" subtitle="Add products and optional opening stock from an Excel or CSV file." />
      {confirm.data ? (
        <ImportResult result={confirm.data} onReset={reset} />
      ) : (
        <div className="grid min-w-0 gap-5">
          <div className={`import-setup grid min-w-0 items-start gap-5 ${data ? 'import-reviewed' : ''}`}>
            {!data && <Card className="import-prepare p-5 sm:p-6">
              <h2 className="text-[15px] font-extrabold">Prepare your file</h2>
              <p className="mt-2 text-xs leading-relaxed text-muted">Start with the Excel template, replace the example rows and pick Unit, Tax category and Category from their dropdowns.</p>
              <button type="button" className={`${buttonClass} mt-4`} disabled={template.isPending} onClick={() => template.mutate()}>{template.isPending ? 'Downloading template...' : 'Download Excel template'}</button>
              {template.isError && <div className="mt-4"><ImportRequestError error={template.error} /></div>}
              <p className="mt-4 text-xs leading-relaxed text-muted">One product per row. Required columns: SKU, name, unit, retail price and tax category.</p>
            </Card>}
            <Card className="min-w-0 p-5 sm:p-6">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0">
                  <h2 className="text-[15px] font-extrabold">{data ? 'Review your import' : 'Upload your file'}</h2>
                  <p className="mt-2 text-xs leading-relaxed text-muted [overflow-wrap:anywhere]">{data ? file?.name : 'Preview the rows before creating any products.'}</p>
                </div>
                {data && <button type="button" className={buttonClass} disabled={busy} onClick={() => chooseFile(null)}>Choose another file</button>}
              </div>
              {!data && <div
                className="import-file mt-4 rounded-control border border-control-line bg-canvas p-4"
                onDragOver={(event) => event.preventDefault()}
                onDrop={(event) => {
                  event.preventDefault()
                  if (busy) return
                  if (event.dataTransfer.files.length !== 1) {
                    setDropError('Choose one file at a time.')
                    return
                  }
                  chooseFile(event.dataTransfer.files[0])
                }}
              >
                <label className="grid gap-2 text-xs font-bold">
                  Excel or CSV file
                  <input type="file" accept=".xlsx,.csv,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" disabled={busy}
                    className="w-full min-w-0 text-xs font-normal"
                    onChange={(event) => chooseFile(event.target.files?.[0] ?? null)} />
                </label>
                <p className="mt-3 text-xs text-muted">{file ? `Selected: ${file.name}` : 'Or drop one file here.'}</p>
                <p className="mt-1 text-xs text-muted">Up to 5 MB. Excel (.xlsx) or CSV (UTF-8).</p>
              </div>}
              <label className="mt-4 flex items-center gap-3 text-xs font-semibold">
                <input type="checkbox" className="size-4 shrink-0" checked={allowZero} disabled={busy} onChange={(event) => {
                  const checked = event.target.checked
                  setAllowZero(checked)
                  preview.reset()
                  confirm.reset()
                  if (file) runPreview(checked)
                }} />
                Allow zero retail prices
              </label>
              <p className="mt-2 text-xs leading-relaxed text-muted">Products priced at TZS 0 will be sold for free. Changing this option checks the file again.</p>
              {dropError && <div className="mt-4"><Alert>{dropError}</Alert></div>}
              {preview.isError && <div className="mt-4"><ImportRequestError error={preview.error} /></div>}
              {!data && <div className="mt-5 flex flex-wrap items-center gap-3">
                <button type="button" className={primaryButtonClass} disabled={!file || busy} onClick={() => runPreview()}>{preview.isPending ? 'Checking file...' : 'Preview file'}</button>
                <p className="text-xs text-muted" role="status">{preview.isPending ? 'Checking rows. Nothing is being saved.' : 'Nothing is saved until you confirm.'}</p>
              </div>}
              {data && <>
                <dl className="import-counts mt-5 grid gap-4 py-4">
                  <div><dt>Total rows</dt><dd>{data.total_rows}</dd></div>
                  <div><dt>Valid products</dt><dd>{data.valid_count}</dd></div>
                  <div><dt>Rows to skip</dt><dd>{data.skipped_count}</dd></div>
                </dl>
                {data.new_categories.length > 0 && <p className="mt-4 text-xs leading-relaxed [overflow-wrap:anywhere]"><span className="font-bold">New categories: </span>{data.new_categories.join(', ')}</p>}
                {confirm.isError && <div className="mt-4"><ImportRequestError error={confirm.error} /></div>}
                <div className="mt-5 flex flex-wrap items-center justify-between gap-3">
                  <p className="max-w-[65ch] text-xs leading-relaxed text-muted">Only valid products will be created. Rows with errors will be skipped. Opening quantities create stock movements.</p>
                  {conflict ? (
                    <button type="button" className={primaryButtonClass} disabled={busy} onClick={() => runPreview()}>Retry preview</button>
                  ) : (
                    <button type="button" className={primaryButtonClass} disabled={data.valid_count === 0 || busy} onClick={() => {
                      if (file && !busy && data.valid_count > 0) confirm.mutate({ file, allowZero })
                    }}>{confirm.isPending ? 'Importing products...' : `Import ${productCount(data.valid_count)}`}</button>
                  )}
                </div>
              </>}
            </Card>
          </div>
          {data && <>
            <ImportErrors key={`preview-${preview.submittedAt}`} errors={data.errors} skipped={data.skipped_count} />
            <Card className="min-w-0 overflow-hidden">
              <div className="border-b border-line px-5 py-4">
                <h2 className="text-[15px] font-extrabold">Valid products ({data.valid_count})</h2>
                <p className="mt-1 text-xs text-muted">These values will be saved. Prices and costs are in TZS.</p>
              </div>
              <div className="overflow-x-auto" role="region" aria-label="Valid products" tabIndex={0}>
                <table className="product-table import-products w-full border-collapse text-left text-xs" role="table">
                  <thead role="rowgroup"><tr role="row" className="bg-[#f8fafc] text-muted">
                    {['Row', 'SKU / name', 'Barcodes', 'Category', 'Unit', 'Price (TZS)', 'Cost (TZS)', 'Tax', 'Min stock', 'Opening qty'].map((label) => <th role="columnheader" scope="col" key={label}>{label}</th>)}
                  </tr></thead>
                  <tbody role="rowgroup">
                    {data.rows.length === 0 && <tr role="row"><td role="cell" colSpan={10} className="product-empty">No valid products. Correct the errors and upload the file again.</td></tr>}
                    {importPage(data.rows, offset).map((row) => <tr role="row" key={row.row}>
                      <td role="cell" data-label="Row" className="tabular-nums">{row.row}</td>
                      <td role="cell" className="import-product-name"><p className="font-bold">{row.name}</p><p className="mt-1 text-muted">{row.sku}</p></td>
                      <td role="cell" data-label="Barcodes">{row.barcodes.join(', ') || 'None'}</td>
                      <td role="cell" data-label="Category">{row.category || 'Uncategorized'}</td>
                      <td role="cell" data-label="Unit">{row.unit}</td>
                      <td role="cell" data-label="Price (TZS)" className="whitespace-nowrap tabular-nums">{row.retail_price}</td>
                      <td role="cell" data-label="Cost (TZS)" className="whitespace-nowrap tabular-nums">{row.cost}</td>
                      <td role="cell" data-label="Tax">{CATEGORIES[row.tax_category]}</td>
                      <td role="cell" data-label="Min stock" className="tabular-nums">{row.min_stock}</td>
                      <td role="cell" data-label="Opening qty" className="tabular-nums">{row.opening_qty ?? 'None'}</td>
                    </tr>)}
                  </tbody>
                </table>
              </div>
              <Pagination count={data.rows.length} offset={offset} pending={busy} onChange={setOffset} />
            </Card>
          </>}
          <Card className="min-w-0 overflow-hidden">
            <details open={!data}>
              <summary className="cursor-pointer px-5 py-4 text-[15px] font-extrabold">Column guide</summary>
              <div className="border-t border-line px-5 py-4 text-xs leading-relaxed text-muted">The header is row 1. Leave optional values blank if not needed. Keep barcode cells as text to preserve leading zeros and long numbers.</div>
              {columns.isPending && <p className="px-5 pb-5 text-xs text-muted">Loading column guide...</p>}
              {columns.isError && <div className="px-5 pb-5"><ImportRequestError error={columns.error} /><button type="button" className={`${buttonClass} mt-3`} onClick={() => void columns.refetch()}>Retry column guide</button></div>}
              <div className="overflow-x-auto" role="region" aria-label="Template columns" tabIndex={0}>
                <table className="product-table import-guide w-full border-collapse text-left text-xs" role="table">
                  <thead role="rowgroup"><tr role="row" className="bg-[#f8fafc] text-muted">{['Column', 'Required', 'Description', 'Example'].map((label) => <th role="columnheader" scope="col" key={label}>{label}</th>)}</tr></thead>
                  <tbody role="rowgroup">{columns.data?.map((column) => <tr role="row" key={column.name}>
                    <td role="cell" className="font-bold">{column.label}</td>
                    <td role="cell" data-label="Required">{column.required ? 'Required' : 'Optional'}</td>
                    <td role="cell" data-label="Description">{column.description}</td>
                    <td role="cell" data-label="Example">{column.example}</td>
                  </tr>)}</tbody>
                </table>
              </div>
            </details>
          </Card>
        </div>
      )}
    </>
  )
}

function ImportRequestError({ error }: { error: unknown }) {
  const errors = apiErrors(error)
  const conflict = isAxiosError(error) && error.response?.status === 409
  return <Alert>{[
    errors.message,
    ...Object.values(errors.fields),
    conflict ? 'Another request may have used a SKU or barcode. Retry the preview before importing again.' : undefined,
  ].filter(Boolean).join(' ')}</Alert>
}

function ImportErrors({ errors, skipped }: { errors: Schemas['ImportError'][]; skipped: number }) {
  const [offset, setOffset] = useState(0)
  const sorted = sortImportErrors(errors)
  const labels = new Map(useQuery(importColumnsQuery).data?.map((column) => [column.name, column.label]))
  if (errors.length === 0) return null
  return (
    <Card className="min-w-0 overflow-hidden">
      <div className="border-b border-line px-5 py-4">
        <h2 className="text-[15px] font-extrabold">Skipped rows ({skipped})</h2>
        <p className="mt-1 text-xs text-muted">Correct these in your file and upload it again. Row numbers include the header as row 1.</p>
      </div>
      <div className="overflow-x-auto" role="region" aria-label="Row errors" tabIndex={0}>
        <table className="product-table import-errors w-full border-collapse text-left text-xs" role="table">
          <thead role="rowgroup"><tr role="row" className="bg-[#f8fafc] text-muted">{['Row', 'Column', 'Reason'].map((label) => <th role="columnheader" scope="col" key={label}>{label}</th>)}</tr></thead>
          <tbody role="rowgroup">{importPage(sorted, offset).map((error, index) => <tr role="row" key={`${error.row}-${error.column}-${index}`}>
            <td role="cell" data-label="Row" className="font-bold tabular-nums">{error.row}</td>
            <td role="cell" data-label="Column">{error.column ? labels.get(error.column) ?? error.column : 'Whole row'}</td>
            <td role="cell" data-label="Reason" className="text-danger">{error.message}</td>
          </tr>)}</tbody>
        </table>
      </div>
      <Pagination count={sorted.length} offset={offset} pending={false} onChange={setOffset} />
    </Card>
  )
}

function ImportResult({ result, onReset }: { result: Schemas['ImportResult']; onReset: () => void }) {
  const [offset, setOffset] = useState(0)
  return (
    <div className="grid min-w-0 gap-5">
      <Card className="p-5 sm:p-6">
        <div role="status"><h2 className="text-[18px] font-extrabold">Import complete: {productCount(result.created_count)} created</h2>
          <p className="mt-2 text-xs leading-relaxed text-muted">{result.opening_movements} opening stock movements recorded. {result.skipped_count} rows skipped.</p></div>
        {result.new_categories.length > 0 && <p className="mt-3 text-xs [overflow-wrap:anywhere]"><span className="font-bold">Categories created: </span>{result.new_categories.join(', ')}</p>}
        <div className="mt-5 flex flex-wrap gap-2">
          <Link to="/products" className={primaryButtonClass}>View products</Link>
          <button type="button" className={buttonClass} onClick={onReset}>Import another file</button>
        </div>
      </Card>
      <ImportErrors errors={result.errors} skipped={result.skipped_count} />
      <Card className="min-w-0 overflow-hidden">
        <h2 className="border-b border-line px-5 py-4 text-[15px] font-extrabold">Created products ({result.created_count})</h2>
        <div className="overflow-x-auto" role="region" aria-label="Created products" tabIndex={0}>
          <table className="product-table w-full border-collapse text-left text-xs" role="table">
            <thead role="rowgroup"><tr role="row" className="bg-[#f8fafc] text-muted"><th role="columnheader" scope="col">Row</th><th role="columnheader" scope="col">SKU</th><th role="columnheader" scope="col">Product</th></tr></thead>
            <tbody role="rowgroup">{importPage(result.products, offset).map((product) => <tr role="row" key={product.id}>
              <td role="cell" data-label="Row" className="tabular-nums">{product.row}</td>
              <td role="cell" data-label="SKU" className="font-bold">{product.sku}</td>
              <td role="cell" data-label="Product"><Link to="/products/$productId" params={{ productId: product.id }} aria-label={`Open product ${product.sku}`} className="rounded-sm font-bold text-primary underline-offset-4 hover:underline">Open product</Link></td>
            </tr>)}</tbody>
          </table>
        </div>
        <Pagination count={result.products.length} offset={offset} pending={false} onChange={setOffset} />
      </Card>
    </div>
  )
}

const productCount = (count: number) => `${count} ${count === 1 ? 'product' : 'products'}`
