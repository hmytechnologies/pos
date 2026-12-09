import { buttonClass } from '../../components/ui'
import { PAGE_SIZE } from '../products/api'

export function Pagination({ count, offset, pending, onChange }: { count: number; offset: number; pending: boolean; onChange: (offset: number) => void }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line px-5 py-4 text-xs text-muted">
      <p aria-live="polite">{count === 0 ? '0 records' : `${offset + 1}-${Math.min(offset + PAGE_SIZE, count)} of ${count}`}</p>
      <div className="flex gap-2">
        <button type="button" className={buttonClass} disabled={pending || offset === 0} onClick={() => onChange(Math.max(0, offset - PAGE_SIZE))}>Previous</button>
        <button type="button" className={buttonClass} disabled={pending || offset + PAGE_SIZE >= count} onClick={() => onChange(offset + PAGE_SIZE)}>Next</button>
      </div>
    </div>
  )
}
