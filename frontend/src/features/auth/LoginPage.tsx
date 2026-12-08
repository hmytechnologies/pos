import { type FormEvent, useState } from 'react'
import { getRouteApi, useNavigate } from '@tanstack/react-router'
import { Icon } from '../../components/Icon'
import { Alert, Field, inputClass, primaryButtonClass } from '../../components/ui'
import { apiErrors } from '../../lib/api'
import { useQuery } from '@tanstack/react-query'
import { healthQuery } from '../health/api'
import { HealthBadge } from '../health/HealthBadge'
import { useLogin } from './api'
import { safeRedirect } from './permissions'

const route = getRouteApi('/login')

export function LoginPage() {
  const { redirect } = route.useSearch()
  const navigate = useNavigate()
  const login = useLogin()
  const [identifier, setIdentifier] = useState('')
  const [password, setPassword] = useState('')
  const health = useQuery(healthQuery)
  const errors = login.error ? apiErrors(login.error) : undefined

  const submit = (e: FormEvent) => {
    e.preventDefault()
    login.mutate(
      { identifier: identifier.trim(), password },
      { onSuccess: () => navigate({ href: safeRedirect(redirect), replace: true }) },
    )
  }

  return (
    <main className="grid min-h-screen place-items-center bg-canvas p-6">
      <div className="w-full max-w-[380px]">
        <div className="mb-7 flex items-center gap-3 text-nav">
          <span className="grid size-11 place-items-center rounded-[10px] bg-nav text-white">
            <Icon name="store" className="size-6" />
          </span>
          <span className="text-[25px] font-extrabold tracking-[-0.9px]">
            duka<span className="text-[#77c3ed]">.</span>
          </span>
          <span className="ml-auto">
            <HealthBadge online={health.isPending ? undefined : health.isSuccess} />
          </span>
        </div>
        <form onSubmit={submit} className="grid gap-4 rounded-card border border-line bg-surface p-7" noValidate>
          <div>
            <h1 className="text-[22px] leading-[1.3] font-extrabold tracking-[-0.7px]">Sign in</h1>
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
            />
          </Field>
          <button type="submit" className={`${primaryButtonClass} mt-1 min-h-[53px] w-full`} disabled={login.isPending || !identifier || !password}>
            {login.isPending ? 'Signing in…' : 'Sign in'}
          </button>
        </form>
      </div>
    </main>
  )
}
