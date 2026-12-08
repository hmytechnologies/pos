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

export function formatTZS(amount: string): string {
  return `TZS ${new Intl.NumberFormat('en-US', { maximumFractionDigits: 0 }).format(Number(amount))}`
}
