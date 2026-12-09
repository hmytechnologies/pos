import { useRef, useState, type SubmitEvent } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Alert, Card, Field, inputClass, primaryButtonClass } from '../../components/ui'
import { apiErrors, type Schemas } from '../../lib/api'
import { formatDateTime } from '../../lib/format'
import { approvalProblem } from '../sell/approvals'
import { ManagerApproval } from '../sell/ManagerApproval'
import { adjustmentStockQuery, adjustmentsQuery, useCreateAdjustment } from './api'
import { ADJUSTMENT_REASONS, buildAdjustment, resultingQty, type AdjustmentMode } from './adjustments'
import { formatQty } from './format'
import { Pagination } from './Pagination'
import { ProductPicker } from './ProductPicker'
import '../sell/sell.css'

export function Adjustments({ initialProduct, needsApproval }: { initialProduct?: number; needsApproval: boolean }) {
  const [product, setProduct] = useState(initialProduct ? String(initialProduct) : '')
  const [ready, setReady] = useState(false)
  const [result, setResult] = useState<Schemas['Adjustment'] | null>(null)
  const stock = useQuery({ ...adjustmentStockQuery(Number(product)), enabled: Boolean(product) })
  const pickProduct = (value: string) => { setProduct(value); setReady(false); setResult(null) }
  if (!ready && product && stock.isSuccess && !stock.isFetching) setReady(true)

  return <div className="stock-adjustments">
    <h2 className="text-[17px] font-extrabold">Adjust stock</h2>
    <p className="stock-help mt-1.5 mb-5">Record damage, expiry, theft or a count correction. Every adjustment keeps a reason and a before / after record.</p>
    {result && <div className="mb-5"><Alert tone="success">
      Adjustment recorded for {result.product_name}: {formatQty(result.qty_before)} to {formatQty(result.qty_after)} ({Number(result.qty_delta) > 0 ? '+' : ''}{formatQty(result.qty_delta)}).
      {result.approver_username && ` Approved by ${result.approver_username}.`} Ready for the next product.
    </Alert></div>}
    {stock.isError && <div className="mb-4"><Alert>{stock.error instanceof Error && !('isAxiosError' in stock.error) ? stock.error.message : apiErrors(stock.error).message ?? 'Could not load product stock.'} <button type="button" className="underline" onClick={() => void stock.refetch()}>Retry stock</button></Alert></div>}
    {stock.data && ready ? <AdjustmentForm key={product} stock={stock.data} readAt={stock.dataUpdatedAt} needsApproval={needsApproval}
      onProductChange={pickProduct} onComplete={(adjustment) => { setResult(adjustment); setProduct(''); setReady(false) }} />
      : <Card className="p-5 sm:p-6"><div className="max-w-[560px]"><ProductPicker value={product} onChange={pickProduct} /></div>
        <p role="status" className="stock-help mt-5">{product && stock.isFetching ? 'Loading the stock balance before counting...' : 'Choose a product to start. Its stock balance will be saved as the starting point for your count.'}</p>
      </Card>}
    <RecentAdjustments />
  </div>
}

