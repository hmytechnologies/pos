import { createFileRoute } from '@tanstack/react-router'
import { NewProduct } from '../../../features/products/ProductEditor'

export const Route = createFileRoute('/_app/products/new')({ component: NewProduct })
