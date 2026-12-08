import { useEffect, useReducer, useRef, useState, type SubmitEvent } from 'react'
import { useQuery } from '@tanstack/react-query'
import { isAxiosError } from 'axios'
import { Icon } from '../../components/Icon'
import { Alert, buttonClass, inputClass, primaryButtonClass } from '../../components/ui'
import { api, apiErrors, type Schemas } from '../../lib/api'
import { formatTZS } from '../../lib/format'
import { formatQty } from '../stock/format'
import { quoteQuery } from './api'
import { cartReducer, validQty, type SellProduct } from './cart'
import { Checkout } from './Checkout'
import { clearPendingCheckout, readPendingCheckout } from './pendingCheckout'

const taxLabels = { standard: 'Standard', special: 'Special', zero_rated: 'Zero-rated', exempt: 'Exempt', non_vat: 'Non-VAT' }

export function QuoteTotals({ quote, updating = false, canPay = false, onPay }: { quote?: Schemas['Quote']; updating?: boolean; canPay?: boolean; onPay?: () => void }) {
  return (
    <div className="sale-totals" aria-label="Sale totals" aria-busy={updating}>
      <p className="quote-state" role="status">{updating ? 'Updating totals...' : 'VAT is included in prices'}</p>
      <dl className="sale-breakdown">
        <div><dt>Subtotal</dt><dd>{quote ? formatTZS(quote.subtotal) : '—'}</dd></div>
        {quote?.vat.filter((group) => /[1-9]/.test(group.rate)).map((group) => <div key={group.tax_category}>
          <dt>{taxLabels[group.tax_category]} VAT ({formatQty(group.rate)}%)</dt><dd>{formatTZS(group.vat)}</dd>
        </div>)}
        <div><dt>VAT total <span className="text-muted">(included)</span></dt><dd>{quote ? formatTZS(quote.vat_total) : '—'}</dd></div>
      </dl>
      <div className="sale-total"><span>Total due</span><strong>{quote ? formatTZS(quote.total) : '—'}</strong></div>
      <button type="button" className={`${primaryButtonClass} pay-button`} disabled={!canPay} onClick={onPay}>Pay (F9)<Icon name="arrow" /></button>
    </div>
  )
}

