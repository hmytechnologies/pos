import { createFileRoute } from '@tanstack/react-router'
import { SellPage } from '../../features/sell/SellPage'

export const Route = createFileRoute('/_app/sell')({ component: SellPage })
