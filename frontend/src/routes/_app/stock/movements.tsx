import { createFileRoute } from '@tanstack/react-router'
import { MovementList } from '../../../features/stock/MovementList'

export const Route = createFileRoute('/_app/stock/movements')({ component: MovementList })
