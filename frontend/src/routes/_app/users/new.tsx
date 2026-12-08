import { createFileRoute } from '@tanstack/react-router'
import { NewUser } from '../../../features/users/NewUser'

export const Route = createFileRoute('/_app/users/new')({ component: NewUser })
