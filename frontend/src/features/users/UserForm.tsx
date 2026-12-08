import { type FormEvent, useState } from 'react'
import { Alert, Field, inputClass, primaryButtonClass } from '../../components/ui'
import { apiErrors, type Schemas } from '../../lib/api'
import type { Permission } from '../auth/permissions'
import type { Role, User } from './api'
import { PermissionPicker } from './PermissionPicker'
import { ROLES } from './labels'

export type UserFormValues = Schemas['PatchedUserUpdate'] & { username?: string; password?: string }

type Props = {
  user?: User // absent when creating
  submitLabel: string
  pending: boolean
  error: unknown
  onSubmit: (values: UserFormValues) => void
}

/** Create needs username and password; edit changes role, phone, discount limit and overrides. */
export function UserForm({ user, submitLabel, pending, error, onSubmit }: Props) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [phone, setPhone] = useState(user?.phone ?? '')
  const [role, setRole] = useState<Role>(user?.role ?? 'cashier')
  const [discount, setDiscount] = useState(user?.discount_limit_pct ?? '0')
  const [perms, setPerms] = useState({
    grants: (user?.permission_grants ?? []) as Permission[],
    revokes: (user?.permission_revokes ?? []) as Permission[],
  })
  const errors = error ? apiErrors(error) : undefined

  const submit = (e: FormEvent) => {
    e.preventDefault()
    onSubmit({
      ...(user ? {} : { username: username.trim(), password }),
      phone: phone.trim() || null,
      role,
      discount_limit_pct: discount,
      permission_grants: perms.grants,
      permission_revokes: perms.revokes,
    })
  }

  return (
    <form onSubmit={submit} className="@container/user-form grid gap-5" noValidate>
      {errors?.message && <Alert>{errors.message}</Alert>}
      {!user && (
        <div className="grid gap-4 @min-[400px]/user-form:grid-cols-2">
          <Field label="Username" error={errors?.fields.username}>
            <input className={inputClass} value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="off" required aria-invalid={!!errors?.fields.username} />
          </Field>
          <Field label="Password" error={errors?.fields.password}>
            <input className={inputClass} type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="new-password" required aria-invalid={!!errors?.fields.password} />
          </Field>
        </div>
      )}
      <div className="grid items-end gap-4 @min-[400px]/user-form:grid-cols-2 @min-[640px]/user-form:grid-cols-[1.5fr_1fr_.8fr]">
        <div className="@min-[400px]/user-form:col-span-2 @min-[640px]/user-form:col-span-1">
          <Field label="Phone (optional, can be used to sign in)" error={errors?.fields.phone}>
            <input className={inputClass} type="tel" value={phone} onChange={(e) => setPhone(e.target.value)} aria-invalid={!!errors?.fields.phone} />
          </Field>
        </div>
        <Field label="Role" error={errors?.fields.role}>
          <select className={inputClass} value={role} onChange={(e) => setRole(e.target.value as Role)}>
            {ROLES.map((r) => (
              <option key={r.value} value={r.value}>
                {r.label}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Discount limit (%)" error={errors?.fields.discount_limit_pct}>
          {/* Kept as the string the API sends (D6); the server validates the range. */}
          <input className={inputClass} inputMode="decimal" value={discount} onChange={(e) => setDiscount(e.target.value)} aria-invalid={!!errors?.fields.discount_limit_pct} />
        </Field>
      </div>
      <PermissionPicker grants={perms.grants} revokes={perms.revokes} onChange={setPerms} />
      {(errors?.fields.permission_grants || errors?.fields.permission_revokes) && (
        <Alert>{errors.fields.permission_grants ?? errors.fields.permission_revokes}</Alert>
      )}
      <div className="flex justify-end border-t border-line pt-5">
        <button type="submit" className={`${primaryButtonClass} w-full sm:w-auto`} disabled={pending}>
          {pending ? 'Saving…' : submitLabel}
        </button>
      </div>
    </form>
  )
}
