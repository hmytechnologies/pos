import { useEffect, useRef, useState, type RefObject } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { isAxiosError } from 'axios'
import { Icon } from '../../components/Icon'
import { Alert, buttonClass, primaryButtonClass } from '../../components/ui'
import { api, apiErrors, type Schemas } from '../../lib/api'
import { formatDateTime, formatTZS } from '../../lib/format'
import type { SessionUser } from '../auth/api'
import { can } from '../auth/permissions'
import { formatQty } from '../stock/format'
import { cartLines, type CartLine, type PriceTier } from './cart'
import { quoteQuery } from './api'
import { heldCartLines, heldCartsQuery, isEarlierEATDay } from './held'
import { readPendingCheckout } from './pendingCheckout'

export function HeldSales({ cart, saleDiscount, priceTier, user, session, blocked, holdRef, onBusy, onHeld, onResumed, onNotice, focusSearch }: {
  cart: CartLine[]
  saleDiscount: Schemas['DiscountIn'] | null
  priceTier: PriceTier
  user: SessionUser
  session: number
  blocked: boolean
  holdRef: RefObject<HTMLButtonElement | null>
  onBusy: (busy: boolean) => void
  onHeld: (held: Schemas['HeldCart']) => void
  onResumed: (cart: CartLine[], resumed: Schemas['ResumedCart']) => void
  onNotice: (message: string) => void
  focusSearch: () => void
}) {
  const client = useQueryClient()
  const [open, setOpen] = useState(false)
  const held = useQuery({ ...heldCartsQuery, enabled: open })
  const [busy, setBusy] = useState<'hold' | 'resume' | 'delete' | null>(null)
  const [error, setError] = useState('')
  const [confirmation, setConfirmation] = useState<'hold' | Schemas['HeldCart'] | null>(null)
  const [dropped, setDropped] = useState<Schemas['DroppedLine'][]>([])
  const inFlight = useRef(false)
  const toggle = useRef<HTMLButtonElement>(null)
  const dialog = useRef<HTMLDialogElement>(null)
  const carts = (held.data ?? []).filter((item) => item.user === user.id || can(user, 'resume_held'))
  const locked = busy !== null
  const unavailable = blocked || locked

  useEffect(() => {
    if (!confirmation) return
    const element = dialog.current
    const returnFocus = confirmation === 'hold' ? holdRef.current : toggle.current
    element?.showModal()
    element?.querySelector<HTMLButtonElement>('button')?.focus()
    return () => { element?.close(); returnFocus?.focus() }
  }, [confirmation, holdRef])

  function cancelConfirmation() {
    setConfirmation(null)
  }

  async function mutate(action: 'hold' | 'resume' | 'delete', item?: Schemas['HeldCart']) {
    if (inFlight.current || unavailable) return
    if (readPendingCheckout(session)) {
      setConfirmation(null)
      setError('Finish the pending checkout before holding or resuming a sale.')
      return
    }
    if (action === 'hold' && !cart.length) return
    if (action === 'resume' && cart.length) return
    inFlight.current = true
    setBusy(action)
    onBusy(true)
    setError('')
    setConfirmation(null)
    try {
      if (action === 'hold') {
        const saved = (await api.post<Schemas['HeldCart']>('/held-carts', {
          lines: cart.map(({ product, qty }) => ({ product, qty })), price_tier: priceTier,
        } satisfies Schemas['HoldRequest'])).data
        setDropped([])
        setOpen(true)
        onHeld(saved)
      } else if (action === 'delete') {
        await api.delete(`/held-carts/${item!.id}`)
        onNotice(`Held sale #${item!.id} deleted.`)
        toggle.current?.focus()
      } else {
        const resumed = (await api.post<Schemas['ResumedCart']>(`/held-carts/${item!.id}/resume`)).data
        const restored = heldCartLines(resumed.quote)
        client.setQueryData(quoteQuery(cartLines(restored), null, resumed.quote.price_tier).queryKey, resumed.quote)
        setDropped(resumed.dropped)
        setOpen(false)
        onResumed(restored, resumed)
      }
    } catch (failure) {
      const errors = apiErrors(failure)
      setError(errors.message ?? (Object.values(errors.fields).join(' ') || 'Could not update held sales. Try again.'))
      setOpen(true)
      if (isAxiosError(failure) && [404, 409].includes(failure.response?.status ?? 0)) void held.refetch()
      if (action === 'hold') focusSearch()
    } finally {
      inFlight.current = false
      setBusy(null)
      onBusy(false)
      void client.invalidateQueries({ queryKey: heldCartsQuery.queryKey })
    }
  }

  function holdSale() {
    if (!cart.length || unavailable) return
    if (saleDiscount || cart.some((line) => line.discount || line.price_override)) setConfirmation('hold')
    else void mutate('hold')
  }

  return <section className="held-sales" aria-label="Hold and resume sales" aria-busy={busy !== null}>
    <div className="held-toolbar">
      <button ref={holdRef} type="button" className={buttonClass} disabled={!cart.length || unavailable} onClick={holdSale}>
        {busy === 'hold' ? 'Holding sale...' : 'Hold sale (F8)'}
      </button>
      <button ref={toggle} type="button" className={`${buttonClass} held-toggle`} aria-expanded={open} aria-controls="held-list" disabled={locked}
        onClick={() => { setOpen(!open); if (!open) void held.refetch() }}>
        Held sales{held.isSuccess ? ` (${carts.length})` : ''}<Icon name="chevron" className="size-4" />
      </button>
      <p>Set a sale aside. Stock stays unchanged.</p>
    </div>
    {error && <Alert>{error}</Alert>}
    {dropped.length > 0 && <section className="held-dropped" aria-labelledby="held-dropped-title">
      <h2 id="held-dropped-title">Items not restored</h2>
      <ul>{dropped.map((line) => <li key={line.product}><strong>{line.name}</strong> ({line.sku}, quantity {formatQty(line.qty)}): {line.reason}</li>)}</ul>
    </section>}
    <div id="held-list" hidden={!open} className="held-list">
      <div className="held-list-heading"><div><h2>Held sales</h2><p>Held totals are a reference. Resuming uses current prices and tax rates.</p></div>
        <button type="button" className={buttonClass} disabled={held.isFetching || locked} onClick={() => void held.refetch()}>Refresh</button>
      </div>
      {held.isPending && <p role="status" className="held-empty">Loading held sales...</p>}
      {held.isError && <Alert>{apiErrors(held.error).message ?? 'Could not load held sales.'} <button type="button" className="underline" onClick={() => void held.refetch()}>Retry held sales</button></Alert>}
      {!held.isPending && !held.isError && carts.length === 0 && <div className="held-empty"><strong>No held sales</strong><p>Hold the current sale to serve another customer.</p></div>}
      {carts.length > 0 && <>
        {(blocked || cart.length > 0) && <p className="held-resume-help">{blocked ? 'Finish the pending checkout before resuming a held sale.' : 'Finish or hold the current sale before resuming another. Your current items will not be replaced.'}</p>}
        <table className="held-table">
          <caption className="sr-only">Held sales. Times are in East Africa Time (EAT). Totals were recorded when held.</caption>
          <thead><tr><th scope="col">Sale / held at (EAT)</th><th scope="col">Cashier</th><th scope="col">Items</th><th scope="col">Held total</th><th scope="col"><span className="sr-only">Actions</span></th></tr></thead>
          <tbody>{carts.map((item) => <tr key={item.id}>
            <td data-label="Sale / held at (EAT)"><strong>#{item.id}</strong><time dateTime={item.created_at}>{formatDateTime(item.created_at)} EAT</time>{isEarlierEATDay(item.created_at) && <span className="held-earlier">Earlier day</span>}</td>
            <td data-label="Cashier">{item.user_username}</td>
            <td data-label="Items">{item.item_count} {item.item_count === 1 ? 'item' : 'items'}<span className="held-tier">{item.price_tier === 'wholesale' ? 'Wholesale' : 'Retail'}</span></td>
            <td data-label="Held total" className="held-amount">{formatTZS(item.total)}</td>
            <td className="held-actions"><button type="button" className={buttonClass} disabled={unavailable || cart.length > 0} aria-label={`Resume held sale ${item.id}`} onClick={() => void mutate('resume', item)}>Resume</button>
              {can(user, 'approve') && isEarlierEATDay(item.created_at) && <button type="button" className={`${buttonClass} held-delete`} disabled={unavailable} aria-label={`Delete held sale ${item.id}`} onClick={() => setConfirmation(item)}>Delete</button>}
            </td>
          </tr>)}</tbody>
        </table>
      </>}
    </div>
    {confirmation && <dialog ref={dialog} className="checkout-dialog held-confirmation" aria-labelledby="held-confirm-title" aria-describedby="held-confirm-help" onCancel={(event) => { event.preventDefault(); cancelConfirmation() }}>
      <h2 id="held-confirm-title">{confirmation === 'hold' ? 'Hold without adjustments?' : `Delete held sale #${confirmation.id}?`}</h2>
      <p id="held-confirm-help">{confirmation === 'hold'
        ? 'Only products and quantities are saved. Discounts and price overrides are not held. Re-apply them after resuming.'
        : 'This held sale will be removed from the list. It cannot be resumed after deletion. Stock will not change.'}</p>
      <div className="held-confirm-actions"><button type="button" className={buttonClass} onClick={cancelConfirmation}>Cancel</button>
        <button type="button" className={primaryButtonClass} onClick={() => void (confirmation === 'hold' ? mutate('hold') : mutate('delete', confirmation))}>{confirmation === 'hold' ? 'Hold without adjustments' : 'Delete held sale'}</button></div>
    </dialog>}
  </section>
}
