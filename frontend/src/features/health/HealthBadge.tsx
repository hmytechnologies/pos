type Props = { online: boolean | undefined }

/** The "Online" dot from the design's top bar. `undefined` means still checking. */
export function HealthBadge({ online }: Props) {
  const [label, tone] =
    online === undefined
      ? ['Checking…', 'text-muted']
      : online
        ? ['Online', 'text-success']
        : ['Offline', 'text-danger']
  return (
    <span role="status" className={`inline-flex items-center gap-[7px] text-[11px] font-semibold ${tone}`}>
      <span aria-hidden className="size-[7px] rounded-full bg-current" />
      {label}
    </span>
  )
}
