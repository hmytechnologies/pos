import { useEffect, useRef, useState, type SubmitEvent } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Alert, buttonClass, Field, inputClass, primaryButtonClass } from '../../components/ui'
import { api, apiErrors, type Schemas } from '../../lib/api'
import { formatDateTime, formatTZS } from '../../lib/format'
import { approvalPayload, approversQuery, retryAt } from './approvals'

export function ManagerApproval({ problem, needed, lines, saleDiscount, voidSpec, varianceSpec, adjustmentSpec, name, progress, onApproved, onCancel, onInvalid }: {
  problem: Schemas['ApprovalProblem']
  needed: Schemas['NeededApproval']
  lines: Schemas['CartLineIn'][]
  saleDiscount?: Schemas['DiscountIn'] | null
  voidSpec?: Schemas['VoidSpec']
  varianceSpec?: Schemas['VarianceSpec']
  adjustmentSpec?: Schemas['AdjustmentSpec']
  name: string
  progress: string
  onApproved: (token: string) => void | Promise<void>
  onCancel: () => void
  onInvalid: () => void
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const pinInput = useRef<HTMLInputElement>(null)
  const approvers = useQuery(approversQuery)
  const [approver, setApprover] = useState('')
  const [pin, setPin] = useState('')
  const [busy, setBusy] = useState(false)
  const inFlight = useRef(false)
  const invalidHandled = useRef(false)
  const [error, setError] = useState('')
  const [fields, setFields] = useState<Record<string, string>>({})
  const [locked, setLocked] = useState<Record<string, number>>({})
  const available = approvers.data?.filter((user) => user.actions.includes(needed.action)) ?? []
  const chosen = available.find((user) => String(user.id) === approver)
  const unlock = locked[approver]
  const isLocked = Boolean(unlock)
  const adjustment = needed.action === 'price_override' ? lines[needed.line!]?.price_override
    : needed.line === null ? saleDiscount : lines[needed.line]?.discount

  useEffect(() => {
    const element = dialog.current
    element?.showModal()
    return () => element?.close()
  }, [])

  useEffect(() => {
    if (problem.code === 'approval_invalid' && !invalidHandled.current) {
      invalidHandled.current = true
      onInvalid()
    }
  }, [problem.code, onInvalid])

  useEffect(() => {
    if (!isLocked) return
    const timer = window.setTimeout(() => setLocked((current) => {
      const next = { ...current }
      delete next[approver]
      return next
    }), Math.min(unlock - Date.now(), 2147483647))
    return () => window.clearTimeout(timer)
  }, [approver, unlock, isLocked])

  async function submit(event: SubmitEvent) {
    event.preventDefault()
    if (inFlight.current || isLocked || !chosen) return
    if (!/^\d{4,6}$/.test(pin)) {
      setFields({ pin: 'Enter a 4-6 digit PIN.' })
      pinInput.current?.focus()
      return
    }
    inFlight.current = true
    setBusy(true)
    setError('')
    setFields({})
    const enteredPin = pin
    setPin('')
    try {
      const payload = approvalPayload(needed, lines, saleDiscount, voidSpec, varianceSpec, adjustmentSpec)
      const response = await api.post<Schemas['Approval']>('/approvals', { ...payload, pin: enteredPin, approver: chosen.id })
      await onApproved(response.data.token)
    } catch (failure) {
      const errors = apiErrors(failure)
      setError(errors.message ?? 'Could not approve this change. Try again.')
      setFields(errors.fields)
      const until = retryAt(failure)
      if (until) setLocked((current) => ({ ...current, [approver]: until }))
      pinInput.current?.focus()
    } finally {
      inFlight.current = false
      setBusy(false)
    }
  }

  return <dialog ref={dialog} className="checkout-dialog adjustment-dialog" aria-labelledby="manager-approval-title"
    onCancel={(event) => { event.preventDefault(); if (!inFlight.current) onCancel() }}>
    <form onSubmit={submit} className="adjustment-form" noValidate>
      <div className="checkout-heading"><h2 id="manager-approval-title">Manager approval</h2><button className={buttonClass} type="button" disabled={busy} onClick={onCancel}>Cancel</button></div>
      <p className="approval-notice">{problem.detail}</p>
      <p className="checkout-help">{progress}</p>
      <div className="adjustment-context"><strong>{name}</strong><span>{needed.action === 'stock_adjust' ? adjustmentSpec?.counted_qty != null ? `Counted ${adjustmentSpec.counted_qty}; expected ${adjustmentSpec.expected_qty}` : `Change by ${adjustmentSpec?.delta}` : needed.action === 'register_variance' ? `Counted ${formatTZS(varianceSpec?.counted_cash ?? '')}` : needed.action === 'void_sale' ? 'Void sale' : needed.action === 'price_override'
        ? `Unit price ${formatTZS(lines[needed.line!]?.price_override?.unit_price ?? '')}`
        : adjustment && 'kind' in adjustment ? adjustment.kind === 'percent' ? `${adjustment.value}% discount` : `${formatTZS(adjustment.value)} discount` : ''}</span></div>
      {adjustment?.reason && <p className="approval-reason">Reason: {adjustment.reason}</p>}
      {voidSpec && <p className="approval-reason">Reason: {voidSpec.reason}</p>}
      {varianceSpec && <p className="approval-reason">Note: {varianceSpec.note}</p>}
      {adjustmentSpec && <p className="approval-reason">Reason: {adjustmentSpec.reason.replaceAll('_', ' ')}{adjustmentSpec.note ? `. ${adjustmentSpec.note}` : ''}</p>}
      {approvers.isError && <Alert>{apiErrors(approvers.error).message} <button type="button" className="underline" onClick={() => void approvers.refetch()}>Retry approvers</button></Alert>}
      <Field label="Approver" error={fields.approver}>
        <select className={inputClass} value={approver} required disabled={busy || approvers.isPending} aria-invalid={Boolean(fields.approver)}
          onChange={(event) => { setApprover(event.target.value); setPin(''); setError(''); setFields({}); pinInput.current?.focus() }}>
          <option value="">{approvers.isPending ? 'Loading approvers...' : 'Choose a manager'}</option>
          {available.map((user) => <option key={user.id} value={user.id}>{user.username}</option>)}
        </select>
      </Field>
      {approvers.isSuccess && !available.length && <Alert>No manager can approve this action. Ask an owner to check permissions and PIN setup.</Alert>}
      <Field label="Manager PIN" error={fields.pin}>
        <input ref={pinInput} className={`${inputClass} approval-pin`} type="password" inputMode="numeric" autoComplete="off"
          pattern="[0-9]{4,6}" minLength={4} maxLength={6} value={pin} required disabled={busy || isLocked}
          aria-invalid={Boolean(fields.pin || error)} onChange={(event) => setPin(event.target.value)} />
      </Field>
      <p className="checkout-help">Enter the manager's 4-6 digit PIN. It is used only for this approval.</p>
      {error && <Alert>{error}</Alert>}
      {unlock && <p role="status" className="approval-notice">PIN locked. Try again after {formatDateTime(new Date(unlock).toISOString())} (EAT).</p>}
      <button type="submit" className={`${primaryButtonClass} adjustment-submit`} disabled={busy || isLocked || !chosen}>{busy ? 'Approving...' : adjustmentSpec ? 'Approve adjustment' : varianceSpec ? 'Approve and close register' : voidSpec ? 'Approve void' : 'Approve change'}</button>
    </form>
  </dialog>
}
