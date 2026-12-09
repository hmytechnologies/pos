import { queryOptions, useMutation, useQueryClient } from '@tanstack/react-query'
import { api, type Schemas } from '../../lib/api'
import { meQuery } from '../auth/api'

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
function useUserMutation<T, R>(fn: (input: T) => Promise<R>) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: fn,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['users'] }),
  })
}

export const useCreateUser = () =>
  useUserMutation(async (body: Schemas['UserCreate']) => (await api.post<User>('/users', body)).data)

export const useUpdateUser = (id: number) =>
  useUserMutation(async (body: Schemas['PatchedUserUpdate']) => (await api.patch<User>(`/users/${id}`, body)).data)

export const useSetActive = (id: number) =>
  useUserMutation(async (active: boolean) => (await api.post<User>(`/users/${id}/${active ? 'activate' : 'deactivate'}`)).data)

export const useResetPassword = (id: number) =>
  useUserMutation((body: Schemas['PasswordReset']) => api.post(`/users/${id}/reset-password`, body))

export function useResetPin() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (id: number) => api.post(`/users/${id}/reset-pin`),
    onSuccess: () => Promise.all([
      client.invalidateQueries({ queryKey: ['users'] }),
      client.invalidateQueries({ queryKey: meQuery.queryKey }),
      client.invalidateQueries({ queryKey: ['approvers'] }),
    ]),
  })
}
