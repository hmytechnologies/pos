import { Outlet, createFileRoute } from '@tanstack/react-router'

export const Route = createFileRoute('/_app/register')({ component: Outlet })
