import { createFileRoute } from '@tanstack/react-router'
import { ReceiptSettings } from '../../../features/settings/ReceiptSettings'

export const Route = createFileRoute('/_app/settings/receipt')({ component: ReceiptSettings })
