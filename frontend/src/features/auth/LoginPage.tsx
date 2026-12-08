import { type FormEvent, useState } from 'react'
import { getRouteApi, useNavigate } from '@tanstack/react-router'
import { Icon } from '../../components/Icon'
import { Alert, Field, inputClass, primaryButtonClass } from '../../components/ui'
import { apiErrors } from '../../lib/api'
import { useQuery } from '@tanstack/react-query'
import { healthQuery } from '../health/api'
import { useLogin } from './api'
import { safeRedirect } from './permissions'

const route = getRouteApi('/login')

export function LoginPage() {
  const { redirect } = route.useSearch()
  const navigate = useNavigate()
  const login = useLogin()
  const [identifier, setIdentifier] = useState('')
  const [password, setPassword] = useState('')
  useQuery(healthQuery)
  const errors = login.error ? apiErrors(login.error) : undefined

  const submit = (e: FormEvent) => {
    e.preventDefault()
    login.mutate(
      { identifier: identifier.trim(), password },
      { onSuccess: () => navigate({ href: safeRedirect(redirect), replace: true }) },
    )
  }

  return (
    <main className="grid min-h-dvh place-items-center bg-canvas px-5 py-10">
      <div className="grid w-full max-w-[760px] overflow-hidden rounded-card border border-line bg-surface sm:grid-cols-[230px_minmax(0,1fr)]">
        <div className="flex items-center gap-3 bg-nav px-6 py-5 text-white sm:block sm:px-[26px] sm:py-10">
          <Icon name="store" className="size-[34px]" />
          <span className="text-lg font-extrabold tracking-[-0.4px] sm:mt-4 sm:block">Retail POS</span>
        </div>
        <form onSubmit={submit} className="grid gap-5 p-6 sm:px-10 sm:py-10" noValidate>
          <div className="mb-1">
            <h1 className="text-[23px] leading-[1.3] font-extrabold tracking-[-0.6px]">Sign in</h1>
            <p className="mt-1 text-xs text-muted">Use your username or phone number.</p>
          </div>
          {errors?.message && <Alert>{errors.message}</Alert>}
          <Field label="Username or phone" error={errors?.fields.identifier}>
            <input
              className={inputClass}
              value={identifier}
              onChange={(e) => setIdentifier(e.target.value)}
              autoComplete="username"
              autoFocus
              required
              aria-invalid={!!errors?.fields.identifier}
            />
          </Field>
          <Field label="Password" error={errors?.fields.password}>
            <input
              className={inputClass}
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              autoComplete="current-password"
              required
              aria-invalid={!!errors?.fields.password}
            />
          </Field>
          <button type="submit" className={`${primaryButtonClass} mt-1 min-h-11 w-full`} disabled={login.isPending || !identifier || !password}>
            {login.isPending ? 'Signing in…' : 'Sign in'}
          </button>
        </form>
      </div>
    </main>
  )
}
