import { useEffect, useRef } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { Alert, buttonClass, primaryButtonClass } from '../../components/ui'
import { apiErrors } from '../../lib/api'
import { saleReceiptQuery, useReprintReceipt } from './api'
import { Receipt } from './Receipt'

export function ReceiptPage({ saleId, copy }: { saleId: number; copy: boolean }) {
  const receipt = useQuery({ ...saleReceiptQuery(saleId), enabled: !copy })
  const reprint = useReprintReceipt()
  const requested = useRef<number | null>(null)
  const { mutate } = reprint

  useEffect(() => {
    if (copy && requested.current !== saleId) {
      requested.current = saleId
      mutate(saleId)
    }
  }, [copy, saleId, mutate])

  const document = copy ? reprint.data : receipt.data
  const error = copy ? reprint.error : receipt.error

  return (
    <section className="receipt-page">
      <div className="receipt-controls">
        <button type="button" className={primaryButtonClass} disabled={!document} onClick={() => window.print()}>Print</button>
        <Link to="/sell" className={buttonClass}>Back to till</Link>
      </div>
      {error ? <div className="receipt-controls">
        <Alert>{apiErrors(error).message ?? 'Could not load this receipt.'}</Alert>
        <button type="button" className={buttonClass} onClick={() => copy ? mutate(saleId) : void receipt.refetch()}>Retry receipt</button>
      </div> : document ? <Receipt receipt={document} /> : <p role="status">Loading receipt...</p>}
    </section>
  )
}
