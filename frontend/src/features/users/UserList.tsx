import { useQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { Icon } from '../../components/Icon'
import { Alert, Card, PageHeading, Pill, primaryButtonClass } from '../../components/ui'
import { apiErrors } from '../../lib/api'
import { formatDateTime } from '../../lib/format'
import { usersQuery } from './api'
import { roleLabel } from './labels'

export function UserList() {
  const users = useQuery(usersQuery)
  return (
    <>
      <PageHeading
        title="Users"
        subtitle="Staff accounts, roles and what each person can do."
        actions={
          <Link to="/users/new" className={primaryButtonClass}>
            <Icon name="plus" className="size-4" />
            Add user
          </Link>
        }
      />
      {users.isError && <Alert>{apiErrors(users.error).message}</Alert>}
      <Card className="overflow-hidden">
        <div className="flex min-h-[50px] items-center justify-between gap-3 border-b border-line px-5 py-3 text-xs">
          <span className="font-bold">All users</span>
          {users.data && <span className="text-muted">{users.data.length} {users.data.length === 1 ? 'account' : 'accounts'}</span>}
        </div>
        <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="User accounts">
          <table className="w-full min-w-[600px] border-collapse text-left text-xs">
            <thead>
              <tr className="bg-[#f8fafc] text-muted [&>th]:border-b [&>th]:border-line [&>th]:px-5 [&>th]:py-3 [&>th]:font-semibold">
                <th scope="col">User</th>
                <th scope="col">Role</th>
                <th scope="col">Last sign-in</th>
                <th scope="col">Status</th>
              </tr>
            </thead>
            <tbody>
              {users.isPending && (
                <tr>
                  <td colSpan={4} className="px-5 py-8 text-muted">Loading users…</td>
                </tr>
              )}
              {users.data?.length === 0 && (
                <tr>
                  <td colSpan={4} className="px-5 py-8 text-muted">No users yet. Add a user to create a staff account.</td>
                </tr>
              )}
              {users.data?.map((u) => (
                <tr key={u.id} className="border-b border-[#edf1f5] last:border-0 hover:bg-[#f8fbff] [&>td]:px-5 [&>td]:py-[18px]">
                  <td className="max-w-[320px]">
                    <Link to="/users/$userId" params={{ userId: u.id }} className="inline-block rounded-sm font-bold text-ink underline-offset-4 [overflow-wrap:anywhere] hover:text-primary hover:underline">
                      {u.username}
                    </Link>
                    {u.phone && <span className="block text-[11px] text-muted">{u.phone}</span>}
                  </td>
                  <td>{roleLabel(u.role)}</td>
                  <td className="text-muted tabular-nums">{u.last_login ? formatDateTime(u.last_login) : 'Never'}</td>
                  <td>{u.is_active ? <Pill tone="success">Active</Pill> : <Pill tone="muted">Deactivated</Pill>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="border-t border-line px-5 py-3 text-[11px] text-muted sm:hidden">Scroll to see all account details.</p>
      </Card>
    </>
  )
}
