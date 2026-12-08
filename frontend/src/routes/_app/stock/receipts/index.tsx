import { createFileRoute } from '@tanstack/react-router'
import { ReceiptList } from '../../../../features/stock/ReceiptList'

export const Route = createFileRoute('/_app/stock/receipts/')({ component: ReceiptList })
