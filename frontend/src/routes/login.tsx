import { createFileRoute, redirect } from '@tanstack/react-router'
import { meQuery } from '../features/auth/api'
import { LoginPage } from '../features/auth/LoginPage'
import { safeRedirect } from '../features/auth/permissions'

export const Route = createFileRoute('/login')({
  validateSearch: (search: Record<string, unknown>) => ({
    redirect: typeof search.redirect === 'string' ? search.redirect : undefined,
  }),
  beforeLoad: async ({ context, search }) => {
    // Already signed in (e.g. back button after login): skip the form.
    const user = await context.queryClient.ensureQueryData(meQuery).catch(() => null)
    if (user) throw redirect({ href: safeRedirect(search.redirect) })
  },
  component: LoginPage,
})
