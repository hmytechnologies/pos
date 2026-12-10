import { useRef, useState, type SubmitEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useToast } from '../../components/Toast'
import { Alert, Card, Field, buttonClass, inputClass, primaryButtonClass } from '../../components/ui'
import { api, apiErrors, type Schemas } from '../../lib/api'
import { formatTZS } from '../../lib/format'
import { approvalProblem } from '../sell/approvals'
import { ManagerApproval } from '../sell/ManagerApproval'
import { sessionQuery, xReportQuery } from './api'
import { CashDrawer, Reconciliation } from './Report'
import '../sell/sell.css'
import './register.css'

export function CloseRegister({ session, onClosed }: { session: Schemas['RegisterSession']; onClosed: (detail: Schemas['RegisterSessionDetail']) => void }) {
  const client = useQueryClient()
  const report = useQuery(xReportQuery(session.id))
  const [count, setCount] = useState('')
  const [note, setNote] = useState('')
  const [review, setReview] = useState<{ count: string; report: Schemas['XReport'] } | null>(null)
  const [checking, setChecking] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')
  const [fields, setFields] = useState<Record<string, string>>({})
  const [approval, setApproval] = useState<{ problem: Schemas['ApprovalProblem']; body: Schemas['SessionClose'] } | null>(null)
  const inFlight = useRef(false)
  const countInput = useRef<HTMLInputElement>(null)
  const noteInput = useRef<HTMLTextAreaElement>(null)
  const toast = useToast()
  const close = useMutation({
    mutationFn: async (body: Schemas['SessionClose']) => (await api.post<Schemas['RegisterSessionDetail']>(`/register-sessions/${session.id}/close`, body)).data,
    retry: false,
    onSuccess: (detail) => {
      toast('Register closed')
      client.setQueryData(sessionQuery(session.id).queryKey, detail)
      onClosed(detail)
      void client.invalidateQueries({ queryKey: ['register-session'] })
      void client.invalidateQueries({ queryKey: ['registers'] })
      void client.invalidateQueries({ queryKey: ['sales'] })
    },
  })
  const checked = review?.count === count.trim() ? review.report : null
  const totals = checked ?? report.data
  const needsNote = Boolean(checked?.needs_note || fields.note)
  const busy = submitting || close.isPending || Boolean(approval)

  async function checkCount() {
    const countedCash = count.trim()
    if (!/^\d{1,12}(?:\.\d{1,2})?$/.test(countedCash)) {
      setFields((current) => ({ ...current, counted_cash: 'Enter a non-negative amount in TZS, with up to 2 decimal places.' }))
      return null
    }
    setChecking(true)
    setError('')
    setFields((current) => ({ ...current, counted_cash: '' }))
    try {
      const result = await client.fetchQuery(xReportQuery(session.id, countedCash))
      setReview({ count: countedCash, report: result })
      return result
    } catch (failure) {
      const errors = apiErrors(failure)
      setFields(errors.fields)
      setError(errors.message ?? 'Could not check the cash count. Try again.')
      return null
    } finally {
      setChecking(false)
    }
  }

  async function closeRegister(body: Schemas['SessionClose']) {
    setError('')
    setFields({})
    try {
      await close.mutateAsync(body)
    } catch (failure) {
      const problem = approvalProblem(failure)
      if (problem && problem.approvals.some((needed) => needed.action === 'register_variance')) {
        setApproval({ problem, body })
      } else {
        setApproval(null)
        const errors = apiErrors(failure)
        setFields(errors.fields)
        setError(errors.message ?? 'Could not close the register. Check the fields and try again.')
        if (errors.fields.note) noteInput.current?.focus()
      }
    }
  }

  async function submit(event: SubmitEvent) {
    event.preventDefault()
    if (inFlight.current || busy) return
    inFlight.current = true
    setSubmitting(true)
    try {
      const result = await checkCount()
      if (!result) { countInput.current?.focus(); return }
      const trimmedNote = note.trim()
      if ((result.needs_note && !trimmedNote) || trimmedNote.length > 500) {
        setFields({ note: trimmedNote ? 'Use at most 500 characters.' : 'Explain why the cash is over or short.' })
        noteInput.current?.focus()
        return
      }
      await closeRegister({ counted_cash: count.trim(), note: trimmedNote, approval: '' })
    } finally {
      inFlight.current = false
      setSubmitting(false)
    }
  }

  const needed = approval?.problem.approvals.find((item) => item.action === 'register_variance')
  return <>
    <div className="register-close-layout">
      <Card className="register-section"><h2>Cash expected in the drawer</h2>
        {report.isPending ? <p role="status" className="register-help">Loading cash totals...</p>
          : report.isError ? <Alert>{apiErrors(report.error).message ?? 'Could not load cash totals.'} <button className="underline" onClick={() => void report.refetch()}>Retry totals</button></Alert>
            : totals && <CashDrawer report={totals} />}
        <p className="register-help">Opening float + cash received - change given - cash voided. Count all the cash physically in the drawer.</p>
      </Card>
      <Card className="register-section"><h2>Count and close</h2>
        <form className="register-close-form" onSubmit={submit} noValidate>
          <Field label="Counted cash (TZS)" error={fields.counted_cash}>
            <input ref={countInput} className={`${inputClass} tabular-nums`} type="text" inputMode="decimal" pattern="[0-9]{1,12}([.][0-9]{1,2})?"
              placeholder="e.g. 159500" value={count} required disabled={busy}
              aria-invalid={Boolean(fields.counted_cash)} aria-describedby="count-help"
              onChange={(event) => { setCount(event.target.value); setFields({}); setError('') }} onBlur={() => { if (count.trim() && !busy) void checkCount() }} />
          </Field>
          <p id="count-help" className="register-help">{checking ? 'Checking the count...' : 'Leave the field to check the variance. A negative variance means the drawer is short.'}</p>
          {checked && checked.counted_cash !== null && checked.variance !== null && <Reconciliation expected={checked.expected_cash} counted={checked.counted_cash} variance={checked.variance} />}
          {needsNote && <>
            <p className="register-variance-notice">The cash difference is more than {formatTZS(checked?.variance_threshold ?? report.data?.variance_threshold ?? '')}. A note is required.{checked?.needs_approval ? ' A manager PIN will also be needed.' : ' You can accept this variance.'}</p>
            <Field label="Variance note (required)" error={fields.note}>
              <textarea ref={noteInput} className={`${inputClass} register-note`} value={note} maxLength={500} required disabled={busy}
                aria-invalid={Boolean(fields.note)} aria-describedby="note-help" onChange={(event) => setNote(event.target.value)} />
            </Field>
            <p id="note-help" className="register-help">{note.length}/500 characters. Explain why the cash is over or short.</p>
          </>}
          {error && <Alert>{error}</Alert>}
          <p className="register-help">Closing ends this session. Its totals become read-only, and you will need to open a register to sell again.</p>
          <button type="submit" className={primaryButtonClass} disabled={busy || !report.data}>
            {submitting || close.isPending ? 'Closing register...' : 'Close register'}
          </button>
        </form>
      </Card>
    </div>
    {approval && needed && <ManagerApproval key={approval.problem.code} problem={approval.problem} needed={needed} lines={[]}
      varianceSpec={{ session: session.id, counted_cash: approval.body.counted_cash, note: approval.body.note }}
      name={`${session.register_name} - cash variance`} progress="Approve this exact count and note, then close the register."
      onApproved={async (token) => { await closeRegister({ ...approval.body, approval: token }) }}
      onCancel={() => setApproval(null)} onInvalid={() => {}} />}
    {error && <p className="register-help mt-4">If the session is already closed, open its record from Sessions. No totals can be changed after closing.</p>}
    <div className="mt-4"><button type="button" className={buttonClass} disabled={busy || report.isFetching} onClick={() => { setReview(null); void report.refetch() }}>Refresh cash totals</button></div>
  </>
}
