import axios from 'axios'
import type { components } from './api-schema'

/** Response and request shapes generated from openapi.yaml (`bun run api:gen`). */
export type Schemas = components['schemas']

// Django's CSRF cookie and header names; axios sends the header on same-origin writes.
export const api = axios.create({
  baseURL: '/api',
  xsrfCookieName: 'csrftoken',
  xsrfHeaderName: 'X-CSRFToken',
})
