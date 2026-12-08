import { createFileRoute, redirect } from '@tanstack/react-router'
import { isAxiosError } from 'axios'
import { meQuery } from '../features/auth/api'
import { AppShell } from '../features/shell/AppShell'

export const Route = createFileRoute('/_app')({
  // Every screen inside the shell needs a session; no session means the login page.
  beforeLoad: async ({ context, location }) => {
    try {
      return { user: await context.queryClient.ensureQueryData(meQuery) }
    } catch (error) {
      if (isAxiosError(error) && (error.response?.status === 401 || error.response?.status === 403)) {
        throw redirect({ to: '/login', search: { redirect: location.href } })
      }
      throw error
    }
  },
  component: AppShell,
})
