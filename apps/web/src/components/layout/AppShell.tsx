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
      {/* Skip link. Visually hidden until focused, so the first Tab on any
          page offers a jump past the sidebar. Without it a keyboard or
          screen-reader user traverses every nav item on every page before
          reaching content - a WCAG 2.4.1 (Bypass Blocks) failure, and one
          of the first things an accessibility audit checks. */}
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:absolute focus:z-[3000] focus:top-2 focus:left-2 focus:px-4 focus:py-2 focus:rounded-lg focus:bg-card focus:text-ink focus:shadow-lg focus:ring-2 focus:ring-brand-500"
      >
        Skip to main content
      </a>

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

        {/* tabIndex={-1} so the skip link can actually move focus here.
            Without it the browser scrolls to the anchor but focus stays on
            the link, and the next Tab returns to the sidebar - which makes
            the skip link look like it works while doing nothing. */}
        <main id="main-content" tabIndex={-1} className="flex-1 min-w-0 focus:outline-none">
          {children}
        </main>
      </div>

      <ParcelDetailPanel />
    </div>
  );
};
