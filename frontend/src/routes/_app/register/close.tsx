import { createFileRoute } from '@tanstack/react-router'
import { CurrentRegister } from '../../../features/register/CurrentRegister'

export const Route = createFileRoute('/_app/register/close')({ component: () => <CurrentRegister close /> })
