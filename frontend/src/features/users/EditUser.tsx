import { type FormEvent, useState } from 'react'
import { useSuspenseQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { ConfirmDialog } from '../../components/ConfirmDialog'
import { Icon } from '../../components/Icon'
import { Alert, Card, Field, PageHeading, Pill, buttonClass, inputClass } from '../../components/ui'
import { apiErrors } from '../../lib/api'
import { useResetPassword, useSetActive, useUpdateUser, userQuery } from './api'
import { UserForm } from './UserForm'
import { PERMISSIONS, roleLabel } from './labels'

export function EditUser({ id }: { id: number }) {
  const { data: user } = useSuspenseQuery(userQuery(id))
  const update = useUpdateUser(id)
  const setActive = useSetActive(id)
  const [confirming, setConfirming] = useState(false)

  return (
    <>
      <Link to="/users" aria-label="Back to users" className="mb-4 inline-flex items-center gap-2 rounded-sm text-xs text-muted hover:text-primary">
        <Icon name="arrow" className="size-3.5 rotate-180" />
        Users
      </Link>
      <PageHeading
        title={user.username}
        subtitle={`${roleLabel(user.role)}${user.phone ? ` · ${user.phone}` : ''}`}
        actions={user.is_active ? <Pill tone="success">Active</Pill> : <Pill tone="muted">Deactivated</Pill>}
      />
      <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1fr)_300px]">
        <Card className="p-5 sm:p-6">
          <h2 className="mb-5 text-[15px] font-extrabold">Role and permissions</h2>
          {/* key: reset the form to the saved values after each save */}
          <UserForm
            key={user.id + JSON.stringify(user)}
            user={user}
            submitLabel="Save changes"
            pending={update.isPending}
            error={update.error}
            onSubmit={(values) => update.mutate(values)}
          />
        </Card>

        <div className="grid gap-5">
          <Card className="p-5 sm:p-6">
            <h2 className="mb-4 text-[15px] font-extrabold">What they can do now</h2>
            <ul className="grid gap-2 text-xs">
              {PERMISSIONS.filter((p) => user.effective_permissions.includes(p.code)).map((p) => (
                <li key={p.code} className="flex items-center gap-2">
                  <Icon name="check" className="size-3.5 text-success" />
                  {p.label}
                </li>
              ))}
              {user.effective_permissions.length === 0 && <li className="text-muted">Nothing beyond selling.</li>}
            </ul>
          </Card>

          <ResetPassword id={id} />

          <Card className="p-5 sm:p-6">
            <h2 className="mb-1 text-[15px] font-extrabold">{user.is_active ? 'Deactivate' : 'Reactivate'}</h2>
            <p className="mb-4 text-xs leading-relaxed text-muted">
              {user.is_active ? 'They are signed out at once and cannot sign in again until reactivated.' : 'They can sign in again with their current password.'}
            </p>
            {setActive.error && <div className="mb-3"><Alert>{apiErrors(setActive.error).message}</Alert></div>}
            <button
              type="button"
              className={`${buttonClass} ${user.is_active ? 'text-danger' : ''}`}
              disabled={setActive.isPending}
              onClick={() => user.is_active ? setConfirming(true) : setActive.mutate(true)}
            >
              {user.is_active ? 'Deactivate user' : 'Reactivate user'}
            </button>
            {confirming && <ConfirmDialog title={`Deactivate ${user.username}?`} confirmLabel="Deactivate user"
              onCancel={() => setConfirming(false)} onConfirm={() => { setConfirming(false); setActive.mutate(false) }}>
              They are signed out at once and cannot sign in again until reactivated.
            </ConfirmDialog>}
          </Card>
        </div>
      </div>
    </>
  )
}

function ResetPassword({ id }: { id: number }) {
  const reset = useResetPassword(id)
  const [password, setPassword] = useState('')
  const errors = reset.error ? apiErrors(reset.error) : undefined
  const submit = (e: FormEvent) => {
    e.preventDefault()
    reset.mutate({ password }, { onSuccess: () => setPassword('') })
  }
  return (
    <Card className="p-5 sm:p-6">
      <h2 className="mb-1 text-[15px] font-extrabold">Reset password</h2>
      <p className="mb-4 text-xs leading-relaxed text-muted">The old password stops working immediately.</p>
      <form onSubmit={submit} className="grid gap-3" noValidate>
        {errors?.message && <Alert>{errors.message}</Alert>}
        <Field label="New password" error={errors?.fields.password}>
          <input className={inputClass} type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="new-password" aria-invalid={!!errors?.fields.password} />
        </Field>
        <button type="submit" className={buttonClass} disabled={reset.isPending || !password}>
          {reset.isPending ? 'Saving…' : 'Set new password'}
        </button>
      </form>
    </Card>
  )
}
