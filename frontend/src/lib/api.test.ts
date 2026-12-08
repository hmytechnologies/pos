import { AxiosError, AxiosHeaders } from 'axios'
import { describe, expect, it } from 'vitest'
import { apiErrors } from './api'

const httpError = (status: number, data: unknown) =>
  new AxiosError('x', 'ERR', undefined, undefined, {
    status,
    data,
    statusText: '',
    headers: {},
    config: { headers: new AxiosHeaders() },
  })

describe('apiErrors', () => {
  it('reads detail as a string or a list', () => {
    expect(apiErrors(httpError(403, { detail: 'No.' })).message).toBe('No.')
    expect(apiErrors(httpError(400, { detail: ['Last owner.'] })).message).toBe('Last owner.')
  })
  it('splits field errors from non-field errors', () => {
    expect(apiErrors(httpError(400, { username: ['Taken.'], non_field_errors: ['Bad.'] }))).toEqual({
      message: 'Bad.',
      fields: { username: 'Taken.' },
    })
  })
  it('explains a lost connection', () => {
    expect(apiErrors(new AxiosError('Network Error')).message).toMatch(/reach the server/)
  })
})
