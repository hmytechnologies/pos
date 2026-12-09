import type { Permission } from '../auth/permissions'
import type { Role } from './api'

export const ROLES: { value: Role; label: string }[] = [
  { value: 'owner', label: 'Owner' },
  { value: 'manager', label: 'Manager' },
  { value: 'cashier', label: 'Cashier' },
  { value: 'stock_keeper', label: 'Stock keeper' },
]

export const roleLabel = (role: string) => ROLES.find((r) => r.value === role)?.label ?? role

// The API only returns the codes; these are the screen names. register_reopen is reserved for R2.
export const PERMISSIONS: { code: Permission; label: string }[] = [
  { code: 'price_override', label: 'Override prices' },
  { code: 'discount_above_limit', label: 'Discount above limit' },
  { code: 'void_sale', label: 'Void sales' },
  { code: 'approve', label: 'Approve with PIN' },
  { code: 'resume_held', label: 'Resume held sales' },
  { code: 'stock_adjust', label: 'Adjust stock' },
  { code: 'manage_products', label: 'Manage products' },
  { code: 'receive_stock', label: 'Receive stock' },
  { code: 'view_cost_profit', label: 'See cost and profit' },
  { code: 'view_reports', label: 'View reports' },
  { code: 'manage_users', label: 'Manage users' },
  { code: 'manage_settings', label: 'Manage settings' },
]
