import type { IconName } from '../../components/Icon'
import type { Permission } from '../auth/permissions'

export type NavItem = { to: string; label: string; icon: IconName; permission?: Permission }

// Later milestones add Sell, Sales, Stock and Reports here.
export const NAV_ITEMS: NavItem[] = [
  { to: '/', label: 'Home', icon: 'grid' },
  { to: '/products', label: 'Products', icon: 'box', permission: 'manage_products' },
  { to: '/users', label: 'Users', icon: 'users', permission: 'manage_users' },
  { to: '/settings', label: 'Settings', icon: 'settings', permission: 'manage_settings' },
]

/** Items without a permission show for everyone signed in; the rest need it. */
export function visibleNav(permissions: string[]): NavItem[] {
  return NAV_ITEMS.filter((item) => !item.permission || permissions.includes(item.permission))
}
