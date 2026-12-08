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
      <Card className="overflow-x-auto">
        <table className="w-full min-w-[640px] border-collapse text-left text-xs">
          <thead>
            <tr className="bg-[#f8fafc] text-[#5b6d7e] [&>th]:border-b [&>th]:border-line [&>th]:px-[13px] [&>th]:py-3 [&>th]:font-semibold">
              <th>User</th>
              <th>Role</th>
              <th>Last sign-in</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody>
            {users.isPending && (
              <tr>
                <td colSpan={4} className="px-[13px] py-6 text-muted">Loading users…</td>
              </tr>
            )}
            {users.data?.map((u) => (
              <tr key={u.id} className="border-b border-[#edf1f5] last:border-0 hover:bg-[#f8fbff] [&>td]:px-[13px] [&>td]:py-3">
                <td>
                  <Link to="/users/$userId" params={{ userId: u.id }} className="font-bold text-ink hover:text-primary">
                    {u.username}
                  </Link>
                  {u.phone && <span className="block text-[11px] text-muted">{u.phone}</span>}
                </td>
                <td>{roleLabel(u.role)}</td>
                <td className="text-muted">{u.last_login ? formatDateTime(u.last_login) : 'Never'}</td>
                <td>{u.is_active ? <Pill tone="success">Active</Pill> : <Pill tone="muted">Deactivated</Pill>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
    </>
  )
}
