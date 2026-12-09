import { createFileRoute } from '@tanstack/react-router'
import { TaxSettings } from '../../../features/settings/TaxSettings'

export const Route = createFileRoute('/_app/settings/tax')({ component: TaxSettings })
