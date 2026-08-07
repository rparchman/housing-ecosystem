import React from 'react';
import { Link } from 'react-router-dom';
import { useUserStore } from '../../state/userStore';
import { ThemeToggle } from '../ui/ThemeToggle';

/**
 * Minimal header for pages outside the app shell — Home (public landing)
 * and the guest-only Login/Register flow. Deliberately does not include
 * Sidebar/AppShell: a persistent dashboard nav makes no sense before
 * someone has a reason to be oriented inside the app yet (docs/
 * modern-ui-specification.md section 3's migration note).
 */
export const GuestHeader: React.FC = () => {
  const user = useUserStore((s) => s.user);
  const logout = useUserStore((s) => s.logout);

  return (
    <header className="w-full bg-card border-b border-surface-200 px-4 py-2">
      <div className="flex items-center justify-between">
        <Link to="/" className="flex items-center gap-2 font-semibold">
          <span className="w-5 h-5 rounded bg-brand-500 inline-block" aria-hidden="true" />
          Housing Ecosystem
        </Link>
        <div className="flex items-center gap-3 text-sm">
          {/* Also on the public pages: a visitor arriving at the portal
              from a dark-themed OS shouldn't be flashbanged before they
              have an account. */}
          <ThemeToggle />
          {user ? (
            <>
              <Link to="/parcels" className="text-brand-500 underline">Go to app</Link>
              <button onClick={() => logout()} className="text-ink-muted underline">Logout</button>
            </>
          ) : (
            <>
              <Link to="/login" className="text-brand-500 underline">Login</Link>
              <Link to="/register" className="text-brand-500 underline">Register</Link>
            </>
          )}
        </div>
      </div>
    </header>
  );
};
