import React, { useEffect, useState } from 'react';
import { fetchParcels, fetchPendingOffers } from '../lib/api';
import { useUserStore } from '../state/userStore';
import { useCountyStore } from '../state/countyStore';
import { MICHIGAN_COUNTIES } from '../lib/michiganCounties';
import { LoadingState } from '../components/ui/Spinner';

/**
 * A first, working slice of the full County Dashboard design
 * (docs/county-dashboard-design.md) — parcel/offer counts scoped to the
 * selected county, reachable only via the CountySelector in the top nav
 * (admin, or an account with an explicit county-rights grant). The larger
 * spec's other sections (parcel inventory, side-lot, inspections, work
 * orders, reports, automation) build out from this page over time.
 */
export const CountyDashboard: React.FC = () => {
  const user = useUserStore((s) => s.user);
  const selectedCounty = useCountyStore((s) => s.selectedCounty);
  const setSelectedCounty = useCountyStore((s) => s.setSelectedCounty);

  const [parcelCount, setParcelCount] = useState<number | null>(null);
  const [offerCount, setOfferCount] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const isAdmin = user?.role === 'admin';
  const allowedCounties = isAdmin ? MICHIGAN_COUNTIES : (user?.counties ?? []);
  const hasAccess = isAdmin || allowedCounties.length > 0;

  // Land here with nothing chosen yet (e.g. a direct link) — default to
  // something sensible instead of a dead-end blank page.
  useEffect(() => {
    if (hasAccess && !selectedCounty) {
      setSelectedCounty(isAdmin ? 'All counties' : allowedCounties[0]);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [hasAccess, selectedCounty]);

  useEffect(() => {
    if (!hasAccess || !selectedCounty) return;
    let ignore = false;
    setLoading(true);
    setError(null);

    const countyFilter = selectedCounty === 'All counties' ? undefined : selectedCounty;

    Promise.all([
      fetchParcels({ limit: 1, ...(countyFilter ? { county: countyFilter } : {}) }),
      fetchPendingOffers(countyFilter),
    ])
      .then(([parcelsRes, offersRes]) => {
        if (ignore) return;
        setParcelCount(parcelsRes.total);
        setOfferCount(offersRes.count);
      })
      .catch((err) => {
        if (!ignore) setError(err.message);
      })
      .finally(() => {
        if (!ignore) setLoading(false);
      });

    return () => {
      ignore = true;
    };
  }, [selectedCounty, hasAccess]);

  if (!user) return null;

  if (!hasAccess) {
    return (
      <div className="p-4 text-red-600">
        Your account doesn't have County Dashboard rights. Ask an admin to grant you access to
        one or more counties from the Users &amp; Roles section.
      </div>
    );
  }

  return (
    <div className="p-4">
      <h1 className="text-2xl font-bold mb-1">County Dashboard</h1>
      <p className="text-ink-muted mb-4">{selectedCounty || 'Select a county above'}</p>

      {error && <div className="text-red-600 mb-4">Error: {error}</div>}
      {loading && <LoadingState />}

      {!loading && !error && (
        <div className="grid grid-cols-2 sm:grid-cols-3 gap-4">
          <StatCard label="Parcels" value={parcelCount} />
          <StatCard label="Offers awaiting decision" value={offerCount} />
        </div>
      )}

      <p className="text-sm text-ink-muted mt-6">
        This is a starting slice of the full County Dashboard design — see
        docs/county-dashboard-design.md for the complete spec (parcel inventory, side-lot
        program, inspections, work orders, reports, automation) that builds out from here.
      </p>
    </div>
  );
};

const StatCard: React.FC<{ label: string; value: number | null }> = ({ label, value }) => (
  <div className="border border-surface-200 rounded-xl bg-card shadow-sm p-4">
    <div className="text-xs font-medium text-ink-muted">{label}</div>
    <div className="text-2xl font-bold">{value ?? '—'}</div>
  </div>
);
