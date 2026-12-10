import type { ComponentProps, ReactNode } from 'react'

// Shared controls styled after pos-design-reference/styles.css (.button, .pay-button, .search, .inventory-table).

export const buttonClass =
  'inline-flex min-h-10 items-center justify-center gap-2 rounded-control border border-line bg-surface px-3.5 py-2.5 text-xs font-bold whitespace-nowrap hover:border-[#bdcbd9] hover:bg-[#f8fafc] disabled:cursor-not-allowed disabled:opacity-60'

export const primaryButtonClass =
  'inline-flex min-h-10 items-center justify-center gap-2 rounded-control bg-primary px-4 py-2.5 text-[13px] font-extrabold text-white hover:bg-[#0668c4] disabled:cursor-not-allowed disabled:opacity-60'

export const inputClass =
  'h-11 w-full rounded-control border border-control-line bg-surface px-3 text-[13px] text-ink placeholder:text-muted focus:border-primary focus:outline-2 focus:outline-offset-2 focus:outline-primary aria-invalid:border-danger'

export function Field({ label, error, errorId, children }: { label: string; error?: string; errorId?: string; children: ReactNode }) {
  return (
    <label className="grid min-w-0 content-start gap-1.5">
      <span className="text-xs font-bold">{label}</span>
      {children}
      {error && <span id={errorId} className="text-xs text-danger">{error}</span>}
    </label>
  )
}

export function Alert({ children, tone = 'danger' }: { children: ReactNode; tone?: 'danger' | 'success' }) {
  const colors = tone === 'danger' ? 'border-[#f3d3d3] bg-[#fff0f0] text-danger' : 'border-[#cfe9db] bg-success-soft text-success'
  return (
    <p role={tone === 'danger' ? 'alert' : 'status'} className={`rounded-control border px-3.5 py-2.5 text-xs font-semibold ${colors}`}>
      {children}
    </p>
  )
}

export function Card(props: ComponentProps<'section'>) {
  return <section {...props} className={`rounded-card border border-line bg-surface ${props.className ?? ''}`} />
}

export function PageHeading({ title, subtitle, actions }: { title: string; subtitle?: string; actions?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-center justify-between gap-4">
      <div className="min-w-0">
        <h1 className="text-[25px] leading-[1.3] font-extrabold tracking-[-0.7px] [overflow-wrap:anywhere]">{title}</h1>
        {subtitle && <p className="mt-1.5 text-xs leading-relaxed text-muted [overflow-wrap:anywhere]">{subtitle}</p>}
      </div>
      {actions}
    </div>
  )
}

/** Status pill from the stock table (`In stock` / `Low stock`), always with text, never colour alone. */
export function Pill({ tone, children }: { tone: 'success' | 'muted' | 'warning'; children: ReactNode }) {
  const colors = { success: 'bg-success-soft text-success', warning: 'bg-warning-soft text-warning', muted: 'bg-secondary text-muted' }[tone]
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-md px-2 py-1 text-[11px] font-semibold ${colors}`}>
      <span aria-hidden className="size-1.5 rounded-full bg-current" />
      {children}
    </span>
  )
}
