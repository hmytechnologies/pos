import { createFileRoute } from '@tanstack/react-router'
import { ReceiptDetail } from '../../../../features/stock/ReceiptDetail'
import { receiptQuery } from '../../../../features/stock/api'

export const Route = createFileRoute('/_app/stock/receipts/$receiptId')({
  params: { parse: ({ receiptId }) => ({ receiptId: Number(receiptId) }), stringify: ({ receiptId }) => ({ receiptId: String(receiptId) }) },
  loader: ({ context, params }) => context.queryClient.ensureQueryData(receiptQuery(params.receiptId)),
  component: ReceiptPage,
})

function ReceiptPage() {
  const { receiptId } = Route.useParams()
  return <ReceiptDetail id={receiptId} />
}
