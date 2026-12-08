import type { Permission } from '../auth/permissions'
import { PERMISSIONS } from './labels'

type Props = {
  grants: Permission[]
  revokes: Permission[]
  onChange: (next: { grants: Permission[]; revokes: Permission[] }) => void
}

type Choice = 'role' | 'grant' | 'revoke'

/** Per-user overrides on top of the role: effective = role defaults + grants − revokes (resolved by the server). */
export function PermissionPicker({ grants, revokes, onChange }: Props) {
  const choiceOf = (code: Permission): Choice => (grants.includes(code) ? 'grant' : revokes.includes(code) ? 'revoke' : 'role')
  const set = (code: Permission, choice: Choice) =>
    onChange({
      grants: choice === 'grant' ? [...grants.filter((c) => c !== code), code] : grants.filter((c) => c !== code),
      revokes: choice === 'revoke' ? [...revokes.filter((c) => c !== code), code] : revokes.filter((c) => c !== code),
    })

  return (
    <fieldset className="min-w-0">
      <legend className="mb-1 text-[13px] font-extrabold">Permission overrides</legend>
      <p className="mb-3 text-xs leading-relaxed text-muted">Leave on "Role default" unless this person needs an exception.</p>
      <div className="grid gap-x-6 @min-[640px]/user-form:grid-cols-2">
        {PERMISSIONS.map(({ code, label }) => (
          <label key={code} className="flex min-h-11 min-w-0 items-center justify-between gap-3 border-b border-[#edf1f5] py-1.5 text-xs">
            {label}
            <select
              className="h-8 w-[126px] shrink-0 rounded-md border border-control-line bg-surface px-2 text-[11px] data-[overridden=true]:border-primary data-[overridden=true]:bg-accent data-[overridden=true]:text-accent-ink"
              data-overridden={choiceOf(code) !== 'role'}
              value={choiceOf(code)}
              onChange={(e) => set(code, e.target.value as Choice)}
            >
              <option value="role">Role default</option>
              <option value="grant">Always allow</option>
              <option value="revoke">Never allow</option>
            </select>
          </label>
        ))}
      </div>
    </fieldset>
  )
}
