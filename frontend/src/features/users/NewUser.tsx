import { useNavigate } from '@tanstack/react-router'
import { Card, PageHeading } from '../../components/ui'
import type { Schemas } from '../../lib/api'
import { useCreateUser } from './api'
import { UserForm } from './UserForm'

export function NewUser() {
  const create = useCreateUser()
  const navigate = useNavigate()
  return (
    <>
      <PageHeading title="Add user" subtitle="They can sign in as soon as you save." />
      <Card className="max-w-[960px] p-5 sm:p-6">
        <UserForm
          submitLabel="Create user"
          pending={create.isPending}
          error={create.error}
          onSubmit={(values) =>
            create.mutate(values as Schemas['UserCreate'], {
              onSuccess: (user) => navigate({ to: '/users/$userId', params: { userId: user.id } }),
            })
          }
        />
      </Card>
    </>
  )
}
