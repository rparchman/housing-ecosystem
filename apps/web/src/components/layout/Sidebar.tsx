import React from 'react';
import { NavLink } from 'react-router-dom';
import { useUserStore } from '../../state/userStore';
import { NAV_ITEMS } from './navItems';

const linkClass = ({ isActive }: { isActive: boolean }) =>
  `flex items-center gap-3 px-4 py-2 text-sm rounded-lg mx-2 transition-colors duration-150 ${
    isActive ? 'bg-brand-50 text-brand-600 font-medium border-l-2 border-brand-500 -ml-0.5 pl-[15px]' : 'text-gray-300 hover:text-white hover:bg-white/5'
  }`;

/**
 * Persistent left nav for the authenticated app shell (docs/modern-ui-specification.md
 * section 3). Desktop-only (`hidden md:flex`) — the equivalent nav on
 * small screens is AppShell's mobile drawer, which reuses the same
 * NAV_ITEMS list so the two can't drift apart.
 */
export const Sidebar: React.FC = () => {
  const user = useUserStore((s) => s.user);

  return (
    <aside className="hidden md:flex md:flex-col w-60 flex-shrink-0 bg-rail py-4">
      <div className="flex items-center gap-2 px-4 pb-4 mb-2">
        <div className="w-6 h-6 rounded-md bg-brand-500" aria-hidden="true" />
        <span className="text-white font-medium text-sm">Land Bank</span>
      </div>
      <nav className="flex flex-col gap-0.5" aria-label="Main navigation">
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          const allowed = !item.roles || (user && item.roles.includes(user.role));

          if (!item.to || !allowed) {
            return (
              <span
                key={item.label}
                className="flex items-center gap-3 px-4 py-2 text-sm rounded-lg mx-2 text-ink-muted cursor-not-allowed"
                title={!item.to ? 'Coming soon' : undefined}
              >
                <Icon size={16} aria-hidden="true" />
                {item.label}
              </span>
            );
          }

          return (
            <NavLink key={item.label} to={item.to} className={linkClass}>
              <Icon size={16} aria-hidden="true" />
              {item.label}
            </NavLink>
          );
        })}
      </nav>
    </aside>
  );
};
