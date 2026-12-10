const dateTime = new Intl.DateTimeFormat('en-GB', {
  timeZone: 'Africa/Dar_es_Salaam',
  day: '2-digit',
  month: '2-digit',
  year: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
  hour12: false,
})

/** DD/MM/YYYY HH:mm in EAT, whatever the till's own clock zone is. */
export function formatDateTime(iso: string): string {
  return dateTime.format(new Date(iso)).replace(',', '')
}

export function formatDate(iso: string): string {
  const [year, month, day] = iso.split('-')
  return `${day}/${month}/${year}`
}

export function formatTZS(amount: string, fractionDigits = 0): string {
  return `TZS ${new Intl.NumberFormat('en-US', { minimumFractionDigits: fractionDigits, maximumFractionDigits: fractionDigits }).format(Number(amount))}`
}

/** DD/MM/YYYY typed by the user → YYYY-MM-DD for the API, or null when it is not a real date. */
export function parseDate(dmy: string): string | null {
  const match = /^(\d{1,2})\/(\d{1,2})\/(\d{4})$/.exec(dmy.trim())
  if (!match) return null
  const [, day, month, year] = match.map(Number)
  const date = new Date(Date.UTC(year, month - 1, day))
  if (date.getUTCMonth() !== month - 1 || date.getUTCDate() !== day) return null
  return date.toISOString().slice(0, 10)
}
