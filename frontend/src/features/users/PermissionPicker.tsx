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
    <fieldset className="grid gap-2">
      <legend className="mb-1 text-xs font-bold">Permission overrides</legend>
      <p className="mb-1 text-[11px] text-muted">Leave on "Role default" unless this person needs an exception.</p>
      {PERMISSIONS.map(({ code, label }) => (
        <label key={code} className="flex items-center justify-between gap-3 border-b border-[#edf1f5] py-1.5 text-xs last:border-0">
          {label}
          <select
            className="h-8 rounded-md border border-[#dce3ec] bg-surface px-2 text-xs"
            value={choiceOf(code)}
            onChange={(e) => set(code, e.target.value as Choice)}
          >
            <option value="role">Role default</option>
            <option value="grant">Always allow</option>
            <option value="revoke">Never allow</option>
          </select>
        </label>
      ))}
    </fieldset>
  )
}
