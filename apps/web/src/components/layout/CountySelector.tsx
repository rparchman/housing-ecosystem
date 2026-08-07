import React from 'react';
import { useNavigate } from 'react-router-dom';
import { useUserStore } from '../../state/userStore';
import { useCountyStore } from '../../state/countyStore';
import { MICHIGAN_COUNTIES } from '../../lib/michiganCounties';

/**
 * Top-nav entry point into the County Dashboard. Only rendered for admin
 * accounts (implicitly every county) or accounts with at least one
 * explicit county-rights grant (see user_county_access /
 * PUT /auth/users/{id}/counties) — everyone else sees nothing here at
 * all, not a disabled control, so the feature's existence isn't leaked to
 * accounts that can't use it.
 */
export const CountySelector: React.FC<{ onSelect?: () => void }> = ({ onSelect }) => {
  const user = useUserStore((s) => s.user);
  const selectedCounty = useCountyStore((s) => s.selectedCounty);
  const setSelectedCounty = useCountyStore((s) => s.setSelectedCounty);
  const navigate = useNavigate();

  if (!user) return null;

  const isAdmin = user.role === 'admin';
  const allowedCounties = isAdmin ? MICHIGAN_COUNTIES : user.counties;
  if (!isAdmin && allowedCounties.length === 0) return null;

  const handleChange = (value: string) => {
    if (!value) return;
    setSelectedCounty(value);
    navigate('/admin/county-dashboard');
    onSelect?.();
  };

  return (
    <select
      className="border border-surface-200 rounded-lg px-2 py-1 text-sm transition-colors duration-150 focus:border-brand-500"
      value={selectedCounty && (isAdmin || allowedCounties.includes(selectedCounty)) ? selectedCounty : ''}
      onChange={(e) => handleChange(e.target.value)}
      aria-label="County Dashboard"
    >
      <option value="" disabled>County Dashboard...</option>
      {isAdmin && <option value="All counties">All counties</option>}
      {allowedCounties.map((c) => (
        <option key={c} value={c}>{c}</option>
      ))}
    </select>
  );
};
