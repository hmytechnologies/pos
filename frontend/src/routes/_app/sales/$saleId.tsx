import { createFileRoute } from '@tanstack/react-router'
import { SaleDetail } from '../../../features/sales/SaleDetail'

export const Route = createFileRoute('/_app/sales/$saleId')({
  params: {
    parse: ({ saleId }) => {
      if (!/^[1-9]\d*$/.test(saleId) || !Number.isSafeInteger(Number(saleId))) throw new Error('Invalid sale number.')
      return { saleId: Number(saleId) }
    },
    stringify: ({ saleId }) => ({ saleId: String(saleId) }),
  },
  component: function SaleRoute() {
    const { saleId } = Route.useParams()
    return <SaleDetail key={saleId} id={saleId} />
  },
})
