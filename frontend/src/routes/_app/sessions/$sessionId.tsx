import { createFileRoute } from '@tanstack/react-router'
import { SessionDetail } from '../../../features/register/SessionDetail'

export const Route = createFileRoute('/_app/sessions/$sessionId')({
  params: {
    parse: ({ sessionId }) => {
      if (!/^[1-9]\d*$/.test(sessionId) || !Number.isSafeInteger(Number(sessionId))) throw new Error('Invalid register session.')
      return { sessionId: Number(sessionId) }
    },
    stringify: ({ sessionId }) => ({ sessionId: String(sessionId) }),
  },
  component: function SessionRoute() {
    const { sessionId } = Route.useParams()
    return <SessionDetail key={sessionId} id={sessionId} />
  },
})
