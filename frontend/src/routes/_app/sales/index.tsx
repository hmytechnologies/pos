import { createFileRoute } from '@tanstack/react-router'
import { SalesList } from '../../../features/sales/SalesList'

export const Route = createFileRoute('/_app/sales/')({ component: SalesList })
