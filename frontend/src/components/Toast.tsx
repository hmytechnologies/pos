import { createContext, useCallback, useContext, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { Icon } from './Icon'

type Tone = 'success' | 'error'
type Toast = { id: number; message: string; tone: Tone }
const ToastContext = createContext<((message: string, tone?: Tone) => void) | null>(null)

export function useToast() {
  const toast = useContext(ToastContext)
  if (!toast) throw new Error('useToast must be used inside ToastProvider')
  return toast
}

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toast, setToast] = useState<Toast | null>(null)
  const [dialog, setDialog] = useState<Element | null>(null)
  const nextId = useRef(0)
  const viewport = useRef<HTMLDivElement>(null)
  const show = useCallback((message: string, tone: Tone = 'success') => {
    setToast({ id: ++nextId.current, message, tone })
  }, [])
  const dismiss = useCallback(() => setToast(null), [])

  useEffect(() => {
    const updateDialog = () => setDialog(Array.from(document.querySelectorAll('dialog[open]')).at(-1) ?? null)
    const observer = new MutationObserver(updateDialog)
    observer.observe(document.body, { subtree: true, childList: true, attributes: true, attributeFilter: ['open'] })
    updateDialog()
    return () => observer.disconnect()
  }, [])

  useLayoutEffect(() => {
    const element = viewport.current
    if (toast) element?.showPopover?.()
    return () => element?.hidePopover?.()
  }, [toast, dialog])

  return <ToastContext.Provider value={show}>
    {children}
    {createPortal(
      <div ref={viewport} popover={'showPopover' in HTMLElement.prototype ? 'manual' : undefined} className="toast-viewport print:hidden">
        <div role={toast?.tone === 'success' ? 'status' : undefined} aria-live="polite" aria-atomic="true">
          {toast?.tone === 'success' && <ToastMessage key={toast.id} toast={toast} dismiss={dismiss} />}
        </div>
        <div role={toast?.tone === 'error' ? 'alert' : undefined} aria-live="assertive" aria-atomic="true">
          {toast?.tone === 'error' && <ToastMessage key={toast.id} toast={toast} dismiss={dismiss} />}
        </div>
      </div>,
      dialog ?? document.body,
    )}
  </ToastContext.Provider>
}

function ToastMessage({ toast, dismiss }: { toast: Toast; dismiss: () => void }) {
  const [hovered, setHovered] = useState(false)
  const [focused, setFocused] = useState(false)
  useEffect(() => {
    if (hovered || focused) return
    const timeout = window.setTimeout(dismiss, 4000)
    return () => window.clearTimeout(timeout)
  }, [hovered, focused, dismiss])

  return <div
    className={`toast-message flex items-center gap-3 rounded-control border py-1.5 pr-1.5 pl-3.5 text-xs font-semibold ${toast.tone === 'error'
      ? 'border-[#f3d3d3] bg-[#fff0f0] text-danger'
      : 'border-[#cfe9db] bg-success-soft text-success'}`}
    onMouseEnter={() => setHovered(true)} onMouseLeave={() => setHovered(false)}
    onFocus={() => setFocused(true)}
    onBlur={(event) => { if (!event.currentTarget.contains(event.relatedTarget)) setFocused(false) }}
  >
    <Icon name={toast.tone === 'error' ? 'close' : 'check'} className="size-4 shrink-0" />
    <span className="min-w-0 flex-1 [overflow-wrap:anywhere]">{toast.message}</span>
    <button type="button" aria-label="Dismiss notification" className="grid size-10 shrink-0 place-items-center rounded-control hover:bg-black/5" onClick={dismiss}>
      <Icon name="close" className="size-4" />
    </button>
  </div>
}
