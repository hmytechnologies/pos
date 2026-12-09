import { createFileRoute } from '@tanstack/react-router'
import { EditProduct } from '../../../features/products/ProductEditor'
import { productQuery } from '../../../features/products/api'

export const Route = createFileRoute('/_app/products/$productId')({
  params: { parse: ({ productId }) => ({ productId: Number(productId) }), stringify: ({ productId }) => ({ productId: String(productId) }) },
  loader: ({ context, params }) => context.queryClient.ensureQueryData(productQuery(params.productId)),
  component: function ProductRoute() {
    const { productId } = Route.useParams()
    return <EditProduct key={productId} id={productId} />
  },
})
