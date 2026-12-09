import { useState, type SubmitEvent } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Alert, Card, Field, inputClass, primaryButtonClass } from '../../components/ui'
import { apiErrors } from '../../lib/api'
import { registersQuery, useOpenRegister } from './api'

export function OpenRegister({ cashier }: { cashier: string }) {
  const registers = useQuery(registersQuery)
  const open = useOpenRegister()
  const [register, setRegister] = useState('')
  const [float, setFloat] = useState('')
  const errors = open.isError ? apiErrors(open.error) : undefined
  const selected = register || String(registers.data?.find((till) => !till.in_use)?.id ?? '')
  const selectedAvailable = registers.data?.some((till) => String(till.id) === selected && !till.in_use)
  const available = registers.data?.some((till) => !till.in_use)

  function submit(event: SubmitEvent) {
    event.preventDefault()
    open.mutate({ register: Number(selected), opening_float: float })
  }

  return (
    <div className="register-page">
      <Card className="register-card">
        <div className="register-intro">
          <h1>Open register</h1>
          <p>Choose your till and enter the cash in the drawer before you start selling.</p>
          <p className="register-cashier">Cashier <strong>{cashier}</strong></p>
        </div>
        <form onSubmit={submit} className="register-form">
          {registers.isError && <Alert>{apiErrors(registers.error).message}</Alert>}
          {errors && <Alert>{errors.message ?? 'Could not open the register. Check the fields and try again.'}</Alert>}
          <Field label="Till" error={errors?.fields.register}>
            <select className={inputClass} value={selected} onChange={(event) => setRegister(event.target.value)} disabled={registers.isPending || open.isPending || !available} required aria-invalid={!!errors?.fields.register}>
              {!available && <option value="">{registers.isPending ? 'Loading tills...' : 'No available tills'}</option>}
              {registers.data?.map((till) => <option key={till.id} value={till.id} disabled={till.in_use}>{till.name}{till.in_use ? ' — In use' : ''}</option>)}
            </select>
          </Field>
          {registers.isSuccess && !available && <p className="text-xs text-warning">All tills are in use. Ask your manager for an available till.</p>}
          <Field label="Opening float (TZS)" error={errors?.fields.opening_float}>
            <input className={`${inputClass} tabular-nums`} inputMode="decimal" type="text" pattern="[0-9]{1,12}([.][0-9]{1,2})?" title="Enter a non-negative amount with up to two decimal places." placeholder="e.g. 50000" value={float} onChange={(event) => setFloat(event.target.value)} disabled={open.isPending} required aria-invalid={!!errors?.fields.opening_float} aria-describedby="float-help" />
          </Field>
          <p id="float-help" className="-mt-2 text-xs leading-relaxed text-muted">The starting cash used to give customers change.</p>
          <button type="submit" className={`${primaryButtonClass} w-full`} disabled={!selectedAvailable || open.isPending}>{open.isPending ? 'Opening register...' : 'Open register'}</button>
        </form>
      </Card>
    </div>
  )
}
