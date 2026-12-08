import { useEffect, useState } from 'react'
import { apiActivity } from '../../lib/api'

export const IDLE_WARN_MS = 28 * 60_000
export const IDLE_LIMIT_MS = 30 * 60_000

/**
 * The server ends a session 30 minutes after its last request (D2). Count from the last API
 * response, warn at 28 minutes, and leave for the login page at 30 so no data stays on screen.
 * Local timers only: polling the API would keep the session alive forever.
 */
export function useIdleWarning(onExpire: () => void): { warning: boolean } {
  const [warning, setWarning] = useState(false)
  useEffect(() => {
    let warnTimer: ReturnType<typeof setTimeout>
    let expireTimer: ReturnType<typeof setTimeout>
    const restart = () => {
      clearTimeout(warnTimer)
      clearTimeout(expireTimer)
      setWarning(false)
      warnTimer = setTimeout(() => setWarning(true), IDLE_WARN_MS)
      expireTimer = setTimeout(onExpire, IDLE_LIMIT_MS)
    }
    restart()
    apiActivity.addEventListener('response', restart)
    return () => {
      clearTimeout(warnTimer)
      clearTimeout(expireTimer)
      apiActivity.removeEventListener('response', restart)
    }
  }, [onExpire])
  return { warning }
}