export function PointOfSale({ session }: { session: Schemas['RegisterSession'] }) {
  const [cart, dispatch] = useReducer(cartReducer, [])
  const [recovery, setRecovery] = useState(() => readPendingCheckout(session.id))
  const [paying, setPaying] = useState(Boolean(recovery))
  const [search, setSearch] = useState('')
  const [results, setResults] = useState<SellProduct[]>([])
  const [resultTerm, setResultTerm] = useState('')
  const [message, setMessage] = useState('')
  const [searchError, setSearchError] = useState('')
  const [searching, setSearching] = useState(false)
  const [selected, setSelected] = useState<number>()
  const searchInput = useRef<HTMLInputElement>(null)
  const quantityInputs = useRef(new Map<number, HTMLInputElement>())
  const searchVersion = useRef(0)
  const valid = cart.every((line) => validQty(line.qty, line.snapshot.allows_fraction))
  const lines = recovery?.lines ?? cart.map(({ product, qty }) => ({ product, qty }))
  const quote = useQuery({ ...quoteQuery(lines), enabled: cart.length > 0 && valid && !recovery })
  const totals = cart.length ? quote.data : undefined
  const canPay = cart.length > 0 && valid && !searching && quote.isSuccess && !quote.isFetching && !quote.isPlaceholderData

  function focusSearch() {
    searchInput.current?.focus()
  }

  function closePayment() {
    setPaying(false)
    setRecovery(null)
    focusSearch()
  }

  function newSale() {
    clearPendingCheckout()
    dispatch({ type: 'clear' })
    setSelected(undefined)
    setResults([])
    setResultTerm('')
    setSearch('')
    setSearchError('')
    setMessage('New sale started.')
    closePayment()
  }

  function add(product: SellProduct) {
    const existing = cart.find((line) => line.product === product.id)
    if (existing && (!validQty(existing.qty, product.allows_fraction) || existing.qty.split('.')[0] === '999999999')) {
      setMessage(`Check the quantity for ${product.name} before adding more.`)
      focusSearch()
      return
    }
    dispatch({ type: 'add', product })
    setSelected(product.id)
    setMessage(`Added ${product.name}`)
    focusSearch()
  }

  async function lookup(event: SubmitEvent) {
    event.preventDefault()
    const code = search.trim()
    if (!code) return
    const version = ++searchVersion.current
    setSearching(true)
    setSearchError('')
    setMessage('')
    try {
      // Scanner Enter always tries the exact barcode; only non-numeric misses fall back to search.
      try {
        const product = (await api.get<SellProduct>('/products/by-barcode', { params: { code } })).data
        add(product)
        setSearch((current) => current.trim() === code ? '' : current)
        return
      } catch (error) {
        if (!isAxiosError(error) || error.response?.status !== 404) throw error
      }
      if (/^\d+$/.test(code)) {
        if (version === searchVersion.current) {
          setResults([])
          setMessage(`Not found: ${code}`)
          searchInput.current?.select()
        }
      } else {
        const matches = (await api.get<SellProduct[]>('/products/search', { params: { q: code, limit: 30 } })).data
        if (version === searchVersion.current) {
          setResults(matches)
          setResultTerm(code)
          setMessage(matches.length ? `${matches.length} products found.` : `No products found for "${code}".`)
        }
      }
    } catch (error) {
      if (version === searchVersion.current) setSearchError(apiErrors(error).message ?? 'Could not find products. Try again.')
    } finally {
      if (version === searchVersion.current) setSearching(false)
      focusSearch()
    }
  }

  useEffect(() => {
    if (!paying) searchInput.current?.focus()
  }, [paying])

  useEffect(() => {
    if (!recovery) clearPendingCheckout()
  }, [cart, recovery])

  useEffect(() => {
    function shortcut(event: KeyboardEvent) {
      if (event.altKey || event.ctrlKey || event.metaKey) return
      if (paying) return
      const target = event.target
      const typing = target instanceof HTMLElement && (target.matches('input, textarea, select') || target.isContentEditable)
      if (event.key === 'F2') {
        event.preventDefault()
        searchInput.current?.focus()
        searchInput.current?.select()
      } else if (event.key === 'F4') {
        event.preventDefault()
        const product = selected ?? cart.at(-1)?.product
        if (product !== undefined) {
          quantityInputs.current.get(product)?.focus()
          quantityInputs.current.get(product)?.select()
        }
      } else if (event.key === 'Delete' && !typing && selected !== undefined) {
        event.preventDefault()
        dispatch({ type: 'remove', product: selected })
        setSelected(undefined)
        searchInput.current?.focus()
      } else if (event.key === 'Escape') {
        searchVersion.current += 1
        setSearching(false)
        setResults([])
        setResultTerm('')
        setSearch('')
        setSearchError('')
        setMessage('')
        searchInput.current?.focus()
      } else if (event.key === 'F9') {
        event.preventDefault()
        if (!event.repeat && canPay) setPaying(true)
      }
    }
    window.addEventListener('keydown', shortcut)
    return () => window.removeEventListener('keydown', shortcut)
  }, [cart, selected, paying, canPay])

  return (
    <div className="sell-page">
      <div className="sell-heading">
        <div><h1>Point of sale</h1><p>{session.register_name} <span aria-hidden="true">/</span> {session.cashier_username}</p></div>
        <button className={buttonClass} type="button" disabled={!cart.length} onClick={newSale}>New sale</button>
      </div>
      <div className="pos-workspace">
        <section className="pos-catalog" aria-label="Find products">
          <form onSubmit={lookup} className="scan-form">
            <label htmlFor="scan-search" className="text-xs font-bold">Scan or search products</label>
            <div className="scan-controls">
              <div className="scan-input"><Icon name="search" /><input id="scan-search" ref={searchInput} type="text" autoComplete="off" className={inputClass} placeholder="Barcode, product name or SKU" value={search} onChange={(event) => setSearch(event.target.value)} aria-describedby="search-help" /></div>
              <button type="submit" className={buttonClass}>Search</button>
            </div>
            <p id="search-help" className="text-xs text-muted">Scan a barcode or type a name, then press Enter.</p>
          </form>
          <p className="scan-message" role="status" aria-live="polite" aria-atomic="true">{searching ? 'Finding products...' : message}</p>
          {searchError && <Alert>{searchError}</Alert>}
          {resultTerm ? <div className="results-heading"><h2>Search results</h2><span>{results.length} found</span></div> : null}
          {results.length > 0 ? <ul className="product-results" aria-label="Product results">
            {results.map((product) => <li key={product.id}>
              <button type="button" onClick={() => { add(product); setSearch('') }} className="sell-product">
                <strong className="sell-product-name">{product.name}</strong>
                <span className="sell-product-sku">{product.sku} / {product.unit_code}</span>
                <span className="sell-product-price">{formatTZS(product.retail_price)}</span>
                <span className="sell-product-stock">{formatQty(product.stock_qty)} {product.unit_code} in stock</span>
                <span className="sell-product-add"><Icon name="plus" className="size-4" /><span>Add to sale</span></span>
              </button>
            </li>)}
          </ul> : <div className="catalog-empty"><h2>{resultTerm ? 'No matching products' : 'Start with a scan'}</h2><p>{resultTerm ? 'Try another product name or SKU.' : 'Find a product to see its price and available stock. Added items appear in the current sale.'}</p></div>}
          <dl className="pos-shortcuts" aria-label="Keyboard shortcuts">
            {[['F2', 'Search'], ['F4', 'Quantity'], ['Delete', 'Remove selected'], ['F9', 'Pay'], ['Esc', 'Clear search']].map(([key, label]) => <div key={key}><dt><kbd>{key}</kbd></dt><dd>{label}</dd></div>)}
          </dl>
        </section>
        <section className="pos-receipt" aria-labelledby="current-sale-title">
          <div className="sale-heading"><h2 id="current-sale-title">Current sale</h2><span>{cart.length} {cart.length === 1 ? 'item' : 'items'}</span></div>
          <div className="cart-labels"><span>Item / quantity</span><span>Amount</span></div>
          <ul className="sale-lines" aria-label="Cart">
            {cart.length === 0 && <li className="cart-empty"><strong>Your cart is empty</strong><p>Scan or search to add the first item.</p></li>}
            {cart.map((line) => {
              const priced = totals?.lines.find((quoted) => quoted.product === line.product)
              const invalid = !validQty(line.qty, line.snapshot.allows_fraction)
              return <li key={line.product} className={`sale-line${selected === line.product ? ' selected' : ''}`}>
                <button type="button" className="cart-product" title={line.snapshot.sku} aria-pressed={selected === line.product} onClick={() => setSelected(line.product)}>
                  <strong>{line.snapshot.name}</strong>
                </button>
                <strong className="cart-amount">{priced ? formatTZS(priced.line_total) : '—'}</strong>
                <div className="cart-quantity">
                  <label><span className="sr-only">Quantity for {line.snapshot.name}</span><input ref={(input) => { if (input) quantityInputs.current.set(line.product, input); else quantityInputs.current.delete(line.product) }} className={inputClass} inputMode={line.snapshot.allows_fraction ? 'decimal' : 'numeric'} type="text" value={line.qty} onFocus={() => setSelected(line.product)} onChange={(event) => dispatch({ type: 'qty', product: line.product, qty: event.target.value })} onKeyDown={(event) => { if (event.key === 'Enter') { event.preventDefault(); focusSearch() } }} aria-invalid={invalid} aria-describedby={invalid ? `qty-error-${line.product}` : undefined} /></label>
                  <span>{line.snapshot.unit_code} at {formatTZS(priced?.unit_price ?? line.snapshot.retail_price)}</span>
                </div>
                <button type="button" className="cart-remove" aria-label={`Remove ${line.snapshot.name}`} onClick={() => { dispatch({ type: 'remove', product: line.product }); setSelected(undefined); focusSearch() }}><Icon name="close" className="size-4" /></button>
                {invalid && <p id={`qty-error-${line.product}`} className="quantity-error">{line.snapshot.allows_fraction ? 'Enter a positive quantity, up to 3 decimals.' : 'Enter a positive whole quantity.'}</p>}
              </li>
            })}
          </ul>
          {!valid && <Alert>Check quantities. Totals show the last valid quote.</Alert>}
          {quote.isError && cart.length > 0 && <Alert>{apiErrors(quote.error).message ?? 'Could not update totals. Try again.'} <button type="button" className="underline" onClick={() => void quote.refetch()} disabled={!valid}>Retry quote</button></Alert>}
          <QuoteTotals quote={totals} updating={cart.length > 0 && quote.isFetching} canPay={canPay} onPay={() => setPaying(true)} />
        </section>
      </div>
      {paying && <Checkout session={session.id} cart={cart} total={quote.data?.total ?? recovery?.expected_total ?? ''}
        refreshing={quote.isFetching} quoteReady={quote.isSuccess && !quote.isPlaceholderData} recovery={recovery} onCancel={closePayment} onNewSale={newSale}
        onComplete={() => { setResults([]); setResultTerm('') }} onRequote={() => quote.refetch()} />}
    </div>
  )
}
