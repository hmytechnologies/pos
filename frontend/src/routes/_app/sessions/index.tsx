import { createFileRoute } from '@tanstack/react-router'
import { SessionList } from '../../../features/register/SessionList'

export const Route = createFileRoute('/_app/sessions/')({ component: SessionList })
