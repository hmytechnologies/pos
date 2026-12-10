import { useEffect, useReducer, useRef, useState, type SubmitEvent } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { isAxiosError } from 'axios'
import { Icon } from '../../components/Icon'
import { Alert, buttonClass, inputClass, primaryButtonClass } from '../../components/ui'
import { api, apiErrors, type Schemas } from '../../lib/api'
import { formatTZS } from '../../lib/format'
import { formatQty } from '../stock/format'
import { CATALOG_LIMIT, catalogQuery, quoteQuery } from './api'
import { categoriesQuery } from '../products/api'
import { ProductImage } from '../products/ProductPhoto'
import { cartLines, cartReducer, quotedSnapshot, tierPrice, validQty, withoutApproval, type CartAction, type PriceTier, type SellProduct } from './cart'
import { Checkout } from './Checkout'
import { clearPendingCheckout, readPendingCheckout } from './pendingCheckout'
import { EMPTY_BUYER, type Buyer } from './buyer'
import { AdjustmentDialog, type AdjustmentTarget } from './AdjustmentDialog'
import { approvalProblem } from './approvals'
import { ManagerApproval } from './ManagerApproval'
import type { SessionUser } from '../auth/api'
import { HeldSales } from './HeldSales'
import { useToast } from '../../components/Toast'

const taxLabels = { standard: 'Standard', special: 'Special', zero_rated: 'Zero-rated', exempt: 'Exempt', non_vat: 'Non-VAT' }

