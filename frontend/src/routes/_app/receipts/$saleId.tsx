import { createFileRoute } from '@tanstack/react-router'
import { ReceiptPage } from '../../../features/receipts/ReceiptPage'

export const Route = createFileRoute('/_app/receipts/$saleId')({
  params: {
    parse: ({ saleId }) => {
      if (!/^[1-9]\d*$/.test(saleId) || !Number.isSafeInteger(Number(saleId))) throw new Error('Invalid sale number.')
      return { saleId: Number(saleId) }
    },
    stringify: ({ saleId }) => ({ saleId: String(saleId) }),
  },
  validateSearch: (search: Record<string, unknown>) => ({ copy: search.copy === true || search.copy === 1 || search.copy === '1' }),
  component: ReceiptRoute,
})

function ReceiptRoute() {
  const { saleId } = Route.useParams()
  const { copy } = Route.useSearch()
  return <ReceiptPage key={`${saleId}-${copy}`} saleId={saleId} copy={copy} />
}
