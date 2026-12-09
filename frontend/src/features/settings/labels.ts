import type { Schemas } from '../../lib/api'
import type { TaxRate } from './api'

export const JURISDICTIONS: Record<Schemas['JurisdictionEnum'], string> = {
  ZNZ: 'Zanzibar',
  TZ_MAINLAND: 'Mainland',
}

export const CATEGORIES: Record<Schemas['TaxCategoryEnum'], string> = {
  standard: 'Standard',
  special: 'Special',
  zero_rated: 'Zero-rated',
  exempt: 'Exempt',
  non_vat: 'Non-VAT',
}

export function todayInEAT(now = new Date()): string {
  return new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Africa/Dar_es_Salaam',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).format(now)
}

export function rateStatus(rate: Pick<TaxRate, 'effective_from' | 'effective_to'>, today = todayInEAT()) {
  if (rate.effective_from > today) return 'Scheduled'
  if (rate.effective_to && rate.effective_to < today) return 'Ended'
  return 'Current'
}
