import type { LucideIcon } from 'lucide-react';
import {
  LayoutDashboard,
  Map as MapIcon,
  Building2,
  GitBranch,
  BarChart3,
  Settings,
} from 'lucide-react';

export interface NavItem {
  label: string;
  icon: LucideIcon;
  /** Omitted for items that don't have a page built yet — rendered disabled rather than linking somewhere fake. */
  to?: string;
  /** Restrict to these roles (matches AuthGuard's convention) — omit for items visible to everyone. */
  roles?: string[];
}

// Sidebar/mobile-drawer nav, shared by Sidebar.tsx and AppShell.tsx's
// mobile drawer so the two surfaces can't drift out of sync. Land Bank
// Inventory, Reports, and Settings don't have dedicated pages yet — see
// docs/modern-ui-specification.md section 10 (this redesign covers
// existing surfaces, not new page development), so they render as
// disabled "Coming soon" items instead of linking to something that
// doesn't exist. Workflows maps to the existing Admin dashboard, which
// already is the offer/approval workflow surface.
export const NAV_ITEMS: NavItem[] = [
  { label: 'Dashboard', icon: LayoutDashboard, to: '/' },
  { label: 'Parcels', icon: MapIcon, to: '/parcels' },
  { label: 'Land bank inventory', icon: Building2 },
  { label: 'Workflows', icon: GitBranch, to: '/admin', roles: ['staff', 'director', 'admin'] },
  { label: 'Reports', icon: BarChart3 },
  { label: 'Settings', icon: Settings },
];
