import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { ConfirmDialog } from '../../components/ConfirmDialog'
import { Alert, Card, Field, Pill, buttonClass, inputClass, primaryButtonClass } from '../../components/ui'
import { apiErrors, type Schemas } from '../../lib/api'
import { formatDate, parseDate } from '../../lib/format'
import {
  fiscalCodesQuery, profileQuery, taxRatesQuery, useCreateTaxRate, useDeleteTaxRate, useUpdateTaxRate,
  type Jurisdiction, type NewTaxRate, type TaxRate,
} from './api'
import { CATEGORIES, JURISDICTIONS, rateStatus } from './labels'

export function TaxSettings() {
  const profile = useQuery(profileQuery)
  if (profile.isPending) return <p className="text-xs text-muted">Loading tax settings...</p>
  if (profile.isError) return <Alert>{apiErrors(profile.error).message}</Alert>
  const jurisdiction = profile.data.jurisdiction ?? 'ZNZ'
  return <TaxTables key={jurisdiction} storeJurisdiction={jurisdiction} />
}

function TaxTables({ storeJurisdiction }: { storeJurisdiction: Jurisdiction }) {
  const [jurisdiction, setJurisdiction] = useState(storeJurisdiction)
  const [editing, setEditing] = useState<TaxRate | null>(null)
  const rates = useQuery(taxRatesQuery(jurisdiction))
  return (
    <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,1fr)_300px]">
      <Card className="min-w-0 overflow-hidden">
        <div className="p-5 sm:p-6">
          <h2 className="text-[15px] font-extrabold">Tax rates</h2>
          <p className="mt-1 text-xs leading-relaxed text-muted">Store jurisdiction: {JURISDICTIONS[storeJurisdiction]}. Viewing another table does not change your store.</p>
          <div className="mt-5 max-w-60">
            <Field label="View jurisdiction">
              <select className={inputClass} value={jurisdiction} onChange={(event) => {
                setJurisdiction(event.target.value as Jurisdiction)
                setEditing(null)
              }}>
                {Object.entries(JURISDICTIONS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
            </Field>
          </div>
        </div>
        {rates.isError && <div className="px-5 pb-5 sm:px-6"><Alert>{apiErrors(rates.error).message}</Alert></div>}
        <div className="overflow-x-auto" tabIndex={0} role="region" aria-label={`${JURISDICTIONS[jurisdiction]} tax rates`}>
          <table className="w-full border-collapse text-left text-xs md:min-w-[640px]">
            <thead className="hidden md:table-header-group">
              <tr className="bg-[#f8fafc] text-muted [&>th]:border-y [&>th]:border-line [&>th]:px-4 [&>th]:py-3 [&>th]:font-semibold">
                <th scope="col">Category</th><th scope="col">Rate %</th><th scope="col">Effective from</th><th scope="col">Effective to</th><th scope="col">Status</th><th scope="col"><span className="sr-only">Actions</span></th>
              </tr>
            </thead>
            <tbody className="block md:table-row-group">
              {rates.isPending && <tr><td colSpan={6} className="block px-5 py-8 text-muted md:table-cell">Loading tax rates...</td></tr>}
              {rates.data?.length === 0 && <tr><td colSpan={6} className="block px-5 py-8 text-muted md:table-cell">No tax rates found for {JURISDICTIONS[jurisdiction]}. Add a rate to configure this table.</td></tr>}
              {rates.data?.map((rate) => <RateRow key={rate.id} rate={rate} onEdit={setEditing} />)}
            </tbody>
          </table>
        </div>
      </Card>
      {editing
        ? <EditRate key={editing.id} rate={editing} onDone={() => setEditing(null)} />
        : <AddRate key={jurisdiction} jurisdiction={jurisdiction} />}
      <div className="xl:col-span-2"><FiscalCodes /></div>
    </div>
  )
}

