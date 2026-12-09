import type { Schemas } from '../../lib/api'

export type Buyer = Pick<Schemas['CheckoutRequest'], 'buyer_name' | 'buyer_id_type' | 'buyer_id_number'>
export const EMPTY_BUYER: Buyer = { buyer_name: '', buyer_id_type: '', buyer_id_number: '' }
export const BUYER_ID_LABELS: Record<Schemas['BuyerIdTypeEnum'], string> = {
  tin: 'TIN', vrn: 'VRN', national_id: 'National ID', passport: 'Passport',
  driving_licence: 'Driving licence', voters_id: "Voter's ID",
}
