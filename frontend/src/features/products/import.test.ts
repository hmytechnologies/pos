import { expect, it } from 'vitest'
import { importBody, importPage, sortImportErrors } from './import'

it('sorts errors by spreadsheet row then column without changing the response', () => {
  const errors = [
    { row: 7, column: 'unit', message: 'Unknown unit.' },
    { row: 3, column: 'sku', message: 'Duplicate SKU.' },
    { row: 3, column: '', message: 'Invalid row.' },
    { row: 3, column: 'retail_price', message: 'Enter a price.' },
  ]
  expect(sortImportErrors(errors).map((error) => [error.row, error.column])).toEqual([
    [3, ''], [3, 'retail_price'], [3, 'sku'], [7, 'unit'],
  ])
  expect(errors[0].row).toBe(7)
})

it('limits each page to the existing 50-row size, including a partial last page', () => {
  const rows = Array.from({ length: 5001 }, (_, index) => index)
  expect(importPage(rows, 0)).toEqual(rows.slice(0, 50))
  expect(importPage(rows, 4950)).toEqual(rows.slice(4950, 5000))
  expect(importPage(rows, 5000)).toEqual([5000])
  expect(importPage([], 0)).toEqual([])
  expect(rows).toHaveLength(5001)
})

it('preserves the File and explicitly sends either zero-price choice as multipart', () => {
  const file = new File(['sku,name'], 'products.csv', { type: 'text/csv' })
  for (const allowZero of [true, false]) {
    const body = importBody(file, allowZero)
    expect(body.get('file')).toBe(file)
    expect(body.get('confirm_zero_price')).toBe(String(allowZero))
  }
})