function RateRow({ rate, onEdit }: { rate: TaxRate; onEdit: (rate: TaxRate) => void }) {
  const remove = useDeleteTaxRate(rate.id)
  const [confirming, setConfirming] = useState(false)
  const status = rateStatus(rate)
  const errors = remove.error ? apiErrors(remove.error) : undefined
  return (
    <tr className="grid grid-cols-2 gap-3 border-t border-line p-5 md:table-row md:border-t-0 md:border-b md:last:border-0 md:[&>td]:px-4 md:[&>td]:py-[18px]">
      <th scope="row" className="col-span-2 text-left font-bold md:px-4 md:py-[18px]">{CATEGORIES[rate.category]}</th>
      <td className="tabular-nums"><span className="mb-1 block text-[11px] text-muted md:hidden">Rate %</span>{Number(rate.rate)}%</td>
      <td className="tabular-nums"><span className="mb-1 block text-[11px] text-muted md:hidden">Effective from</span>{formatDate(rate.effective_from)}</td>
      <td className="tabular-nums"><span className="mb-1 block text-[11px] text-muted md:hidden">Effective to</span>{rate.effective_to ? formatDate(rate.effective_to) : <span aria-label="No end date">-</span>}</td>
      <td><span className="mb-1 block text-[11px] text-muted md:hidden">Status</span><Pill tone={status === 'Current' ? 'success' : status === 'Scheduled' ? 'warning' : 'muted'}>{status}</Pill></td>
      <td className="col-span-2">
        {status === 'Scheduled' && (
          <div className="flex flex-wrap gap-2">
            <button type="button" className={buttonClass} aria-label={`Edit ${CATEGORIES[rate.category]} rate effective ${formatDate(rate.effective_from)}`} onClick={() => onEdit(rate)}>Edit</button>
            <button type="button" className={`${buttonClass} text-danger`} aria-label={`Delete ${CATEGORIES[rate.category]} rate effective ${formatDate(rate.effective_from)}`} disabled={remove.isPending} onClick={() => setConfirming(true)}>{remove.isPending ? 'Deleting...' : 'Delete'}</button>
            {confirming && <ConfirmDialog title={`Delete the scheduled ${CATEGORIES[rate.category]} rate?`} confirmLabel="Delete rate"
              onCancel={() => setConfirming(false)} onConfirm={() => { setConfirming(false); remove.mutate() }}>
              The rate effective {formatDate(rate.effective_from)} will be removed.
            </ConfirmDialog>}
          </div>
        )}
        {errors && <div className="mt-2"><Alert>{errors.message ?? Object.values(errors.fields).join(' ')}</Alert></div>}
      </td>
    </tr>
  )
}

