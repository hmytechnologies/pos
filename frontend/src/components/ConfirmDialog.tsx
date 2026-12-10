import { useEffect, useRef, type ReactNode } from 'react'
import { buttonClass, primaryButtonClass } from './ui'
import '../features/sell/sell.css'

/** In-app replacement for window.confirm(), styled like the other POS dialogs. */
export function ConfirmDialog({ title, children, confirmLabel, onConfirm, onCancel }: {
  title: string
  children: ReactNode
  confirmLabel: string
  onConfirm: () => void
  onCancel: () => void
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const element = dialog.current
    element?.showModal()
    return () => element?.close()
  }, [])
  // stopPropagation: Escape must close only this dialog when it sits inside another one (checkout).
  return <dialog ref={dialog} className="checkout-dialog adjustment-dialog" aria-labelledby="confirm-title" onCancel={(event) => { event.preventDefault(); event.stopPropagation(); onCancel() }}>
    <div className="adjustment-form">
      <h2 id="confirm-title">{title}</h2>
      <p className="checkout-help">{children}</p>
      <div className="adjustment-actions">
        <button className={buttonClass} type="button" onClick={onCancel}>Cancel</button>
        <button className={primaryButtonClass} type="button" onClick={onConfirm}>{confirmLabel}</button>
      </div>
    </div>
  </dialog>
}
