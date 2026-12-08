import { createFileRoute } from '@tanstack/react-router'
import { StoreProfile } from '../../../features/settings/StoreProfile'

export const Route = createFileRoute('/_app/settings/')({ component: StoreProfile })
