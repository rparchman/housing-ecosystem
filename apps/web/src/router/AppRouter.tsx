import React, { useEffect } from 'react';
import { BrowserRouter, Routes, Route, useLocation } from 'react-router-dom';
import { AuthGuard } from './AuthGuard';
import { GuestGuard } from './GuestGuard';
import { ErrorBoundary } from '../components/ErrorBoundary';
import { AppShell } from '../components/layout/AppShell';
import { GuestHeader } from '../components/layout/GuestHeader';
import { Home } from '../pages/Home';
import { Search } from '../pages/Search';
import { Parcels } from '../pages/Parcels';
import { PropertyDetail } from '../pages/PropertyDetail';
import { AdminDashboard } from '../pages/AdminDashboard';
import { CountyDashboard } from '../pages/CountyDashboard';
import { Login } from '../pages/Login';
import { Register } from '../pages/Register';
import { useUserStore } from '../state/userStore';

// Pages wrapped in AppShell (persistent sidebar + slim topbar) — the
// actual "in-app" surface, regardless of whether a given page also
// requires login. Home/Login/Register use GuestHeader instead — see
// docs/modern-ui-specification.md section 3's migration note on why a
// sidebar doesn't belong on those.
const InApp: React.FC<{ children: React.ReactNode }> = ({ children }) => <AppShell>{children}</AppShell>;
const Guest: React.FC<{ children: React.ReactNode }> = ({ children }) => (
  <>
    <GuestHeader />
    {children}
  </>
);

// Keys the ErrorBoundary on the current path so that navigating away from a
// page that crashed (e.g. clicking a nav link) clears the error and remounts
// the boundary's children, instead of leaving the user stuck on the fallback
// until a full page reload.
const RouteErrorBoundary: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const location = useLocation();
  return <ErrorBoundary key={location.pathname}>{children}</ErrorBoundary>;
};

export const AppRouter: React.FC = () => {
  const hydrate = useUserStore((s) => s.hydrate);

  // Re-establish the session from a stored token (if any) once on load, so
  // refreshing the page doesn't drop a logged-in admin back to /login.
  useEffect(() => {
    hydrate();
  }, [hydrate]);

  return (
    <BrowserRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <RouteErrorBoundary>
        <Routes>
          <Route path="/" element={<Guest><Home /></Guest>} />
          <Route path="/parcels" element={<InApp><Parcels /></InApp>} />
          <Route path="/search" element={<InApp><Search /></InApp>} />
          <Route path="/property/:id" element={<InApp><PropertyDetail /></InApp>} />
          <Route
            path="/admin"
            element={
              <InApp>
                <AuthGuard roles={['staff', 'director', 'admin']}>
                  <AdminDashboard />
                </AuthGuard>
              </InApp>
            }
          />
          <Route
            path="/admin/county-dashboard"
            element={
              <InApp>
                <AuthGuard roles={['staff', 'director', 'admin']}>
                  <CountyDashboard />
                </AuthGuard>
              </InApp>
            }
          />
          <Route path="/login" element={<Guest><GuestGuard><Login /></GuestGuard></Guest>} />
          <Route path="/register" element={<Guest><GuestGuard><Register /></GuestGuard></Guest>} />
        </Routes>
      </RouteErrorBoundary>
    </BrowserRouter>
  );
};
