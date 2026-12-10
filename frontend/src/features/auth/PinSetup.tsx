import { useEffect, useRef, useState, type SubmitEvent } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { Alert, buttonClass, Field, inputClass, primaryButtonClass } from '../../components/ui'
import { api, apiErrors, type Schemas } from '../../lib/api'
import { meQuery } from './api'
import { useToast } from '../../components/Toast'
import '../sell/sell.css'

export function PinSetup({ onClose }: { onClose: () => void }) {
  const toast = useToast()
  const dialog = useRef<HTMLDialogElement>(null)
  const inFlight = useRef(false)
  const client = useQueryClient()
  const [pin, setPin] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [fields, setFields] = useState<Record<string, string>>({})
  const [saved, setSaved] = useState(false)

  useEffect(() => {
    const element = dialog.current
    element?.showModal()
    element?.querySelector<HTMLInputElement>('input')?.focus()
    return () => element?.close()
  }, [])

  async function submit(event: SubmitEvent) {
    event.preventDefault()
    if (inFlight.current) return
    const missing: Record<string, string> = {}
    if (!/^\d{4,6}$/.test(pin)) missing.pin = 'Enter a 4-6 digit PIN.'
    if (!password) missing.password = 'Enter your current password.'
    setFields(missing)
    if (Object.keys(missing).length) return
    inFlight.current = true
    setBusy(true)
    setError('')
    const body: Schemas['PinSet'] = { pin, password }
    setPin('')
    setPassword('')
    try {
      await api.post('/auth/pin', body)
      await Promise.all([client.invalidateQueries({ queryKey: meQuery.queryKey }), client.invalidateQueries({ queryKey: ['users'] }), client.invalidateQueries({ queryKey: ['approvers'] })])
      setSaved(true)
      toast('PIN saved')
    } catch (failure) {
      const errors = apiErrors(failure)
      setError(errors.message ?? 'Check your PIN and password.')
      setFields(errors.fields)
      dialog.current?.querySelector<HTMLInputElement>('input')?.focus()
    } finally {
      inFlight.current = false
      setBusy(false)
    }
  }

  return <dialog ref={dialog} className="checkout-dialog adjustment-dialog" aria-labelledby="pin-setup-title"
    onCancel={(event) => { event.preventDefault(); if (!inFlight.current) onClose() }}>
    <form className="adjustment-form" onSubmit={submit} noValidate>
      <div className="checkout-heading"><h2 id="pin-setup-title">Set my PIN</h2><button className={buttonClass} type="button" disabled={busy} onClick={onClose}>Close</button></div>
      {saved ? <Alert tone="success">Your PIN is set. You can now approve changes at the till.</Alert> : <>
        <p className="checkout-help">Use a 4-6 digit PIN to approve discounts and price changes. Confirm with your current password.</p>
        <Field label="New PIN" error={fields.pin}><input className={inputClass} type="password" inputMode="numeric" autoComplete="off"
          value={pin} minLength={4} maxLength={6} pattern="[0-9]{4,6}" required aria-invalid={Boolean(fields.pin)} disabled={busy} onChange={(event) => setPin(event.target.value)} /></Field>
        <Field label="Current password" error={fields.password}><input className={inputClass} type="password" autoComplete="current-password"
          value={password} required aria-invalid={Boolean(fields.password)} disabled={busy} onChange={(event) => setPassword(event.target.value)} /></Field>
        {error && <Alert>{error}</Alert>}
        <button type="submit" className={`${primaryButtonClass} adjustment-submit`} disabled={busy}>{busy ? 'Saving PIN...' : 'Save PIN'}</button>
      </>}
    </form>
  </dialog>
}
