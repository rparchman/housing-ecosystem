import React, { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Bell, Menu, X } from 'lucide-react';
import { useUserStore } from '../../state/userStore';
import { GlobalSearch } from './GlobalSearch';
import { CountySelector } from './CountySelector';
import { ThemeToggle } from '../ui/ThemeToggle';

/**
 * Slimmed topbar for the authenticated app shell (docs/modern-ui-specification.md
 * section 3) — the nav links this used to own directly now live in
 * Sidebar.tsx (desktop) / AppShell's mobile drawer (small screens); this
 * component's job is search + notifications + account, plus the hamburger
 * that opens the mobile drawer (`onMenuClick`, wired by AppShell).
 */
export const Topbar: React.FC<{ onMenuClick?: () => void; mobileMenuOpen?: boolean }> = ({
  onMenuClick,
  mobileMenuOpen,
}) => {
  const navigate = useNavigate();
  const user = useUserStore((s) => s.user);
  const logout = useUserStore((s) => s.logout);
  const [accountOpen, setAccountOpen] = useState(false);

  const handleLogout = () => {
    logout();
    setAccountOpen(false);
    navigate('/');
  };

  const initials = user
    ? (user.full_name || user.email).split(/\s+/).map((p) => p[0]).slice(0, 2).join('').toUpperCase()
    : '';

  return (
    <header className="w-full bg-card border-b border-surface-200 px-4 py-2">
      <div className="flex items-center justify-between gap-3">
        <div className="flex items-center gap-3 min-w-0">
          {onMenuClick && (
            <button
              className="md:hidden p-1.5 -ml-1.5 text-ink"
              aria-label={mobileMenuOpen ? 'Close menu' : 'Open menu'}
              aria-expanded={mobileMenuOpen}
              onClick={onMenuClick}
            >
              {mobileMenuOpen ? <X size={20} aria-hidden="true" /> : <Menu size={20} aria-hidden="true" />}
            </button>
          )}
          <Link to="/" className="font-semibold flex-shrink-0 hidden sm:block">Housing Ecosystem</Link>
          <GlobalSearch />
        </div>

        <div className="flex items-center gap-4 flex-shrink-0">
          {/* Was `hidden lg:block`, which hid the county scope on anything
              smaller than a large desktop - including a typical laptop at a
              demo. Since the selection persists in localStorage, a hidden
              filter made a scoped view look like missing data. The scope a
              user is working in must never be invisible. */}
          <CountySelector />

          <ThemeToggle />

          {/* Static placeholder — no notification backend exists yet.
              docs/modern-ui-specification.md section 8.2 scopes this
              deliberately: icon only, no dropdown, no unread badge. */}
          <button
            type="button"
            className="text-ink-muted hover:text-ink transition-colors duration-150"
            aria-label="Notifications (coming soon)"
            title="Notifications — coming soon"
          >
            <Bell size={18} aria-hidden="true" />
          </button>

          {user ? (
            <div className="relative">
              <button
                type="button"
                onClick={() => setAccountOpen((v) => !v)}
                className="w-8 h-8 rounded-full bg-brand-500 text-white text-xs font-medium flex items-center justify-center"
                aria-haspopup="menu"
                aria-expanded={accountOpen}
                aria-label={`Account menu for ${user.email}`}
              >
                {initials}
              </button>
              {accountOpen && (
                <div
                  role="menu"
                  className="absolute right-0 mt-2 w-56 bg-card border border-surface-200 rounded-xl shadow-sm py-1 z-20"
                >
                  <div className="px-3 py-2 text-sm border-b border-surface-200">
                    <div className="font-medium truncate">{user.email}</div>
                    <div className="text-xs text-ink-muted">{user.role}</div>
                  </div>
                  <button
                    role="menuitem"
                    onClick={handleLogout}
                    className="w-full text-left px-3 py-2 text-sm text-brand-500 hover:bg-surface-100 transition-colors duration-150"
                  >
                    Logout
                  </button>
                </div>
              )}
            </div>
          ) : (
            <div className="flex items-center gap-3">
              <Link to="/login" className="text-brand-500 underline text-sm">Login</Link>
              <Link to="/register" className="text-brand-500 underline text-sm">Register</Link>
            </div>
          )}
        </div>
      </div>
    </header>
  );
};