export function QuoteTotals({ quote, updating = false, canPay = false, onPay }: { quote?: Schemas['Quote']; updating?: boolean; canPay?: boolean; onPay?: () => void }) {
  return (
    <div className="sale-totals" aria-label="Sale totals" aria-busy={updating}>
      <p className="quote-state" role="status">{updating ? 'Updating totals...' : 'VAT is included in prices'}</p>
      <dl className="sale-breakdown">
        <div><dt>Subtotal</dt><dd>{quote ? formatTZS(quote.subtotal) : '—'}</dd></div>
        {quote && /[1-9]/.test(quote.sale_discount) && <div><dt>Sale discount</dt><dd>{formatTZS(quote.sale_discount)}</dd></div>}
        {quote && /[1-9]/.test(quote.discount_total) && <div><dt>Discount total</dt><dd>{formatTZS(quote.discount_total)}</dd></div>}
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

export function PointOfSale({ session, user }: { session: Schemas['RegisterSession']; user: SessionUser }) {
  const toast = useToast()
  const client = useQueryClient()
  const [cart, dispatch] = useReducer(cartReducer, [])
  const [recovery, setRecovery] = useState(() => readPendingCheckout(session.id))
  const [priceTier, setPriceTier] = useState<PriceTier>(recovery?.price_tier ?? 'retail')
  const [tierNotice, setTierNotice] = useState('')
  const [checkoutBuyer, setCheckoutBuyer] = useState<Buyer>(EMPTY_BUYER)
  const [paying, setPaying] = useState(Boolean(recovery))
  const [search, setSearch] = useState('')
  const [category, setCategory] = useState('')
  const [resultTerm, setResultTerm] = useState('')
  const categories = useQuery({ ...categoriesQuery, retry: false })
  const catalog = useQuery(catalogQuery(resultTerm, category))
  const results = catalog.data ?? []
  const [message, setMessage] = useState('')
  const [searchError, setSearchError] = useState('')
  const [searching, setSearching] = useState(false)
  const [selected, setSelected] = useState<number>()
  const [saleDiscount, setSaleDiscount] = useState<Schemas['DiscountIn'] | null>(null)
  const [adjusting, setAdjusting] = useState<AdjustmentTarget | null>(null)
  const [dismissedError, setDismissedError] = useState<unknown>(null)
  const [checkoutProblem, setCheckoutProblem] = useState<Schemas['ApprovalProblem'] | null>(null)
  const [heldBusy, setHeldBusy] = useState(false)
  const holdButton = useRef<HTMLButtonElement>(null)
  const tierControl = useRef<HTMLFieldSetElement>(null)
  const searchInput = useRef<HTMLInputElement>(null)
  const quantityInputs = useRef(new Map<number, HTMLInputElement>())
  const searchVersion = useRef(0)
  const valid = cart.every((line) => validQty(line.qty, line.snapshot.allows_fraction))
  const lines = recovery?.lines ?? cartLines(cart)
  const activeSaleDiscount = recovery?.sale_discount ?? saleDiscount
  const quote = useQuery({ ...quoteQuery(lines, activeSaleDiscount, priceTier), enabled: cart.length > 0 && valid && !recovery })
  const problem = checkoutProblem ?? (quote.isError ? approvalProblem(quote.error) : null)
  const problemSource = checkoutProblem ?? quote.error
  const needed = problem?.approvals[0]
  const quoteErrors = quote.isError && !problem ? apiErrors(quote.error) : null
  const badField = Object.keys(quoteErrors?.fields ?? {}).find((key) => /^(lines\.\d+\.(discount|price_override)|sale_discount)/.test(key))
  const badLine = badField?.match(/^lines\.(\d+)\.(discount|price_override)/)
  const automaticTarget: AdjustmentTarget | null = badField && dismissedError !== quote.error
    ? badLine ? { product: lines[Number(badLine[1])]?.product, tab: badLine[2] as AdjustmentTarget['tab'] } : { product: null, tab: 'discount' } : null
  const target = adjusting ?? automaticTarget
  const targetIndex = target ? lines.findIndex((line) => line.product === target.product) : -1
  const errorPrefix = target?.product === null ? 'sale_discount' : `lines.${targetIndex}`
  const adjustmentErrors = Object.fromEntries(Object.entries(quoteErrors?.fields ?? {}).filter(([key]) => key === errorPrefix || key.startsWith(`${errorPrefix}.`))
    .map(([key, value]) => [target?.product === null ? `discount${key.slice(errorPrefix.length)}` : key.slice(errorPrefix.length + 1), value]))
  const totals = cart.length && quote.data?.price_tier === priceTier ? quote.data : undefined
  const canPay = cart.length > 0 && valid && !searching && !heldBusy && quote.isSuccess && !quote.isFetching && !quote.isPlaceholderData

  function changeCart(action: CartAction) {
    dispatch(action)
    if (action.type !== 'approve') {
      setSaleDiscount((current) => current ? withoutApproval(current) : null)
      setCheckoutProblem(null)
      setDismissedError(null)
    }
  }

  function changeTier(tier: PriceTier) {
    if (tier === priceTier) return
    setPriceTier(tier)
    changeCart({ type: 'tier' })
    setTierNotice(`${tier === 'wholesale' ? 'Wholesale' : 'Retail'} pricing selected. Item prices and discount limits will be rechecked.`)
  }

  function cancelApproval() {
    if (needed?.line === null) setSaleDiscount((current) => current ? withoutApproval(current) : null)
    else if (needed) dispatch({ type: 'approve', product: lines[needed.line].product,
      field: needed.action === 'price_override' ? 'price_override' : 'discount', token: '' })
    setDismissedError(problemSource)
    setCheckoutProblem(null)
  }

  function focusSearch() {
    searchInput.current?.focus()
  }

  function closePayment() {
    setPaying(false)
    setRecovery(null)
    focusSearch()
  }

  function newSale() {
    setCheckoutBuyer(EMPTY_BUYER)
    clearPendingCheckout()
    changeCart({ type: 'clear' })
    setSaleDiscount(null)
    setPriceTier('retail')
    setTierNotice('Retail pricing selected. New sale started.')
    setSelected(undefined)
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
    changeCart({ type: 'add', product })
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
          setMessage(`Not found: ${code}`)
          searchInput.current?.select()
        }
      } else {
        const matches = await client.fetchQuery(catalogQuery(code, category))
        if (version === searchVersion.current) {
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
    const timeout = window.setTimeout(() => setResultTerm(search.trim()), 250)
    return () => window.clearTimeout(timeout)
  }, [search])

  useEffect(() => {
    if (!paying && !heldBusy) searchInput.current?.focus()
  }, [paying, heldBusy])

  useEffect(() => {
    if (!recovery) clearPendingCheckout()
  }, [cart, recovery])

  useEffect(() => {
    function shortcut(event: KeyboardEvent) {
      if (event.altKey || event.ctrlKey || event.metaKey) return
      if (paying || heldBusy || document.querySelector('dialog[open]')) return
      const eventTarget = event.target
      const typing = eventTarget instanceof HTMLElement && (eventTarget.matches('input, textarea, select') || eventTarget.isContentEditable)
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
        changeCart({ type: 'remove', product: selected })
        setSelected(undefined)
        searchInput.current?.focus()
      } else if (event.key === 'Escape') {
        searchVersion.current += 1
        setSearching(false)
        setResultTerm('')
        setSearch('')
        setSearchError('')
        setMessage('')
        searchInput.current?.focus()
      } else if (event.key === 'F6') {
        event.preventDefault()
        if (!event.repeat) tierControl.current?.querySelector<HTMLInputElement>('input:not(:checked)')?.click()
      } else if (event.key === 'F8') {
        event.preventDefault()
        if (!event.repeat) holdButton.current?.click()
      } else if (event.key === 'F9') {
        event.preventDefault()
        if (!event.repeat && canPay) setPaying(true)
      }
    }
    window.addEventListener('keydown', shortcut)
    return () => window.removeEventListener('keydown', shortcut)
  }, [cart, selected, paying, heldBusy, canPay])

  return (
    <div className="sell-page">
      <div className="sell-heading">
        <div><h1>Point of sale</h1><p>{session.register_name} <span aria-hidden="true">/</span> {session.cashier_username}</p></div>
        <div className="flex flex-wrap gap-2" inert={heldBusy}>
          <Link className={buttonClass} to="/register/x-report">X-report</Link>
          <Link className={buttonClass} to="/register/close">Close register</Link>
          <button className={buttonClass} type="button" disabled={!cart.length && priceTier === 'retail'} onClick={newSale}>New sale</button>
        </div>
      </div>
      <HeldSales cart={cart} saleDiscount={saleDiscount} priceTier={priceTier} user={user} session={session.id}
        blocked={paying || Boolean(recovery) || searching || !valid} holdRef={holdButton} onBusy={setHeldBusy} focusSearch={focusSearch} onNotice={toast}
        onHeld={(held) => {
          changeCart({ type: 'clear' }); setSaleDiscount(null); setCheckoutBuyer(EMPTY_BUYER); setSelected(undefined)
          setPriceTier('retail'); setTierNotice('Retail pricing selected. Sale held.')
          setMessage('')
          toast(`Sale #${held.id} held. Current sale cleared.`)
        }}
        onResumed={(restored, resumed) => {
          changeCart({ type: 'restore', lines: restored }); setSaleDiscount(null); setCheckoutBuyer(EMPTY_BUYER); setSelected(undefined)
          setPriceTier(resumed.quote.price_tier)
          setTierNotice(`${resumed.quote.price_tier === 'wholesale' ? 'Wholesale' : 'Retail'} pricing restored from held sale.`)
          setSearch(''); setSearchError(''); setResultTerm('')
          setMessage('')
          toast(`Sale #${resumed.id} resumed at current prices and tax rates.`)
        }} />
      <div className="pos-workspace" inert={heldBusy}>
        <section className="pos-catalog" aria-label="Find products">
          <form onSubmit={lookup} className="scan-form">
            <label htmlFor="scan-search" className="text-xs font-bold">Scan or search products</label>
            <div className="scan-controls">
              <div className="scan-input"><Icon name="search" /><input id="scan-search" ref={searchInput} type="text" autoComplete="off" className={inputClass} placeholder="Barcode, product name or SKU" value={search} onChange={(event) => setSearch(event.target.value)} aria-describedby="search-help" /></div>
              <button type="submit" className={buttonClass}>Search</button>
            </div>
            <p id="search-help" className="text-xs text-muted">Type to filter products. Scan a barcode and press Enter to add it.</p>
          </form>
          <p className="scan-message" role="status" aria-live="polite" aria-atomic="true">{searching ? 'Finding products...' : message}</p>
          {searchError && <Alert>{searchError}</Alert>}
          {categories.isSuccess && <fieldset className="catalog-categories">
            <legend className="sr-only">Filter products by category</legend>
            {[{ id: '', name: 'All items' }, ...categories.data.map((item) => ({ ...item, id: String(item.id) }))].map((item) => <label key={item.id}>
              <input type="radio" name="catalog-category" value={item.id} checked={category === item.id} onChange={() => setCategory(item.id)} />
              <span>{item.name}</span>
            </label>)}
          </fieldset>}
          <div className="results-heading"><h2>{resultTerm ? 'Search results' : category ? categories.data?.find((item) => String(item.id) === category)?.name : 'All products'}</h2><span>{catalog.isFetching ? 'Loading products...' : `${results.length} items`}</span></div>
          {catalog.isError && resultTerm && <Alert>Could not load products. Try another search or <button type="button" className="underline" onClick={() => void catalog.refetch()}>retry</button>.</Alert>}
          {results.length > 0 ? <ul className="product-results" aria-label="Product results" aria-busy={catalog.isFetching}>
            {results.map((product) => {
              const quantity = cart.find((line) => line.product === product.id)?.qty
              const out = Number(product.stock_qty) <= 0
              const low = !out && product.low_stock
              const stock = out ? 'Out of stock' : low ? `Low stock, ${formatQty(product.stock_qty)} left` : `${formatQty(product.stock_qty)} ${product.unit_code} in stock`
              return <li key={product.id}>
                <button type="button" onClick={() => { add(product); setSearch('') }} className={`sell-product${quantity ? ' in-cart' : ''}`}
                  aria-label={`Add ${product.name}, ${product.unit_code}, ${formatTZS(tierPrice(product, priceTier)!)}, ${stock}${quantity ? `, ${formatQty(quantity)} in sale` : ''}`}>
                  <ProductImage name={product.name} image={product.image} />
                  {quantity && <span className="sell-product-quantity" aria-hidden="true">{formatQty(quantity)}</span>}
                  <span className="sell-product-info">
                    <strong className="sell-product-name">{product.name}</strong>
                    <span className="sell-product-sku">{product.unit_code}</span>
                    <span className="sell-product-bottom"><span className="sell-product-price">{formatTZS(tierPrice(product, priceTier)!)}</span><span className={`sell-product-stock${low ? ' low' : ''}`}>{low ? `${formatQty(product.stock_qty)} left` : stock}</span></span>
                    {priceTier === 'wholesale' && product.wholesale_price === null && <span className="product-tier-fallback">Retail price · no wholesale price</span>}
                  </span>
                </button>
              </li>
            })}
          </ul> : !catalog.isPending && <div className="catalog-empty"><h2>{catalog.isError && !resultTerm ? 'Start with a scan' : 'No matching products'}</h2><p>{catalog.isError && !resultTerm ? 'Find a product to see its price and available stock. Added items appear in the current sale.' : 'Try another product name, SKU or category.'}</p></div>}
          {results.length === CATALOG_LIMIT && <p className="catalog-limit">Showing first {CATALOG_LIMIT} — search to narrow</p>}
          <dl className="pos-shortcuts" aria-label="Keyboard shortcuts">
            {[['F2', 'Search'], ['F4', 'Quantity'], ['F6', 'Price tier'], ['Delete', 'Remove selected'], ['F8', 'Hold sale'], ['F9', 'Pay'], ['Esc', 'Clear search']].map(([key, label]) => <div key={key}><dt><kbd>{key}</kbd></dt><dd>{label}</dd></div>)}
          </dl>
        </section>
        <section className="pos-receipt" aria-labelledby="current-sale-title">
          <div className="sale-heading"><h2 id="current-sale-title">Current sale</h2><span>{cart.length} {cart.length === 1 ? 'item' : 'items'}</span></div>
          <fieldset ref={tierControl} className="sale-tier" disabled={paying || Boolean(recovery)}>
            <legend>Sale pricing <kbd>F6</kbd></legend>
            <div className="tier-options">
              {(['retail', 'wholesale'] as const).map((tier) => <label key={tier}>
                <input type="radio" name="price-tier" value={tier} checked={priceTier === tier} onChange={() => changeTier(tier)} />
                <span>{tier === 'retail' ? 'Retail' : 'Wholesale'}</span>
              </label>)}
            </div>
          </fieldset>
          <p className="sr-only" role="status" aria-atomic="true">{tierNotice}</p>
          <div className="cart-labels"><span>Item / quantity</span><span>Amount</span></div>
          <ul className="sale-lines" aria-label="Cart">
            {cart.length === 0 && <li className="cart-empty"><strong>Your cart is empty</strong><p>Scan or search to add the first item.</p></li>}
            {cart.map((line) => {
              const priced = totals?.lines.find((quoted) => quoted.product === line.product)
              const unitPrice = priced?.unit_price ?? tierPrice(line.snapshot, priceTier)
              const invalid = !validQty(line.qty, line.snapshot.allows_fraction)
              return <li key={line.product} className={`sale-line${selected === line.product ? ' selected' : ''}`}>
                <button type="button" className="cart-product" title={line.snapshot.sku} aria-pressed={selected === line.product} onClick={() => setSelected(line.product)}>
                  <strong>{line.snapshot.name}</strong>
                </button>
                <strong className="cart-amount">{priced ? formatTZS(priced.net_total) : '—'}</strong>
                <div className="cart-quantity">
                  <label><span className="sr-only">Quantity for {line.snapshot.name}</span><input ref={(input) => { if (input) quantityInputs.current.set(line.product, input); else quantityInputs.current.delete(line.product) }} className={inputClass} inputMode={line.snapshot.allows_fraction ? 'decimal' : 'numeric'} type="text" value={line.qty} onFocus={() => setSelected(line.product)} onChange={(event) => changeCart({ type: 'qty', product: line.product, qty: event.target.value })} onKeyDown={(event) => { if (event.key === 'Enter') { event.preventDefault(); focusSearch() } }} aria-invalid={invalid} aria-describedby={invalid ? `qty-error-${line.product}` : undefined} /></label>
                  <span>{line.snapshot.unit_code} at {unitPrice === null ? '—' : formatTZS(unitPrice)}{priced && priced.unit_price !== priced.list_price && <span className="override-label">Override (list {formatTZS(priced.list_price)})</span>}</span>
                </div>
                <button type="button" className="cart-remove" aria-label={`Remove ${line.snapshot.name}`} onClick={() => { changeCart({ type: 'remove', product: line.product }); setSelected(undefined); focusSearch() }}><Icon name="close" className="size-4" /></button>
                {priced?.falls_back && <p className="line-tier-fallback">Retail price applied <span>No wholesale price</span></p>}
                <div className="line-adjustments">
                  <button type="button" onClick={() => setAdjusting({ product: line.product, tab: 'discount' })} aria-label={`Discount for ${line.snapshot.name}`}>Discount</button>
                  <button type="button" onClick={() => setAdjusting({ product: line.product, tab: 'price_override' })} aria-label={`Price override for ${line.snapshot.name}`}>Price override</button>
                  {priced && /[1-9]/.test(priced.line_discount) && <span>Discount {formatTZS(priced.line_discount)}</span>}
                  {priced && /[1-9]/.test(priced.sale_discount_share) && <span>Sale discount {formatTZS(priced.sale_discount_share)}</span>}
                </div>
                {invalid && <p id={`qty-error-${line.product}`} className="quantity-error">{line.snapshot.allows_fraction ? 'Enter a positive quantity, up to 3 decimals.' : 'Enter a positive whole quantity.'}</p>}
              </li>
            })}
          </ul>
          {!valid && <Alert>Check quantities. Totals show the last valid quote.</Alert>}
          {quote.isError && cart.length > 0 && <Alert>{apiErrors(quote.error).message ?? 'Check the item adjustments and retry.'} <button type="button" className="underline" onClick={() => { setDismissedError(null); void quote.refetch() }} disabled={!valid}>Retry quote</button></Alert>}
          {cart.length > 0 && <button type="button" className={`${buttonClass} sale-discount-button`} onClick={() => setAdjusting({ product: null, tab: 'discount' })}>{saleDiscount ? 'Edit sale discount' : 'Add sale discount'}</button>}
          <QuoteTotals quote={totals} updating={cart.length > 0 && quote.isFetching} canPay={canPay} onPay={() => setPaying(true)} />
        </section>
      </div>
      {target && <AdjustmentDialog key={`${target.product}-${target.tab}-${quote.errorUpdatedAt}`} name={target.product === null ? 'Current sale' : cart.find((line) => line.product === target.product)!.snapshot.name}
        line={cart.find((line) => line.product === target.product)} priceTier={totals?.lines.find((line) => line.product === target.product)?.price_tier ?? priceTier} listPrice={totals?.lines.find((line) => line.product === target.product)?.list_price} saleDiscount={saleDiscount} tab={target.tab} errors={adjustmentErrors}
        onCancel={() => { setAdjusting(null); setDismissedError(quote.error); focusSearch() }}
        onApply={(field, value) => {
          if (target.product === null) setSaleDiscount(value as Schemas['DiscountIn'] | null)
          else changeCart({ type: 'adjust', product: target.product, [field]: value })
          setAdjusting(null); setDismissedError(quote.error); focusSearch()
        }} />}
      {problem && needed && dismissedError !== problemSource && <ManagerApproval key={`${needed.line}-${needed.action}-${quote.errorUpdatedAt}`}
        problem={problem} needed={needed} lines={lines} saleDiscount={activeSaleDiscount}
        name={needed.line === null ? 'Current sale' : cart.find((line) => line.product === needed.product)?.snapshot.name ?? `Product ${needed.product}`}
        progress={problem.approvals.length > 1 ? `${problem.approvals.length} changes need approval. Approve this change first.` : 'Approve this change to continue.'}
        onInvalid={() => {
          if (needed.line === null) setSaleDiscount((current) => current ? withoutApproval(current) : null)
          else dispatch({ type: 'approve', product: lines[needed.line].product,
            field: needed.action === 'price_override' ? 'price_override' : 'discount', token: '' })
          setCheckoutProblem(null)
        }}
        onCancel={cancelApproval} onApproved={(token) => {
          if (needed.line === null) setSaleDiscount((current) => current ? { ...current, approval: token } : null)
          else dispatch({ type: 'approve', product: lines[needed.line].product, field: needed.action === 'price_override' ? 'price_override' : 'discount', token })
          setCheckoutProblem(null); setDismissedError(null)
        }} />}
      {paying && <Checkout session={session.id} cart={cart} saleDiscount={activeSaleDiscount} priceTier={priceTier} total={quote.data?.total ?? recovery?.expected_total ?? ''}
        refreshing={quote.isFetching} quoteReady={quote.isSuccess && !quote.isPlaceholderData} recovery={recovery} initialBuyer={checkoutBuyer} onCancel={closePayment} onNewSale={newSale}
        onApproval={async (failure, attempt) => {
          if (!cart.length) {
            const restored = (await api.post<Schemas['Quote']>('/cart/quote', { lines: attempt.lines.map(({ product, qty }) => ({ product, qty })), price_tier: attempt.price_tier })).data
            dispatch({ type: 'restore', lines: attempt.lines.map((line) => {
              const product = restored.lines.find((quoted) => quoted.product === line.product)!
              return { ...line, snapshot: quotedSnapshot(product) }
            }) })
          }
          setSaleDiscount(attempt.sale_discount ?? null)
          setPriceTier(attempt.price_tier)
          setCheckoutBuyer({ buyer_name: attempt.buyer_name, buyer_id_type: attempt.buyer_id_type, buyer_id_number: attempt.buyer_id_number })
          setCheckoutProblem(failure); setPaying(false); setRecovery(null); setDismissedError(null)
        }}
        onComplete={() => {
          changeCart({ type: 'clear' }); setSaleDiscount(null); setRecovery(null)
          setResultTerm(''); setPriceTier('retail')
          setTierNotice('Sale completed. Retail pricing selected for the next sale.')
        }} onRequote={() => quote.refetch()} />}
    </div>
  )
}
