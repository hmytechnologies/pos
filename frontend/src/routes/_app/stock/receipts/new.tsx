import { createFileRoute } from '@tanstack/react-router'
import { ReceiptForm } from '../../../../features/stock/ReceiptForm'

export const Route = createFileRoute('/_app/stock/receipts/new')({ component: ReceiptForm })
