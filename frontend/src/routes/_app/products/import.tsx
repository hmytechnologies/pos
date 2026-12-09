import { createFileRoute } from '@tanstack/react-router'
import { ProductImport } from '../../../features/products/ProductImport'

export const Route = createFileRoute('/_app/products/import')({ component: ProductImport })
