import { createFileRoute } from '@tanstack/react-router'
import { LowStock } from '../../../features/stock/LowStock'

export const Route = createFileRoute('/_app/stock/low-stock')({ component: LowStock })