function AddRate({ jurisdiction }: { jurisdiction: Jurisdiction }) {
  const create = useCreateTaxRate()
  const [values, setValues] = useState<Omit<NewTaxRate, 'effective_from'>>({
    jurisdiction,
    category: 'standard',
    rate: '',
  })
  const [effectiveFrom, setEffectiveFrom] = useState('')
  const errors = create.error ? apiErrors(create.error) : undefined
  return (
    <Card className="p-5 sm:p-6">
      <h2 className="text-[15px] font-extrabold">Add rate</h2>
      <p className="mt-1 mb-5 text-xs leading-relaxed text-muted">A new rate closes the previous rate the day before it starts.</p>
      <form className="grid gap-4" noValidate onSubmit={(event) => {
        event.preventDefault()
        create.mutate({ ...values, effective_from: parseDate(effectiveFrom) ?? effectiveFrom }, {
          onSuccess: () => {
            setValues({ ...values, rate: '' })
            setEffectiveFrom('')
          },
        })
      }}>
        {errors?.message && <Alert>{errors.message}</Alert>}
        <Field label="Jurisdiction" error={errors?.fields.jurisdiction}>
          <select className={inputClass} value={values.jurisdiction} onChange={(event) => setValues({ ...values, jurisdiction: event.target.value as Jurisdiction })} aria-invalid={!!errors?.fields.jurisdiction}>
            {Object.entries(JURISDICTIONS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </Field>
        <Field label="Category" error={errors?.fields.category}>
          <select className={inputClass} value={values.category} onChange={(event) => setValues({ ...values, category: event.target.value as Schemas['TaxCategoryEnum'] })} aria-invalid={!!errors?.fields.category}>
            {Object.entries(CATEGORIES).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </Field>
        <Field label="Rate (%)" error={errors?.fields.rate}>
          <input className={inputClass} inputMode="decimal" value={values.rate} onChange={(event) => setValues({ ...values, rate: event.target.value })} required aria-invalid={!!errors?.fields.rate} />
        </Field>
        <Field label="Effective from (DD/MM/YYYY)" error={errors?.fields.effective_from}>
          <input className={inputClass} placeholder="DD/MM/YYYY" value={effectiveFrom} onChange={(event) => setEffectiveFrom(event.target.value)} required aria-invalid={!!errors?.fields.effective_from} />
        </Field>
        <button type="submit" className={primaryButtonClass} disabled={create.isPending}>{create.isPending ? 'Adding...' : 'Add rate'}</button>
      </form>
    </Card>
  )
}

function EditRate({ rate, onDone }: { rate: TaxRate; onDone: () => void }) {
  const update = useUpdateTaxRate(rate.id)
  const [value, setValue] = useState(rate.rate)
  const errors = update.error ? apiErrors(update.error) : undefined
  return (
    <Card className="p-5 sm:p-6">
      <h2 className="text-[15px] font-extrabold">Edit scheduled rate</h2>
      <p className="mt-1 mb-5 text-xs leading-relaxed text-muted">{JURISDICTIONS[rate.jurisdiction]} / {CATEGORIES[rate.category]}<br />Effective {formatDate(rate.effective_from)}. Only the rate can change.</p>
      <form className="grid gap-4" noValidate onSubmit={(event) => {
        event.preventDefault()
        update.mutate(value, { onSuccess: onDone })
      }}>
        {errors?.message && <Alert>{errors.message}</Alert>}
        <Field label="Rate (%)" error={errors?.fields.rate}>
          <input className={inputClass} autoFocus inputMode="decimal" value={value} onChange={(event) => setValue(event.target.value)} required aria-invalid={!!errors?.fields.rate} />
        </Field>
        <button type="submit" className={primaryButtonClass} disabled={update.isPending}>{update.isPending ? 'Saving...' : 'Save rate'}</button>
        <button type="button" className={buttonClass} onClick={onDone}>Cancel</button>
      </form>
    </Card>
  )
}

function FiscalCodes() {
  const codes = useQuery(fiscalCodesQuery)
  return (
    <Card className="overflow-hidden">
      <div className="p-5 sm:p-6">
        <h2 className="text-[15px] font-extrabold">Fiscal code mapping</h2>
        <p className="mt-1 text-xs leading-relaxed text-muted">Read-only codes for the fiscal authorities.</p>
      </div>
      {codes.isError && <div className="px-5 pb-5 sm:px-6"><Alert>{apiErrors(codes.error).message}</Alert></div>}
      <table className="w-full table-fixed border-collapse text-left text-xs">
        <thead>
          <tr className="bg-[#f8fafc] text-muted [&>th]:border-y [&>th]:border-line [&>th]:px-3 [&>th]:py-3 [&>th]:font-semibold sm:[&>th]:px-5">
            <th scope="col" className="w-[24%] sm:w-1/3">Authority</th><th scope="col" className="w-[31%] sm:w-1/3">Category</th><th scope="col">Code</th>
          </tr>
        </thead>
        <tbody>
          {codes.isPending && <tr><td colSpan={3} className="px-5 py-8 text-muted">Loading fiscal codes...</td></tr>}
          {codes.data?.length === 0 && <tr><td colSpan={3} className="px-5 py-8 text-muted">No fiscal codes configured.</td></tr>}
          {codes.data?.map((code) => (
            <tr key={`${code.authority}-${code.category}`} className="border-b border-[#edf1f5] last:border-0 [&>td]:px-3 [&>td]:py-4 [&>td]:[overflow-wrap:anywhere] sm:[&>td]:px-5">
              <td className="font-bold">{code.authority}</td><td>{CATEGORIES[code.category]}</td><td>{code.code}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </Card>
  )
}
