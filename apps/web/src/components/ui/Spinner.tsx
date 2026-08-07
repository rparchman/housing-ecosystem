import React from 'react';

/**
 * Replaces the plain "Loading..." text that was previously duplicated
 * across 7 different loading states (Parcels, AdminDashboard,
 * CountyDashboard, PropertyDetail, AuthGuard, GuestGuard). A spinning
 * ring reads as "something is happening" at a glance, where static text
 * is easy to miss/looks like the page just stalled.
 */
export const Spinner: React.FC<{ className?: string }> = ({ className = '' }) => (
  <svg
    className={`animate-spin h-4 w-4 text-brand-500 ${className}`}
    viewBox="0 0 24 24"
    fill="none"
    aria-hidden="true"
  >
    <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
    <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8v4a4 4 0 00-4 4H4z" />
  </svg>
);

/**
 * Inline "loading" row — spinner + label, used in place of a bare
 * "Loading..." text node. `label` defaults to "Loading..." so existing
 * call sites read the same, just rendered with the spinner.
 */
export const LoadingState: React.FC<{ label?: string; className?: string }> = ({
  label = 'Loading...',
  className = 'mb-4',
}) => (
  <div className={`flex items-center gap-2 text-ink-muted ${className}`} role="status" aria-live="polite">
    <Spinner />
    <span>{label}</span>
  </div>
);
