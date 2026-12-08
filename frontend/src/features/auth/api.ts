import { queryOptions, useMutation, useQueryClient } from '@tanstack/react-query'
import { api, type Schemas } from '../../lib/api'

export type SessionUser = Schemas['SessionUser']

export const meQuery = queryOptions({
  queryKey: ['auth', 'me'],
  queryFn: async () => (await api.get<SessionUser>('/auth/me')).data,
  staleTime: Infinity, // never refetched in the background (D2); a reload or sign-in refreshes it
})

export function useLogin() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (body: Schemas['Login']) => {
      await api.get('/auth/csrf') // sets the csrftoken cookie the POST needs
      return (await api.post<SessionUser>('/auth/login', body)).data
    },
    onSuccess: (user) => queryClient.setQueryData(meQuery.queryKey, user),
  })
}

export function useLogout() {
  return useMutation({
    mutationFn: () => api.post('/auth/logout'),
    // Reload rather than navigate, so no cached data survives for the next user.
    onSettled: () => location.assign('/login'),
  })
}