function AdjustmentForm({ stock, readAt, needsApproval, onProductChange, onComplete }: {
  stock: Schemas['StockRow']; readAt: number; needsApproval: boolean
  onProductChange: (product: string) => void; onComplete: (adjustment: Schemas['Adjustment']) => void
}) {
  const [start] = useState(() => ({ qty: stock.qty, readAt }))
  const [mode, setMode] = useState<AdjustmentMode>('counted')
  const [quantity, setQuantity] = useState('')
  const [reason, setReason] = useState<Schemas['ReasonEnum'] | ''>('')
  const [note, setNote] = useState('')
  const [error, setError] = useState('')
  const [fields, setFields] = useState<Record<string, string>>({})
  const [approval, setApproval] = useState<{ problem: Schemas['ApprovalProblem']; body: Schemas['AdjustmentCreate'] } | null>(null)
  const inFlight = useRef(false)
  const form = useRef<HTMLFormElement>(null)
  const save = useCreateAdjustment()
  const busy = save.isPending || Boolean(approval)
  const preview = resultingQty(mode, stock.qty, quantity.trim(), start.qty)
  const quantityField = mode === 'counted' ? 'counted_qty' : 'delta'

  async function record(body: Schemas['AdjustmentCreate']) {
    if (inFlight.current) return
    inFlight.current = true
    setError('')
    setFields({})
    try {
      const result = await save.mutateAsync(body)
      onComplete(result)
    } catch (failure) {
      const problem = approvalProblem(failure)
      if (problem?.approvals.some((needed) => needed.action === 'stock_adjust')) setApproval({ problem, body })
      else {
        setApproval(null)
        const errors = apiErrors(failure)
        setFields(errors.fields)
        setError(errors.message ?? 'Could not record the adjustment. Check the fields and try again.')
      }
    } finally {
      inFlight.current = false
    }
  }

  function submit(event: SubmitEvent) {
    event.preventDefault()
    if (busy || inFlight.current) return
    const result = buildAdjustment({ product: stock.product, mode, quantity, expectedQty: start.qty, reason, note, allowsFraction: stock.allows_fraction })
    setFields(result.fields)
    setError('')
    if (!result.body) {
      const field = Object.keys(result.fields)[0]
      form.current?.querySelector<HTMLElement>(`[name="${field}"]`)?.focus()
      return
    }
    void record(result.body)
  }

  const needed = approval?.problem.approvals.find((item) => item.action === 'stock_adjust')
  return <>
    <Card className="p-5 sm:p-6">
      <form ref={form} onSubmit={submit} noValidate>
        <fieldset disabled={busy} className="min-w-0">
          <div className="stock-adjustment-layout">
            <div className="grid min-w-0 content-start gap-5">
              <ProductPicker value={String(stock.product)} onChange={onProductChange} error={fields.product}
                selectedProduct={{ id: stock.product, name: stock.name, sku: stock.sku, unit_code: stock.unit_code }} />
              <p className="stock-current-inline stock-help">Current stock: {formatQty(stock.qty)} {stock.unit_code}.{mode === 'counted' && ` At count start: ${formatQty(start.qty)} ${stock.unit_code}.`}</p>
              <fieldset className="stock-adjustment-modes">
                <legend className="mb-2 text-xs font-bold">How are you adjusting stock?</legend>
                {([{ value: 'counted', label: 'Counted qty' }, { value: 'delta', label: 'Change by (delta)' }] as const).map((option) => <label key={option.value}>
                  <input type="radio" name="adjustment-mode" value={option.value} checked={mode === option.value}
                    onChange={() => { setMode(option.value); setQuantity(''); setFields({}); setError('') }} />{option.label}
                </label>)}
              </fieldset>
              <div className="grid gap-4 sm:grid-cols-2">
                <Field label={`${mode === 'counted' ? 'Counted quantity' : 'Change by'} (${stock.unit_code})`} error={fields[quantityField]}>
                  <input name={quantityField} className={`${inputClass} tabular-nums`} type="text" inputMode={mode === 'delta' ? 'text' : stock.allows_fraction ? 'decimal' : 'numeric'}
                    value={quantity} required aria-invalid={Boolean(fields[quantityField])} aria-describedby="adjustment-quantity-help"
                    placeholder={mode === 'counted' ? 'e.g. 18' : 'e.g. -2'} onChange={(event) => { setQuantity(event.target.value); setFields({}); setError('') }} />
                </Field>
                <Field label="Reason (required)" error={fields.reason}>
                  <select name="reason" className={inputClass} value={reason} required aria-invalid={Boolean(fields.reason)} onChange={(event) => { setReason(event.target.value as Schemas['ReasonEnum'] | ''); setFields({}); setError('') }}>
                    <option value="">Choose a reason</option>
                    {Object.entries(ADJUSTMENT_REASONS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                  </select>
                </Field>
              </div>
              <p id="adjustment-quantity-help" className="stock-help -mt-2">{stock.allows_fraction ? 'Up to 3 decimal places.' : 'Whole numbers only.'} {mode === 'delta' ? 'Use a negative change to remove stock; a positive change is only for count corrections.' : 'Enter what you counted on the shelf, not the quantity to add or remove.'}</p>
              <Field label="Note (optional)" error={fields.note}>
                <textarea name="note" className={`${inputClass} stock-adjustment-note`} value={note} maxLength={200} aria-invalid={Boolean(fields.note)}
                  aria-describedby="adjustment-note-help" onChange={(event) => setNote(event.target.value)} />
              </Field>
              <p id="adjustment-note-help" className="stock-help -mt-2">{note.length}/200 characters</p>
            </div>
            <div className="stock-adjustment-review">
              <h3 className="text-[15px] font-extrabold">Review quantity</h3>
              <dl className="stock-adjustment-totals">
                <div><dt>Current stock</dt><dd>{formatQty(stock.qty)} {stock.unit_code}</dd></div>
                {mode === 'counted' && <div><dt>At count start</dt><dd>{formatQty(start.qty)} {stock.unit_code}</dd></div>}
                <div className="stock-adjustment-result"><dt>Stock after adjustment</dt><dd><output aria-live="polite">{preview === null ? '-' : `${formatQty(preview)} ${stock.unit_code}`}</output></dd></div>
              </dl>
              {mode === 'counted' && <p className="stock-help">Count started with {formatQty(start.qty)} {stock.unit_code}, read <time dateTime={new Date(start.readAt).toISOString()}>{formatDateTime(new Date(start.readAt).toISOString())}</time> (EAT). This starting balance stays fixed. Sales since then are preserved.</p>}
              <p className="stock-help">{mode === 'counted' ? 'Preview = current stock + counted qty - stock at count start.' : 'Preview = current stock + change.'} The server checks the final balance when saving.</p>
              {preview !== null && Number(preview) < 0 && <p className="text-xs font-semibold text-danger">This would make stock negative. Check the quantity; the server will refuse a negative balance.</p>}
              {fields.expected_qty && <Alert>{fields.expected_qty}</Alert>}
              {error && <Alert>{error}</Alert>}
              <p className="stock-help">{needsApproval ? 'A manager PIN is required to record this adjustment.' : 'You can record this adjustment without a manager PIN.'}</p>
              <button type="submit" className={`${primaryButtonClass} w-full`} disabled={busy}>
                {save.isPending ? 'Recording adjustment...' : needsApproval ? 'Continue to manager PIN' : 'Record adjustment'}
              </button>
            </div>
          </div>
        </fieldset>
      </form>
    </Card>
    {approval && needed && <ManagerApproval key={approval.problem.code} problem={approval.problem} needed={needed} lines={[]}
      adjustmentSpec={{ product: approval.body.product, counted_qty: approval.body.counted_qty, expected_qty: approval.body.expected_qty,
        delta: approval.body.delta, reason: approval.body.reason, note: approval.body.note }}
      name={`${stock.name} / ${stock.unit_code}`} progress="Approve this exact quantity, reason and note to record the adjustment."
      onApproved={(token) => record({ ...approval.body, approval: token })}
      onCancel={() => { if (!inFlight.current) setApproval(null) }} onInvalid={() => {}} />}
  </>
}

function RecentAdjustments() {
  const [offset, setOffset] = useState(0)
  const adjustments = useQuery(adjustmentsQuery(offset))
  return <div className="mt-7">
    <h2 className="mb-4 text-[17px] font-extrabold">Recent adjustments</h2>
    {adjustments.isError && <div className="mb-4"><Alert>{apiErrors(adjustments.error).message ?? 'Could not load adjustments.'} <button type="button" className="underline" onClick={() => void adjustments.refetch()}>Retry adjustments</button></Alert></div>}
    <Card className="overflow-hidden">
      <div className="overflow-x-auto" role="region" aria-label="Recent adjustments" tabIndex={0}>
        <table className="product-table adjustment-history w-full border-collapse text-left text-xs" role="table">
          <thead role="rowgroup"><tr role="row" className="bg-[#f8fafc] text-muted">
            {['When (EAT)', 'Product', 'Reason / note', 'Change', 'Before / after', 'Recorded by'].map((label) => <th role="columnheader" scope="col" key={label}>{label}</th>)}
          </tr></thead>
          <tbody role="rowgroup">
            {adjustments.isPending && <tr role="row"><td role="cell" colSpan={6} className="product-empty text-muted">Loading adjustments...</td></tr>}
            {adjustments.data?.results.length === 0 && <tr role="row"><td role="cell" colSpan={6} className="product-empty"><p className="font-bold">No adjustments yet</p><p className="mt-1 text-muted">Recorded adjustments will appear here with their reason and before / after quantities.</p></td></tr>}
            {adjustments.data?.results.map((adjustment) => <tr role="row" key={adjustment.id}>
              <td role="cell" data-label="When (EAT)" className="whitespace-nowrap tabular-nums"><time dateTime={adjustment.created_at}>{formatDateTime(adjustment.created_at)}</time></td>
              <td role="cell" className="product-name font-bold">{adjustment.product_name}<span className="mt-1 block font-normal text-muted">{adjustment.sku}</span></td>
              <td role="cell" data-label="Reason / note">{ADJUSTMENT_REASONS[adjustment.reason]}{adjustment.note && <span className="mt-1 block text-muted">{adjustment.note}</span>}</td>
              <td role="cell" data-label="Change" className="font-bold tabular-nums">{Number(adjustment.qty_delta) > 0 ? '+' : ''}{formatQty(adjustment.qty_delta)}</td>
              <td role="cell" data-label="Before / after" className="whitespace-nowrap tabular-nums">{formatQty(adjustment.qty_before)} to {formatQty(adjustment.qty_after)}</td>
              <td role="cell" data-label="Recorded by">{adjustment.username}{adjustment.approver_username && <span className="mt-1 block text-muted">Approved by {adjustment.approver_username}</span>}</td>
            </tr>)}
          </tbody>
        </table>
      </div>
      <Pagination count={adjustments.data?.count ?? 0} offset={offset} pending={adjustments.isFetching} onChange={setOffset} />
    </Card>
  </div>
}
