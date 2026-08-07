import React, { useState } from 'react';
import { NavLink } from 'react-router-dom';
import { Sidebar } from './Sidebar';
import { Topbar } from './Topbar';
import { NAV_ITEMS } from './navItems';
import { useUserStore } from '../../state/userStore';
import { ParcelDetailPanel } from '../parcels/ParcelDetailPanel';

/**
 * Wraps the authenticated app surface (Parcels, Search, PropertyDetail's
 * successor, Admin, CountyDashboard — see docs/modern-ui-specification.md
 * section 3) with the persistent sidebar + topbar shell. Guest routes
 * (Login, Register) and the public Home landing page deliberately stay
 * outside this wrapper — a sidebar makes no sense before someone has a
 * reason to be oriented inside the app yet, matching the spec's own
 * migration note on this.
 */
export const AppShell: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [mobileOpen, setMobileOpen] = useState(false);
  const user = useUserStore((s) => s.user);

  return (
    <div className="flex min-h-screen bg-surface-100">
      <Sidebar />

      <div className="flex-1 min-w-0 flex flex-col">
        <Topbar onMenuClick={() => setMobileOpen((v) => !v)} mobileMenuOpen={mobileOpen} />

        {mobileOpen && (
          <nav
            className="md:hidden bg-rail px-2 py-2 flex flex-col gap-0.5"
            aria-label="Mobile navigation"
          >
            {NAV_ITEMS.map((item) => {
              const Icon = item.icon;
              const allowed = !item.roles || (user && item.roles.includes(user.role));
              if (!item.to || !allowed) {
                return (
                  <span
                    key={item.label}
                    className="flex items-center gap-3 px-3 py-2 text-sm rounded-lg text-ink-muted"
                  >
                    <Icon size={16} aria-hidden="true" />
                    {item.label}
                  </span>
                );
              }
              return (
                <NavLink
                  key={item.label}
                  to={item.to}
                  onClick={() => setMobileOpen(false)}
                  className={({ isActive }) =>
                    `flex items-center gap-3 px-3 py-2 text-sm rounded-lg transition-colors duration-150 ${
                      isActive ? 'bg-brand-50 text-brand-600 font-medium' : 'text-gray-300 hover:text-white hover:bg-white/5'
                    }`
                  }
                >
                  <Icon size={16} aria-hidden="true" />
                  {item.label}
                </NavLink>
              );
            })}
          </nav>
        )}

        <main className="flex-1 min-w-0">{children}</main>
      </div>

      <ParcelDetailPanel />
    </div>
  );
};
