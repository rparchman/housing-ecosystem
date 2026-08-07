import React from 'react';
import { Navigate } from 'react-router-dom';
import { useUserStore } from '../state/userStore';
import { LoadingState } from '../components/ui/Spinner';

/**
 * Inverse of AuthGuard: keeps an already-authenticated user from landing on
 * /login or /register (e.g. via a bookmark, browser back button, or typing
 * the URL directly) and seeing a login form while the Topbar correctly
 * shows them as signed in — redirects to /parcels instead.
 */
export const GuestGuard: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const user = useUserStore((s) => s.user);
  const loading = useUserStore((s) => s.loading);

  if (loading) return <div className="p-4"><LoadingState /></div>;
  if (user) return <Navigate to="/parcels" replace />;
  return <>{children}</>;
};
