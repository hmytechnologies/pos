import type { IconName } from '../../components/Icon'
import type { Permission } from '../auth/permissions'

export type NavItem = { to: string; label: string; icon: IconName; permission?: Permission }

export const NAV_ITEMS: NavItem[] = [
  { to: '/', label: 'Home', icon: 'grid' },
  { to: '/sell', label: 'Sell', icon: 'checkout' },
  { to: '/sales', label: 'Sales', icon: 'receipt' },
  { to: '/sessions', label: 'Sessions', icon: 'checkout' },
  { to: '/products', label: 'Products', icon: 'box', permission: 'manage_products' },
  { to: '/stock', label: 'Stock', icon: 'layers', permission: 'receive_stock' },
  { to: '/reports', label: 'Reports', icon: 'report', permission: 'view_reports' },
  { to: '/users', label: 'Users', icon: 'users', permission: 'manage_users' },
  { to: '/settings', label: 'Settings', icon: 'settings', permission: 'manage_settings' },
]

/** Items without a permission show for everyone signed in; the rest need it. */
export function visibleNav(permissions: string[]): NavItem[] {
  return NAV_ITEMS.filter((item) => !item.permission || permissions.includes(item.permission))
}
