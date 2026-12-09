import axios, { isAxiosError } from 'axios'
import type { components } from './api-schema'

/** Response and request shapes generated from openapi.yaml (`bun run api:gen`). */
export type Schemas = components['schemas']

// Django's CSRF cookie and header names; axios sends the header on same-origin writes.
export const api = axios.create({
  baseURL: '/api',
  xsrfCookieName: 'csrftoken',
  xsrfHeaderName: 'X-CSRFToken',
})

/** Fires after every API response; each request resets the server's 30-minute idle clock (D2). */
export const apiActivity = new EventTarget()

api.interceptors.response.use(
  (response) => {
    apiActivity.dispatchEvent(new Event('response'))
    return response
  },
  (error) => {
    apiActivity.dispatchEvent(new Event('response'))
    if (isAxiosError(error) && error.response?.status === 401 && location.pathname !== '/login') {
      // A full reload drops every cached query, so the next person at the till sees nothing.
      location.assign(`/login?redirect=${encodeURIComponent(location.pathname + location.search)}`)
      return new Promise(() => {}) // stay pending while the page unloads
    }
    return Promise.reject(error)
  },
)

export type ApiErrors = { message?: string; fields: Record<string, string> }

/** DRF errors as one message plus per-field messages: `{detail}`, `{field: [msg]}`, `{non_field_errors}`. */
export function apiErrors(error: unknown): ApiErrors {
  if (!isAxiosError(error)) return { message: 'Something went wrong.', fields: {} }
  if (!error.response) return { message: "Can't reach the server. Check the connection and try again.", fields: {} }
  const data = error.response.data
  if (!data || typeof data !== 'object') return { message: `Request failed (${error.response.status}).`, fields: {} }
  const fields: Record<string, string> = {}
  let message: string | undefined
  function visit(value: unknown, path: string) {
    if (value && typeof value === 'object' && (!Array.isArray(value) || value.some((item) => item && typeof item === 'object'))) {
      for (const [key, nested] of Object.entries(value)) visit(nested, path ? `${path}.${key}` : key)
      return
    }
    const text = Array.isArray(value) ? value.join(' ') : String(value)
    if (path === 'detail' || path === 'non_field_errors') message = text
    else fields[path] = text
  }
  visit(data, '')
  return { message, fields }
}
