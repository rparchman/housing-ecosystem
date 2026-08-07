import React from 'react';
import { Navigate } from 'react-router-dom';
import { useUserStore } from '../state/userStore';
import { LoadingState } from '../components/ui/Spinner';

interface AuthGuardProps {
  children: React.ReactNode;
  /** If provided, the user's role must be one of these, not just logged in. */
  roles?: string[];
}

export const AuthGuard: React.FC<AuthGuardProps> = ({ children, roles }) => {
  const user = useUserStore((s) => s.user);
  const loading = useUserStore((s) => s.loading);

  if (loading) return <div className="p-4"><LoadingState /></div>;
  if (!user) return <Navigate to="/login" replace />;
  if (roles && !roles.includes(user.role)) {
    return (
      <div className="p-4 text-red-600">
        Your account ({user.role}) doesn't have access to this page.
      </div>
    );
  }
  return <>{children}</>;
};
