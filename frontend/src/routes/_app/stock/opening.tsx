import { createFileRoute } from '@tanstack/react-router'
import { OpeningStock } from '../../../features/stock/OpeningStock'

export const Route = createFileRoute('/_app/stock/opening')({ component: OpeningStock })
