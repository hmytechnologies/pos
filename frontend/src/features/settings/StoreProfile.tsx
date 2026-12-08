import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Alert, Card, Field, inputClass, primaryButtonClass } from '../../components/ui'
import { apiErrors, type Schemas } from '../../lib/api'
import { profileQuery, useUpdateProfile, type Jurisdiction } from './api'
import { JURISDICTIONS } from './labels'

export function StoreProfile() {
  const profile = useQuery(profileQuery)
  const update = useUpdateProfile()
  if (profile.isPending) return <p className="text-xs text-muted">Loading store profile...</p>
  if (profile.isError) return <Alert>{apiErrors(profile.error).message}</Alert>
  return (
    <div className="grid gap-4">
      {update.isSuccess && <Alert tone="success">Saved.</Alert>}
      <ProfileForm key={JSON.stringify(profile.data)} profile={profile.data} update={update} />
    </div>
  )
}

function ProfileForm({ profile, update }: {
  profile: Schemas['StoreProfile']
  update: ReturnType<typeof useUpdateProfile>
}) {
  const [values, setValues] = useState({
    legal_name: profile.legal_name ?? '',
    trading_name: profile.trading_name ?? '',
    address: profile.address ?? '',
    phone: profile.phone ?? '',
    tin: profile.tin ?? '',
    vat_registered: profile.vat_registered ?? false,
    vrn: profile.vrn ?? '',
    zra_registration_number: profile.zra_registration_number ?? '',
    jurisdiction: profile.jurisdiction ?? 'ZNZ',
  })
  const errors = update.error ? apiErrors(update.error) : undefined

  return (
    <form
      className="grid items-start gap-5 lg:grid-cols-[minmax(0,1fr)_300px]"
      onSubmit={(event) => {
        event.preventDefault()
        update.mutate(values)
      }}
      noValidate
    >
      {errors?.message && <div className="lg:col-span-2"><Alert>{errors.message}</Alert></div>}
      <div className="grid gap-5">
        <Card className="p-5 sm:p-6">
          <h2 className="text-[15px] font-extrabold">Business details</h2>
          <p className="mt-1 mb-5 text-xs leading-relaxed text-muted">The identity and contact details used on store records.</p>
          <div className="@container/profile grid gap-4">
            <div className="grid gap-4 @min-[400px]/profile:grid-cols-2">
              {([
                { name: 'legal_name', label: 'Legal name', autoComplete: 'organization' },
                { name: 'trading_name', label: 'Trading name', autoComplete: 'off' },
              ] as const).map(({ name, label, autoComplete }) => (
                <Field key={name} label={label} error={errors?.fields[name]}>
                  <input className={inputClass} value={values[name]} autoComplete={autoComplete} onChange={(event) => setValues({ ...values, [name]: event.target.value })} aria-invalid={!!errors?.fields[name]} />
                </Field>
              ))}
            </div>
            <Field label="Address" error={errors?.fields.address}>
              <textarea className={`${inputClass} h-auto min-h-20 resize-y py-3`} rows={2} value={values.address} autoComplete="street-address" onChange={(event) => setValues({ ...values, address: event.target.value })} aria-invalid={!!errors?.fields.address} />
            </Field>
            <Field label="Phone" error={errors?.fields.phone}>
              <input className={inputClass} type="tel" value={values.phone} autoComplete="tel" onChange={(event) => setValues({ ...values, phone: event.target.value })} aria-invalid={!!errors?.fields.phone} />
            </Field>
          </div>
        </Card>
        <Card className="@container/registration p-5 sm:p-6">
          <h2 className="text-[15px] font-extrabold">Tax registration</h2>
          <p className="mt-1 mb-5 text-xs leading-relaxed text-muted">TIN is optional. If provided, enter exactly 9 digits.</p>
          <div className="grid gap-4">
            <div className="grid gap-4 @min-[400px]/registration:grid-cols-2">
              <Field label="TIN" error={errors?.fields.tin}>
                <input className={inputClass} inputMode="numeric" pattern="[0-9]{9}" value={values.tin} onChange={(event) => setValues({ ...values, tin: event.target.value })} aria-invalid={!!errors?.fields.tin} />
              </Field>
              <Field label="ZRA registration number" error={errors?.fields.zra_registration_number}>
                <input className={inputClass} value={values.zra_registration_number} onChange={(event) => setValues({ ...values, zra_registration_number: event.target.value })} aria-invalid={!!errors?.fields.zra_registration_number} />
              </Field>
            </div>
            <label className="flex min-h-11 items-center gap-2.5 text-xs font-bold">
              <input className="size-4 shrink-0" type="checkbox" checked={values.vat_registered} onChange={(event) => setValues({ ...values, vat_registered: event.target.checked })} aria-invalid={!!errors?.fields.vat_registered} />
              VAT registered
            </label>
            {errors?.fields.vat_registered && <p className="text-xs text-danger">{errors.fields.vat_registered}</p>}
            <Field label={values.vat_registered ? 'VRN (required)' : 'VRN'} error={errors?.fields.vrn}>
              <input className={inputClass} value={values.vrn} required={values.vat_registered} onChange={(event) => setValues({ ...values, vrn: event.target.value })} aria-invalid={!!errors?.fields.vrn} />
            </Field>
          </div>
        </Card>
      </div>
      <Card className="p-5 sm:p-6">
        <h2 className="text-[15px] font-extrabold">Jurisdiction</h2>
        <p className="mt-1 mb-5 text-xs leading-relaxed text-muted">Choose the tax table used by your store.</p>
        <Field label="Store jurisdiction" error={errors?.fields.jurisdiction}>
          <select className={inputClass} value={values.jurisdiction} onChange={(event) => setValues({ ...values, jurisdiction: event.target.value as Jurisdiction })} aria-invalid={!!errors?.fields.jurisdiction}>
            {Object.entries(JURISDICTIONS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </Field>
        <dl className="mt-6 border-t border-line pt-5 text-xs">
          <dt className="font-bold">Fiscal provider</dt>
          <dd className="mt-2 text-muted">{profile.fiscal_provider.label}</dd>
        </dl>
      </Card>
      <div className="flex justify-end lg:col-span-2">
        <button type="submit" className={`${primaryButtonClass} w-full sm:w-auto`} disabled={update.isPending}>{update.isPending ? 'Saving...' : 'Save changes'}</button>
      </div>
    </form>
  )
}
