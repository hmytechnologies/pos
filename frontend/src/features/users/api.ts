import { queryOptions, useMutation, useQueryClient } from '@tanstack/react-query'
import { api, type Schemas } from '../../lib/api'
import { meQuery } from '../auth/api'
import { useToast } from '../../components/Toast'

export type User = Schemas['User']
export type Role = Schemas['RoleEnum']

export const usersQuery = queryOptions({
  queryKey: ['users'],
  queryFn: async () => (await api.get<User[]>('/users')).data,
})

export const userQuery = (id: number) =>
  queryOptions({
    queryKey: ['users', id],
    queryFn: async () => (await api.get<User>(`/users/${id}`)).data,
  })

/** Every user mutation returns fresh data, so refetch the list and the detail afterwards. */
function useUserMutation<T, R>(fn: (input: T) => Promise<R>, message: string | ((input: T) => string)) {
  const queryClient = useQueryClient()
  const toast = useToast()
  return useMutation({
    mutationFn: fn,
    onSuccess: (_result, input) => {
      toast(typeof message === 'string' ? message : message(input))
      return queryClient.invalidateQueries({ queryKey: ['users'] })
    },
  })
}

export const useCreateUser = () =>
  useUserMutation(async (body: Schemas['UserCreate']) => (await api.post<User>('/users', body)).data, 'User created')

export const useUpdateUser = (id: number) =>
  useUserMutation(async (body: Schemas['PatchedUserUpdate']) => (await api.patch<User>(`/users/${id}`, body)).data, 'User saved')

export const useSetActive = (id: number) =>
  useUserMutation(async (active: boolean) => (await api.post<User>(`/users/${id}/${active ? 'activate' : 'deactivate'}`)).data, (active) => active ? 'User reactivated' : 'User deactivated')

export const useResetPassword = (id: number) =>
  useUserMutation((body: Schemas['PasswordReset']) => api.post(`/users/${id}/reset-password`, body), 'Password changed')

export function useResetPin() {
  const client = useQueryClient()
  const toast = useToast()
  return useMutation({
    mutationFn: (id: number) => api.post(`/users/${id}/reset-pin`),
    onSuccess: () => {
      toast('User PIN reset')
      return Promise.all([
        client.invalidateQueries({ queryKey: ['users'] }),
        client.invalidateQueries({ queryKey: meQuery.queryKey }),
        client.invalidateQueries({ queryKey: ['approvers'] }),
      ])
    },
  })
}
