import { createFileRoute } from '@tanstack/react-router'
import { EditUser } from '../../../features/users/EditUser'
import { userQuery } from '../../../features/users/api'

export const Route = createFileRoute('/_app/users/$userId')({
  params: { parse: ({ userId }) => ({ userId: Number(userId) }), stringify: ({ userId }) => ({ userId: String(userId) }) },
  loader: ({ context, params }) => context.queryClient.ensureQueryData(userQuery(params.userId)),
  component: function UserRoute() {
    const { userId } = Route.useParams()
    return <EditUser key={userId} id={userId} />
  },
})
