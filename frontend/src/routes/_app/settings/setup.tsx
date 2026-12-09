import { createFileRoute } from '@tanstack/react-router'
import { SetupChecklist } from '../../../features/reports/SetupChecklist'

export const Route = createFileRoute('/_app/settings/setup')({ component: SetupChecklist })
