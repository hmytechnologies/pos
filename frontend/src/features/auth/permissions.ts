import type { Schemas } from '../../lib/api'

export type Permission = Schemas['PermissionCodeEnum']

/** Screens hide what the server would refuse; the API still enforces every check. */
export function can(user: { permissions: string[] }, code: Permission): boolean {
  return user.permissions.includes(code)
}

/** Only same-site paths, so `?redirect=` can't send a signed-in user to another site. */
export function safeRedirect(target: string | undefined): string {
  return target?.startsWith('/') && !target.startsWith('//') && !target.startsWith('/\\') ? target : '/'
}
