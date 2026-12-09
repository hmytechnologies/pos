import { useEffect, useRef, useState, type SubmitEvent } from 'react'
import { Alert, Field, buttonClass, inputClass } from '../../components/ui'
import { apiErrors, type Schemas } from '../../lib/api'
import { formatTZS } from '../../lib/format'
import { approvalProblem } from '../sell/approvals'
import { ManagerApproval } from '../sell/ManagerApproval'
import { useVoidSale } from './api'
import '../sell/sell.css'
import './sales.css'

export function VoidSale({ sale, needsApproval, onCancel, onComplete }: {
  sale: Schemas['Sale']; needsApproval: boolean; onCancel: () => void; onComplete: () => void
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const reasonInput = useRef<HTMLTextAreaElement>(null)
  const inFlight = useRef(false)
  const [reason, setReason] = useState('')
  const [submittedReason, setSubmittedReason] = useState('')
  const [error, setError] = useState('')
  const [fields, setFields] = useState<Record<string, string>>({})
  const [problem, setProblem] = useState<Schemas['ApprovalProblem'] | null>(null)
  const mutation = useVoidSale(sale.id)

  useEffect(() => {
    const element = dialog.current
    if (!problem) { element?.showModal(); reasonInput.current?.focus() }
    return () => element?.close()
  }, [problem])

  async function voidSale(confirmedReason: string, approval = '') {
    if (inFlight.current) return
    inFlight.current = true
    setError('')
    setFields({})
    try {
      await mutation.mutateAsync({ reason: confirmedReason, approval })
      onComplete()
    } catch (failure) {
      const approval = approvalProblem(failure)
      if (approval) {
        setSubmittedReason(confirmedReason)
        setProblem(approval)
      } else {
        setProblem(null)
        const errors = apiErrors(failure)
        setFields(errors.fields)
        setError(errors.message ?? 'Could not void this sale. Try again.')
      }
    } finally {
      inFlight.current = false
    }
  }

  function submit(event: SubmitEvent) {
    event.preventDefault()
    if (mutation.isPending || inFlight.current) return
    const trimmed = reason.trim()
    if (!trimmed || trimmed.length > 200) {
      setFields({ reason: trimmed ? 'Use at most 200 characters.' : 'Enter a reason for voiding this sale.' })
      reasonInput.current?.focus()
      return
    }
    void voidSale(trimmed)
  }

  const needed = problem?.approvals.find((approval) => approval.action === 'void_sale')
  if (problem && needed) return <ManagerApproval key={problem.code} problem={problem} needed={needed} lines={[]}
    voidSpec={{ sale: sale.id, reason: submittedReason }} name={sale.number} progress="Approve this reason to void the sale."
    onApproved={(token) => voidSale(submittedReason, token)}
    onCancel={() => { if (!inFlight.current) setProblem(null) }} onInvalid={() => {}} />

  return <dialog ref={dialog} className="checkout-dialog void-dialog" aria-labelledby="void-title" aria-describedby="void-description"
    onCancel={(event) => { event.preventDefault(); if (!inFlight.current) onCancel() }}>
    <form onSubmit={submit} className="void-form" noValidate>
      <div className="checkout-heading"><h2 id="void-title">Void sale</h2><button className={buttonClass} type="button" disabled={mutation.isPending} onClick={onCancel}>Cancel</button></div>
      <div className="void-context"><strong>{sale.number}</strong><span>{formatTZS(sale.total)}</span></div>
      <p id="void-description" className="text-xs leading-relaxed text-muted">This reverses the payments and restores stock. The sale stays in history as Voided. This cannot be undone.</p>
      <Field label="Reason (required)" error={fields.reason}>
        <textarea ref={reasonInput} className={`${inputClass} void-reason`} value={reason} maxLength={200} required disabled={mutation.isPending}
          aria-invalid={Boolean(fields.reason)} aria-describedby="void-reason-help" onChange={(event) => setReason(event.target.value)} />
      </Field>
      <p id="void-reason-help" className="text-xs text-muted">{reason.length}/200 characters. {needsApproval ? 'A manager PIN is required to approve this void.' : 'You can authorise this void.'}</p>
      {error && <Alert>{error}</Alert>}
      <div className="void-actions"><button type="submit" className={`${buttonClass} void-confirm`} disabled={mutation.isPending}>
        {mutation.isPending ? 'Voiding sale...' : needsApproval ? 'Continue to manager approval' : 'Void sale'}
      </button></div>
    </form>
  </dialog>
}
