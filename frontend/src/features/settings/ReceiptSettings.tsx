import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Alert, Card, Field, inputClass, primaryButtonClass } from '../../components/ui'
import { apiErrors, type Schemas } from '../../lib/api'
import { paymentMethodsQuery, settingsQuery, useUpdatePaymentMethod, useUpdateSettings } from './api'

export function ReceiptSettings() {
  const settings = useQuery(settingsQuery)
  const update = useUpdateSettings()
  if (settings.isPending) return <p className="text-xs text-muted">Loading receipt and till settings...</p>
  if (settings.isError) return <Alert>{apiErrors(settings.error).message}</Alert>
  return (
    <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1fr)_300px]">
      <div className="grid gap-4">
        {update.isSuccess && <Alert tone="success">Saved.</Alert>}
        <ReceiptForm key={JSON.stringify(settings.data)} settings={settings.data} update={update} />
      </div>
      <PaymentMethods />
    </div>
  )
}

function ReceiptForm({ settings, update }: {
  settings: Schemas['Setting']
  update: ReturnType<typeof useUpdateSettings>
}) {
  const [values, setValues] = useState({
    receipt_header: settings.receipt_header ?? '',
    receipt_footer: settings.receipt_footer ?? '',
    lipa_namba: settings.lipa_namba ?? '',
    cashier_discount_limit_pct: settings.cashier_discount_limit_pct ?? '',
    variance_threshold: settings.variance_threshold ?? '',
    allow_negative_stock: settings.allow_negative_stock ?? false,
  })
  const errors = update.error ? apiErrors(update.error) : undefined
  return (
    <form className="grid gap-5" noValidate onSubmit={(event) => {
      event.preventDefault()
      update.mutate(values)
    }}>
      {errors?.message && <Alert>{errors.message}</Alert>}
      <Card className="p-5 sm:p-6">
        <h2 className="text-[15px] font-extrabold">Receipt</h2>
        <p className="mt-1 mb-5 text-xs leading-relaxed text-muted">Text and payment details printed on your receipts.</p>
        <div className="grid gap-4">
          {(['receipt_header', 'receipt_footer'] as const).map((name) => (
            <Field key={name} label={name === 'receipt_header' ? 'Receipt header' : 'Receipt footer'} error={errors?.fields[name]}>
              <textarea className={`${inputClass} h-auto min-h-24 resize-y py-3`} rows={3} value={values[name]} onChange={(event) => setValues({ ...values, [name]: event.target.value })} aria-invalid={!!errors?.fields[name]} />
            </Field>
          ))}
          <Field label="Lipa Namba" error={errors?.fields.lipa_namba}>
            <input className={inputClass} value={values.lipa_namba} onChange={(event) => setValues({ ...values, lipa_namba: event.target.value })} aria-invalid={!!errors?.fields.lipa_namba} />
          </Field>
        </div>
      </Card>
      <Card className="@container/till p-5 sm:p-6">
        <h2 className="text-[15px] font-extrabold">Till controls</h2>
        <p className="mt-1 mb-5 text-xs leading-relaxed text-muted">Discount, cash variance and stock rules.</p>
        <div className="grid gap-4 @min-[400px]/till:grid-cols-2">
          <Field label="Cashier discount limit (%)" error={errors?.fields.cashier_discount_limit_pct}>
            <input className={inputClass} inputMode="decimal" value={values.cashier_discount_limit_pct} onChange={(event) => setValues({ ...values, cashier_discount_limit_pct: event.target.value })} aria-invalid={!!errors?.fields.cashier_discount_limit_pct} />
          </Field>
          <Field label="Variance threshold (TZS)" error={errors?.fields.variance_threshold}>
            <input className={inputClass} inputMode="decimal" value={values.variance_threshold} onChange={(event) => setValues({ ...values, variance_threshold: event.target.value })} aria-invalid={!!errors?.fields.variance_threshold} />
          </Field>
          <div className="@min-[400px]/till:col-span-2">
            <label className="flex min-h-11 items-center gap-2.5 text-xs font-bold">
              <input className="size-4 shrink-0" type="checkbox" checked={values.allow_negative_stock} onChange={(event) => setValues({ ...values, allow_negative_stock: event.target.checked })} aria-invalid={!!errors?.fields.allow_negative_stock} />
              Allow negative stock
            </label>
            {errors?.fields.allow_negative_stock && <p className="text-xs text-danger">{errors.fields.allow_negative_stock}</p>}
          </div>
        </div>
      </Card>
      <div className="flex justify-end">
        <button type="submit" className={`${primaryButtonClass} w-full sm:w-auto`} disabled={update.isPending}>{update.isPending ? 'Saving...' : 'Save changes'}</button>
      </div>
    </form>
  )
}

function PaymentMethods() {
  const methods = useQuery(paymentMethodsQuery)
  return (
    <Card className="p-5 sm:p-6">
      <h2 className="text-[15px] font-extrabold">Payment methods</h2>
      <p className="mt-1 mb-2 text-xs leading-relaxed text-muted">Changes apply immediately.</p>
      {methods.isPending && <p className="py-4 text-xs text-muted">Loading payment methods...</p>}
      {methods.isError && <Alert>{apiErrors(methods.error).message}</Alert>}
      {methods.data?.length === 0 && <p className="py-4 text-xs text-muted">No payment methods configured.</p>}
      {methods.data?.map((method) => <PaymentMethod key={method.id} method={method} />)}
    </Card>
  )
}

function PaymentMethod({ method }: { method: Schemas['PaymentMethod'] }) {
  const update = useUpdatePaymentMethod(method.id)
  const errors = update.error ? apiErrors(update.error) : undefined
  return (
    <div className="border-b border-line py-1 last:border-0">
      <label className="flex min-h-14 items-center justify-between gap-3 text-xs font-bold">
        {method.name}
        <input
          className="size-4 shrink-0"
          type="checkbox"
          checked={method.is_active ?? false}
          disabled={update.isPending}
          onChange={(event) => update.mutate(event.target.checked)}
          aria-invalid={!!update.error}
        />
      </label>
      {errors && <div className="pb-3"><Alert>{errors.message ?? Object.values(errors.fields).join(' ')}</Alert></div>}
    </div>
  )
}
